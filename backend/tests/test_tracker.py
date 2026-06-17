"""
test_tracker.py — Unit tests for the TMC vehicle tracking module.

Tests are structured in three groups:
  1. TrackerConfig — field defaults and env-var override.
  2. ByteTrackManager — conversion helpers and update flow.
  3. Tracker — end-to-end tracking across multiple frames:
       - persistent IDs
       - occlusion recovery
       - multi-vehicle simultaneous tracking
       - deduplication via seen_track_ids
       - annotation

All ByteTrack internals are exercised against the *real* supervision
ByteTrack implementation (no mocking of the tracker itself) so that
ID-persistence and occlusion-recovery behaviour is genuinely validated.
The YOLO model is NOT needed — we feed hand-crafted detection arrays.
"""

from __future__ import annotations

import os
import unittest

import numpy as np

from detector.detector import BoundingBox, DetectionResult, FrameDetections
from tracker.bytetrack_manager import ByteTrackManager, TrackerConfig
from tracker.tracker import Tracker, TrackedObject, FrameTrackingResult


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #

def _make_frame(h: int = 480, w: int = 640) -> np.ndarray:
    """Return a blank BGR frame."""
    return np.zeros((h, w, 3), dtype=np.uint8)


def _det(
    x1: int, y1: int, x2: int, y2: int,
    conf: float = 0.85,
    class_id: int = 2,
    label: str = "car",
) -> DetectionResult:
    """Shorthand to build a DetectionResult."""
    return DetectionResult(
        bbox=BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2),
        confidence=conf,
        class_id=class_id,
        label=label,
    )


def _frame_dets(
    detections: list[DetectionResult],
    frame_id: int = 1,
) -> FrameDetections:
    """Wrap DetectionResults in a FrameDetections."""
    return FrameDetections(
        detections=detections,
        frame_id=frame_id,
        inference_time_ms=5.0,
    )


# =========================================================================== #
# 1. TrackerConfig                                                             #
# =========================================================================== #

