"""
test_entry_filter.py — Unit tests for the entry-zone filtering module.

Tests are structured in three groups:
  1. TrackStatus enum — basic value checks.
  2. EntryFilter core logic — classify-once semantics, active/ignored,
     multi-vehicle, state persistence, reset.
  3. Visualisation — annotation shape, immutability, overlay presence.

No GPU, no model, no disk I/O required.  All polygons and tracked
objects are hand-crafted in memory.
"""

from __future__ import annotations

import unittest

import numpy as np

from config.intersection_manager import validate_polygon, Polygon
from detector.detector import BoundingBox
from tracker.tracker import TrackedObject, FrameTrackingResult
from counter.entry_filter import EntryFilter, FilteredTrackingResult, TrackStatus


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #

def _entry_polygon() -> Polygon:
    """
    A rectangle in the bottom-centre of a 640×480 frame.
    Covers x:[100..300], y:[300..480].
    """
    return validate_polygon([
        [100, 300], [300, 300], [300, 480], [100, 480]
    ])


def _tracked_obj(
    track_id: int,
    cx: int, cy: int,
    w: int = 80, h: int = 80,
    label: str = "car",
    class_id: int = 2,
    confidence: float = 0.85,
) -> TrackedObject:
    """Create a TrackedObject with its centroid at (cx, cy)."""
    x1 = cx - w // 2
    y1 = cy - h // 2
    return TrackedObject(
        track_id=track_id,
        bbox=BoundingBox(x1=x1, y1=y1, x2=x1 + w, y2=y1 + h),
        confidence=confidence,
        class_id=class_id,
        label=label,
    )


def _tracking_result(
    objects: list[TrackedObject],
    frame_id: int = 1,
) -> FrameTrackingResult:
    """Wrap tracked objects in a FrameTrackingResult."""
    return FrameTrackingResult(
        tracked_objects=objects,
        frame_id=frame_id,
        active_track_count=len(objects),
        tracking_time_ms=1.0,
    )


def _make_frame(h: int = 480, w: int = 640) -> np.ndarray:
    return np.zeros((h, w, 3), dtype=np.uint8)


# =========================================================================== #
# 1. TrackStatus enum                                                          #
# =========================================================================== #

class TestTrackStatus(unittest.TestCase):

    def test_values(self):
        self.assertEqual(TrackStatus.ACTIVE.value, "active")
        self.assertEqual(TrackStatus.IGNORED.value, "ignored")

    def test_string_comparison(self):
        self.assertEqual(TrackStatus.ACTIVE, "active")
        self.assertEqual(TrackStatus.IGNORED, "ignored")


# =========================================================================== #
# 2. EntryFilter — core logic                                                 #
# =========================================================================== #