class TestTrackerConfig(unittest.TestCase):

    def test_defaults(self):
        cfg = TrackerConfig()
        self.assertAlmostEqual(cfg.track_activation_threshold, 0.25)
        self.assertEqual(cfg.lost_track_buffer, 30)
        self.assertAlmostEqual(cfg.minimum_matching_threshold, 0.8)
        self.assertEqual(cfg.frame_rate, 30)
        self.assertEqual(cfg.minimum_consecutive_frames, 1)

    def test_env_override(self):
        os.environ["TMC_TRACKER_LOST_TRACK_BUFFER"] = "60"
        try:
            cfg = TrackerConfig()
            self.assertEqual(cfg.lost_track_buffer, 60)
        finally:
            del os.environ["TMC_TRACKER_LOST_TRACK_BUFFER"]

    def test_validation_bounds(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            TrackerConfig(track_activation_threshold=1.5)
        with self.assertRaises(ValidationError):
            TrackerConfig(lost_track_buffer=0)

    def test_custom_frame_rate(self):
        cfg = TrackerConfig(frame_rate=15)
        self.assertEqual(cfg.frame_rate, 15)


# =========================================================================== #
# 2. ByteTrackManager                                                         #
# =========================================================================== #

class TestByteTrackManager(unittest.TestCase):

    def test_to_sv_detections(self):
        """Verify numpy arrays are correctly wrapped into supervision.Detections."""
        xyxy = np.array([[10, 20, 100, 200]], dtype=np.float32)
        conf = np.array([0.9], dtype=np.float32)
        cls = np.array([2], dtype=int)

        sv = ByteTrackManager.to_sv_detections(xyxy, conf, cls)

        self.assertEqual(len(sv), 1)
        np.testing.assert_array_almost_equal(sv.xyxy[0], [10, 20, 100, 200])
        self.assertAlmostEqual(float(sv.confidence[0]), 0.9)
        self.assertEqual(int(sv.class_id[0]), 2)

    def test_update_assigns_tracker_id(self):
        """A single detection should receive a tracker_id after update."""
        mgr = ByteTrackManager()
        xyxy = np.array([[50, 50, 200, 300]], dtype=np.float32)
        conf = np.array([0.85], dtype=np.float32)
        cls = np.array([2], dtype=int)

        sv = mgr.to_sv_detections(xyxy, conf, cls)
        tracked = mgr.update(sv)

        self.assertIsNotNone(tracked.tracker_id)
        self.assertEqual(len(tracked.tracker_id), 1)

    def test_reset_clears_state(self):
        """After reset, the manager should assign fresh IDs."""
        mgr = ByteTrackManager()
        xyxy = np.array([[50, 50, 200, 300]], dtype=np.float32)
        conf = np.array([0.85], dtype=np.float32)
        cls = np.array([2], dtype=int)

        sv1 = mgr.to_sv_detections(xyxy, conf, cls)
        mgr.update(sv1)

        mgr.reset()

        sv2 = mgr.to_sv_detections(xyxy, conf, cls)
        tracked = mgr.update(sv2)
        self.assertIsNotNone(tracked.tracker_id)

    def test_empty_detections(self):
        """An empty detection array should produce empty tracking output."""
        mgr = ByteTrackManager()
        xyxy = np.empty((0, 4), dtype=np.float32)
        conf = np.empty((0,), dtype=np.float32)
        cls = np.empty((0,), dtype=int)

        sv = mgr.to_sv_detections(xyxy, conf, cls)
        tracked = mgr.update(sv)

        self.assertEqual(len(tracked), 0)

    def test_config_property(self):
        cfg = TrackerConfig(lost_track_buffer=50)
        mgr = ByteTrackManager(cfg)
        self.assertEqual(mgr.config.lost_track_buffer, 50)


# =========================================================================== #
# 3. Tracker — end-to-end multi-frame tracking                                #
# =========================================================================== #

class TestTracker(unittest.TestCase):
    """
    Uses the REAL supervision.ByteTrack — no mocking — to validate
    persistent IDs, occlusion tolerance, and multi-vehicle tracking.
    """

    def _make_tracker(self, **kwargs) -> Tracker:
        cfg = TrackerConfig(minimum_consecutive_frames=1, **kwargs)
        return Tracker(cfg)

    # --- Single vehicle across frames --------------------------------- #

    def test_persistent_id_across_frames(self):
        """
        The SAME car in 3 consecutive frames (small movement) should keep
        the same track_id.
        """
        trk = self._make_tracker()

        # Frame 1: car at (100, 100) → (200, 200)
        fd1 = _frame_dets([_det(100, 100, 200, 200)], frame_id=1)
        r1 = trk.update(fd1)
        self.assertEqual(len(r1.tracked_objects), 1)
        tid = r1.tracked_objects[0].track_id

        # Frame 2: car moves slightly right
        fd2 = _frame_dets([_det(105, 100, 205, 200)], frame_id=2)
        r2 = trk.update(fd2)
        self.assertEqual(len(r2.tracked_objects), 1)
        self.assertEqual(r2.tracked_objects[0].track_id, tid)

        # Frame 3: car moves a bit more
        fd3 = _frame_dets([_det(110, 100, 210, 200)], frame_id=3)
        r3 = trk.update(fd3)
        self.assertEqual(len(r3.tracked_objects), 1)
        self.assertEqual(r3.tracked_objects[0].track_id, tid)

    # --- Preserves class label ---------------------------------------- #

    def test_label_preserved(self):
        """Track should carry the vehicle label (car/truck/bus/motorcycle)."""
        trk = self._make_tracker()
        fd = _frame_dets([
            _det(50, 50, 200, 200, class_id=7, label="truck"),
        ], frame_id=1)
        r = trk.update(fd)
        self.assertEqual(r.tracked_objects[0].label, "truck")
        self.assertEqual(r.tracked_objects[0].class_id, 7)

    # --- Multi-vehicle simultaneous tracking -------------------------- #

    def test_multiple_vehicles(self):
        """Two cars far apart should get distinct track IDs."""
        trk = self._make_tracker()

        fd = _frame_dets([
            _det(10, 10, 100, 100, label="car"),       # left
            _det(400, 10, 500, 100, label="motorcycle", class_id=3),  # right
        ], frame_id=1)
        r = trk.update(fd)

        self.assertEqual(len(r.tracked_objects), 2)
        ids = {obj.track_id for obj in r.tracked_objects}
        self.assertEqual(len(ids), 2, "Two vehicles should have distinct IDs")

    def test_multiple_vehicles_persist(self):
        """Two vehicles across two frames should each keep their own ID."""
        trk = self._make_tracker()

        fd1 = _frame_dets([
            _det(10, 10, 100, 100, label="car"),
            _det(400, 10, 500, 100, label="truck", class_id=7),
        ], frame_id=1)
        r1 = trk.update(fd1)
        ids_f1 = {obj.track_id: obj.label for obj in r1.tracked_objects}

        fd2 = _frame_dets([
            _det(15, 10, 105, 100, label="car"),    # slight move
            _det(405, 10, 505, 100, label="truck", class_id=7),
        ], frame_id=2)
        r2 = trk.update(fd2)
        ids_f2 = {obj.track_id: obj.label for obj in r2.tracked_objects}

        self.assertEqual(ids_f1, ids_f2,
                         "Both vehicles should retain their IDs across frames")

    # --- Empty frame -------------------------------------------------- #

    def test_empty_detections(self):
        trk = self._make_tracker()
        fd = _frame_dets([], frame_id=1)
        r = trk.update(fd)
        self.assertEqual(len(r.tracked_objects), 0)
        self.assertEqual(r.frame_id, 1)

    # --- Occlusion recovery ------------------------------------------- #

    def test_occlusion_recovery(self):
        """
        A vehicle that disappears for a few frames and re-appears in the
        same location should be re-assigned the same track ID (within the
        ``lost_track_buffer`` window).
        """
        trk = self._make_tracker(lost_track_buffer=10)

        # Frames 1-3: car visible
        for i in range(1, 4):
            fd = _frame_dets([_det(100, 100, 200, 200)], frame_id=i)
            r = trk.update(fd)
        tid_before = r.tracked_objects[0].track_id

        # Frames 4-6: car occluded (no detections)
        for i in range(4, 7):
            fd = _frame_dets([], frame_id=i)
            trk.update(fd)

        # Frame 7: car re-appears in the same spot
        fd7 = _frame_dets([_det(100, 100, 200, 200)], frame_id=7)
        r7 = trk.update(fd7)

        self.assertEqual(len(r7.tracked_objects), 1)
        self.assertEqual(
            r7.tracked_objects[0].track_id,
            tid_before,
            "Track ID should survive a short occlusion",
        )

    # --- Deduplication (seen_track_ids) ------------------------------- #

    def test_seen_track_ids_prevents_duplicate_counting(self):
        """
        ``seen_track_ids`` accumulates every ID ever assigned so downstream
        counting logic can check ``if tid in tracker.seen_track_ids``
        to avoid counting the same vehicle twice.
        """
        trk = self._make_tracker()
        fd1 = _frame_dets([_det(100, 100, 200, 200)], frame_id=1)
        r1 = trk.update(fd1)
        tid = r1.tracked_objects[0].track_id

        fd2 = _frame_dets([_det(105, 100, 205, 200)], frame_id=2)
        trk.update(fd2)

        self.assertIn(tid, trk.seen_track_ids)
        self.assertEqual(trk.total_unique_tracks, 1,
                         "Same car in 2 frames = 1 unique track")

    def test_total_unique_tracks_grows(self):
        """Two distinct vehicles → total_unique_tracks == 2."""
        trk = self._make_tracker()

        fd1 = _frame_dets([_det(10, 10, 80, 80)], frame_id=1)
        trk.update(fd1)

        # New vehicle far away
        fd2 = _frame_dets([_det(500, 300, 600, 400)], frame_id=2)
        trk.update(fd2)

        self.assertEqual(trk.total_unique_tracks, 2)

    # --- Reset -------------------------------------------------------- #

    def test_reset_clears_everything(self):
        trk = self._make_tracker()
        fd = _frame_dets([_det(100, 100, 200, 200)], frame_id=1)
        trk.update(fd)
        self.assertGreater(trk.total_unique_tracks, 0)

        trk.reset()
        self.assertEqual(trk.total_unique_tracks, 0)
        self.assertEqual(len(trk.seen_track_ids), 0)

    # --- to_dict output format ---------------------------------------- #

    def test_tracked_object_to_dict(self):
        obj = TrackedObject(
            track_id=5,
            bbox=BoundingBox(x1=10, y1=20, x2=110, y2=170),
            confidence=0.87,
            class_id=2,
            label="car",
        )
        d = obj.to_dict()
        self.assertEqual(d["track_id"], 5)
        self.assertEqual(d["class"], "car")
        self.assertEqual(d["bbox"], [10, 20, 110, 170])
        self.assertAlmostEqual(d["confidence"], 0.87)

    # --- Annotation --------------------------------------------------- #

    def test_annotation_produces_correct_shape(self):
        trk = self._make_tracker()
        frame = _make_frame(480, 640)
        fd = _frame_dets([_det(50, 50, 200, 200)], frame_id=1)
        r = trk.update(fd, frame=frame, annotate=True)

        self.assertIsNotNone(r.annotated_frame)
        self.assertEqual(r.annotated_frame.shape, frame.shape)

    def test_annotation_does_not_mutate_original(self):
        trk = self._make_tracker()
        frame = _make_frame(480, 640)
        original = frame.copy()
        fd = _frame_dets([_det(50, 50, 200, 200)], frame_id=1)
        trk.update(fd, frame=frame, annotate=True)
        np.testing.assert_array_equal(frame, original)

    # --- Timing metadata ---------------------------------------------- #

    def test_tracking_time_is_positive(self):
        trk = self._make_tracker()
        fd = _frame_dets([_det(100, 100, 200, 200)], frame_id=1)
        r = trk.update(fd)
        self.assertGreaterEqual(r.tracking_time_ms, 0)

    # --- Frame ID pass-through ---------------------------------------- #

    def test_frame_id_passthrough(self):
        trk = self._make_tracker()
        fd = _frame_dets([_det(100, 100, 200, 200)], frame_id=42)
        r = trk.update(fd)
        self.assertEqual(r.frame_id, 42)


# =========================================================================== #
# Entry point                                                                  #
# =========================================================================== #

if __name__ == "__main__":
    unittest.main(verbosity=2)