class TestEntryFilter(unittest.TestCase):

    def setUp(self):
        self.poly = _entry_polygon()
        self.ef = EntryFilter(self.poly)

    # --- Vehicle inside entry zone → active --------------------------- #

    def test_vehicle_inside_entry_is_active(self):
        """Centroid at (200, 390) is inside the entry polygon."""
        obj = _tracked_obj(track_id=1, cx=200, cy=390)
        tr = _tracking_result([obj])
        result = self.ef.filter(tr)

        self.assertEqual(len(result.active), 1)
        self.assertEqual(len(result.ignored), 0)
        self.assertEqual(result.active[0].track_id, 1)

    # --- Vehicle outside entry zone → ignored ------------------------- #

    def test_vehicle_outside_entry_is_ignored(self):
        """Centroid at (50, 50) is far outside the entry polygon."""
        obj = _tracked_obj(track_id=2, cx=50, cy=50)
        tr = _tracking_result([obj])
        result = self.ef.filter(tr)

        self.assertEqual(len(result.active), 0)
        self.assertEqual(len(result.ignored), 1)
        self.assertEqual(result.ignored[0].track_id, 2)

    # --- Classify-once semantics -------------------------------------- #

    def test_active_stays_active_even_if_centroid_leaves(self):
        """
        A vehicle first seen inside the entry zone must remain active
        in later frames even if its centroid moves outside.
        """
        # Frame 1: inside entry
        obj_f1 = _tracked_obj(track_id=10, cx=200, cy=350)
        self.ef.filter(_tracking_result([obj_f1], frame_id=1))

        # Frame 2: same track ID, now outside entry zone
        obj_f2 = _tracked_obj(track_id=10, cx=50, cy=50)
        result = self.ef.filter(_tracking_result([obj_f2], frame_id=2))

        self.assertEqual(len(result.active), 1)
        self.assertEqual(result.active[0].track_id, 10)
        self.assertEqual(len(result.ignored), 0)

    def test_ignored_stays_ignored_even_if_centroid_enters(self):
        """
        A vehicle first seen OUTSIDE the entry zone must remain ignored
        even if it later moves into the entry zone.
        """
        # Frame 1: outside entry
        obj_f1 = _tracked_obj(track_id=20, cx=500, cy=50)
        self.ef.filter(_tracking_result([obj_f1], frame_id=1))

        # Frame 2: same track ID, now inside entry zone
        obj_f2 = _tracked_obj(track_id=20, cx=200, cy=390)
        result = self.ef.filter(_tracking_result([obj_f2], frame_id=2))

        self.assertEqual(len(result.ignored), 1)
        self.assertEqual(result.ignored[0].track_id, 20)
        self.assertEqual(len(result.active), 0)

    # --- Multiple vehicles simultaneously ----------------------------- #

    def test_mixed_active_and_ignored(self):
        """Two vehicles: one inside entry, one outside."""
        inside = _tracked_obj(track_id=100, cx=200, cy=400)
        outside = _tracked_obj(track_id=101, cx=500, cy=50)
        tr = _tracking_result([inside, outside])
        result = self.ef.filter(tr)

        self.assertEqual(len(result.active), 1)
        self.assertEqual(len(result.ignored), 1)
        self.assertEqual(result.active[0].track_id, 100)
        self.assertEqual(result.ignored[0].track_id, 101)

    def test_multiple_active(self):
        """Three vehicles all entering correctly."""
        objs = [
            _tracked_obj(track_id=200, cx=150, cy=350),
            _tracked_obj(track_id=201, cx=200, cy=400),
            _tracked_obj(track_id=202, cx=250, cy=450),
        ]
        tr = _tracking_result(objs)
        result = self.ef.filter(tr)

        self.assertEqual(len(result.active), 3)
        self.assertEqual(len(result.ignored), 0)

    # --- get_status / is_active --------------------------------------- #

    def test_get_status_unseen(self):
        self.assertIsNone(self.ef.get_status(999))

    def test_get_status_active(self):
        obj = _tracked_obj(track_id=5, cx=200, cy=350)
        self.ef.filter(_tracking_result([obj]))
        self.assertEqual(self.ef.get_status(5), TrackStatus.ACTIVE)

    def test_get_status_ignored(self):
        obj = _tracked_obj(track_id=6, cx=500, cy=50)
        self.ef.filter(_tracking_result([obj]))
        self.assertEqual(self.ef.get_status(6), TrackStatus.IGNORED)

    def test_is_active(self):
        obj = _tracked_obj(track_id=7, cx=200, cy=350)
        self.ef.filter(_tracking_result([obj]))
        self.assertTrue(self.ef.is_active(7))
        self.assertFalse(self.ef.is_active(999))

    # --- Properties --------------------------------------------------- #

    def test_active_ids_property(self):
        objs = [
            _tracked_obj(track_id=30, cx=200, cy=350),
            _tracked_obj(track_id=31, cx=250, cy=400),
        ]
        self.ef.filter(_tracking_result(objs))
        self.assertEqual(self.ef.active_ids, frozenset({30, 31}))

    def test_ignored_ids_property(self):
        obj = _tracked_obj(track_id=40, cx=500, cy=50)
        self.ef.filter(_tracking_result([obj]))
        self.assertEqual(self.ef.ignored_ids, frozenset({40}))

    def test_total_active_and_ignored(self):
        inside = _tracked_obj(track_id=50, cx=200, cy=350)
        outside = _tracked_obj(track_id=51, cx=500, cy=50)
        self.ef.filter(_tracking_result([inside, outside]))

        self.assertEqual(self.ef.total_active, 1)
        self.assertEqual(self.ef.total_ignored, 1)

    # --- Totals in result --------------------------------------------- #

    def test_result_totals_accumulate(self):
        # Frame 1: one active
        obj1 = _tracked_obj(track_id=60, cx=200, cy=350)
        r1 = self.ef.filter(_tracking_result([obj1], frame_id=1))
        self.assertEqual(r1.total_active_ever, 1)
        self.assertEqual(r1.total_ignored_ever, 0)

        # Frame 2: new ignored vehicle
        obj2 = _tracked_obj(track_id=61, cx=500, cy=50)
        r2 = self.ef.filter(_tracking_result([obj1, obj2], frame_id=2))
        self.assertEqual(r2.total_active_ever, 1)
        self.assertEqual(r2.total_ignored_ever, 1)

    # --- Reset -------------------------------------------------------- #

    def test_reset(self):
        obj = _tracked_obj(track_id=70, cx=200, cy=350)
        self.ef.filter(_tracking_result([obj]))
        self.assertEqual(self.ef.total_active, 1)

        self.ef.reset()
        self.assertEqual(self.ef.total_active, 0)
        self.assertEqual(self.ef.total_ignored, 0)
        self.assertIsNone(self.ef.get_status(70))

    # --- Empty frame -------------------------------------------------- #

    def test_empty_tracking_result(self):
        tr = _tracking_result([], frame_id=5)
        result = self.ef.filter(tr)
        self.assertEqual(len(result.active), 0)
        self.assertEqual(len(result.ignored), 0)
        self.assertEqual(result.frame_id, 5)

    # --- Frame ID passthrough ----------------------------------------- #

    def test_frame_id_passthrough(self):
        obj = _tracked_obj(track_id=80, cx=200, cy=350)
        result = self.ef.filter(_tracking_result([obj], frame_id=42))
        self.assertEqual(result.frame_id, 42)

    # --- Timing ------------------------------------------------------- #

    def test_filter_time_non_negative(self):
        obj = _tracked_obj(track_id=90, cx=200, cy=350)
        result = self.ef.filter(_tracking_result([obj]))
        self.assertGreaterEqual(result.filter_time_ms, 0)

    # --- entry_polygon setter ----------------------------------------- #

    def test_set_entry_polygon_resets_state(self):
        obj = _tracked_obj(track_id=100, cx=200, cy=350)
        self.ef.filter(_tracking_result([obj]))
        self.assertEqual(self.ef.total_active, 1)

        # Change the polygon → state should be cleared
        new_poly = validate_polygon([[0, 0], [10, 0], [10, 10], [0, 10]])
        self.ef.entry_polygon = new_poly
        self.assertEqual(self.ef.total_active, 0)
        self.assertEqual(self.ef.total_ignored, 0)

    # --- Edge: centroid exactly at polygon boundary ------------------- #

    def test_vehicle_at_boundary_corner(self):
        """
        A vehicle whose centroid is exactly at a polygon corner.
        We just verify it doesn't crash — exact boundary behaviour
        of ray-casting is implementation-defined.
        """
        obj = _tracked_obj(track_id=110, cx=100, cy=300)
        tr = _tracking_result([obj])
        result = self.ef.filter(tr)
        # Either active or ignored is fine — no crash is what matters
        self.assertEqual(len(result.active) + len(result.ignored), 1)


# =========================================================================== #
# 3. Visualisation                                                             #
# =========================================================================== #

class TestEntryFilterAnnotation(unittest.TestCase):

    def setUp(self):
        self.poly = _entry_polygon()
        self.ef = EntryFilter(self.poly)

    def test_annotation_produces_correct_shape(self):
        frame = _make_frame()
        obj = _tracked_obj(track_id=1, cx=200, cy=390)
        tr = _tracking_result([obj])
        result = self.ef.filter(tr, frame=frame, annotate=True)

        self.assertIsNotNone(result.annotated_frame)
        self.assertEqual(result.annotated_frame.shape, frame.shape)

    def test_annotation_does_not_mutate_original(self):
        frame = _make_frame()
        original = frame.copy()
        obj = _tracked_obj(track_id=2, cx=200, cy=390)
        tr = _tracking_result([obj])
        self.ef.filter(tr, frame=frame, annotate=True)
        np.testing.assert_array_equal(frame, original)

    def test_annotation_without_frame_returns_none(self):
        obj = _tracked_obj(track_id=3, cx=200, cy=390)
        tr = _tracking_result([obj])
        result = self.ef.filter(tr, frame=None, annotate=True)
        self.assertIsNone(result.annotated_frame)

    def test_annotated_frame_has_drawn_content(self):
        """
        Annotated frame should NOT be all zeros — the entry zone
        overlay and bounding boxes should have modified some pixels.
        """
        frame = _make_frame()
        obj = _tracked_obj(track_id=4, cx=200, cy=390)
        tr = _tracking_result([obj])
        result = self.ef.filter(tr, frame=frame, annotate=True)
        # At least some pixels should be non-zero
        self.assertGreater(np.count_nonzero(result.annotated_frame), 0)

    def test_annotation_with_mixed_vehicles(self):
        """Annotation works when both active and ignored vehicles are present."""
        frame = _make_frame()
        inside = _tracked_obj(track_id=5, cx=200, cy=390)
        outside = _tracked_obj(track_id=6, cx=500, cy=50)
        tr = _tracking_result([inside, outside])
        result = self.ef.filter(tr, frame=frame, annotate=True)
        self.assertIsNotNone(result.annotated_frame)
        self.assertGreater(np.count_nonzero(result.annotated_frame), 0)


# =========================================================================== #
# Entry point                                                                  #
# =========================================================================== #

if __name__ == "__main__":
    unittest.main(verbosity=2)
