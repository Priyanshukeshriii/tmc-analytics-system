"""
test_direction_classifier.py — Unit tests for movement classification.

Tests are structured to cover:
  1. DirectionClassifier logic — thresholding, classify-once semantics,
     straight/left/right directions, partial trajectories.
  2. Visualisation — overlay rendering, shape preservation.

Requires ``IntersectionManager`` with temporary disk I/O to load ROI configs.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from config.intersection_manager import IntersectionManager
from detector.detector import BoundingBox
from tracker.tracker import TrackedObject
from counter.entry_filter import FilteredTrackingResult
from counter.direction_classifier import DirectionClassifier, MovementResult


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #

def _sample_intersection_config() -> dict:
    """A cross intersection with 4 defined zones."""
    return {
        "name": "Test Intersection",
        "entry_zone": [[100, 300], [300, 300], [300, 480], [100, 480]],
        "left_exit_zone": [[0, 100], [100, 100], [100, 200], [0, 200]],
        "straight_exit_zone": [[100, 0], [300, 0], [300, 100], [100, 100]],
        "right_exit_zone": [[300, 100], [400, 100], [400, 200], [300, 200]],
    }


def _tracked_obj(
    track_id: int,
    cx: int, cy: int,
) -> TrackedObject:
    """Create a TrackedObject with its centroid at (cx, cy)."""
    w, h = 80, 80
    x1 = cx - w // 2
    y1 = cy - h // 2
    return TrackedObject(
        track_id=track_id,
        bbox=BoundingBox(x1=x1, y1=y1, x2=x1 + w, y2=y1 + h),
        confidence=0.9,
        class_id=2,
        label="car",
    )


def _filtered_result(active: list[TrackedObject]) -> FilteredTrackingResult:
    """Wrap tracked objects as if they passed the EntryFilter."""
    return FilteredTrackingResult(active=active, frame_id=1)


def _make_frame(h: int = 480, w: int = 640) -> np.ndarray:
    return np.zeros((h, w, 3), dtype=np.uint8)


# =========================================================================== #
# DirectionClassifier — core logic                                             #
# =========================================================================== #

class TestDirectionClassifier(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmpdir.name)
        self.mgr = IntersectionManager(str(self.tmp_path))

        self.mgr.save("test_int", _sample_intersection_config())
        self.classifier = DirectionClassifier(
            self.mgr, "test_int", min_frames_in_zone=1
        )

    def tearDown(self):
        self._tmpdir.cleanup()

    # --- Basic movements ---------------------------------------------- #

    def test_classify_straight(self):
        """Centroid at (200, 50) is inside straight_exit_zone."""
        obj = _tracked_obj(track_id=1, cx=200, cy=50)
        summary = self.classifier.classify(_filtered_result([obj]))

        self.assertEqual(len(summary.new_movements), 1)
        self.assertEqual(summary.new_movements[0].track_id, 1)
        self.assertEqual(summary.new_movements[0].movement, "straight")

    def test_classify_left(self):
        """Centroid at (50, 150) is inside left_exit_zone."""
        obj = _tracked_obj(track_id=2, cx=50, cy=150)
        summary = self.classifier.classify(_filtered_result([obj]))

        self.assertEqual(summary.new_movements[0].movement, "left")

    def test_classify_right(self):
        """Centroid at (350, 150) is inside right_exit_zone."""
        obj = _tracked_obj(track_id=3, cx=350, cy=150)
        summary = self.classifier.classify(_filtered_result([obj]))

        self.assertEqual(summary.new_movements[0].movement, "right")

    # --- Partial trajectory (in middle of intersection) --------------- #

    def test_unclassified_while_in_middle_of_intersection(self):
        """Centroid at (200, 200) is outside all exit zones."""
        obj = _tracked_obj(track_id=4, cx=200, cy=200)
        summary = self.classifier.classify(_filtered_result([obj]))

        self.assertEqual(len(summary.new_movements), 0)
        self.assertIsNone(self.classifier.get_decision(4))

    # --- Classify-once semantics -------------------------------------- #

    def test_classify_once_semantics(self):
        """Once classified, a track ID never produces a new movement."""
        # Frame 1: Reaches straight zone
        obj1 = _tracked_obj(track_id=5, cx=200, cy=50)
        s1 = self.classifier.classify(_filtered_result([obj1]))
        self.assertEqual(len(s1.new_movements), 1)

        # Frame 2: Still in straight zone
        obj2 = _tracked_obj(track_id=5, cx=200, cy=40)
        s2 = self.classifier.classify(_filtered_result([obj2]))
        self.assertEqual(len(s2.new_movements), 0, "No duplicate decision.")

        # Frame 3: Drifts into left zone (should ignore)
        obj3 = _tracked_obj(track_id=5, cx=50, cy=150)
        s3 = self.classifier.classify(_filtered_result([obj3]))
        self.assertEqual(len(s3.new_movements), 0)

        # Ensure the final cached decision is still the FIRST one
        decision = self.classifier.get_decision(5)
        self.assertEqual(decision.movement, "straight")

    # --- Thresholding (min_frames_in_zone) ---------------------------- #

    def test_min_frames_in_zone_threshold(self):
        """Requires 2 consecutive/cumulative frames in the same exit zone."""
        strict_classifier = DirectionClassifier(
            self.mgr, "test_int", min_frames_in_zone=2
        )

        # Frame 1: in straight zone -> no decision yet
        obj = _tracked_obj(track_id=6, cx=200, cy=50)
        s1 = strict_classifier.classify(_filtered_result([obj]))
        self.assertEqual(len(s1.new_movements), 0)

        # Frame 2: still in straight zone -> threshold met
        s2 = strict_classifier.classify(_filtered_result([obj]))
        self.assertEqual(len(s2.new_movements), 1)
        self.assertEqual(s2.new_movements[0].movement, "straight")

    # --- Multiple vehicles -------------------------------------------- #

    def test_multiple_vehicles(self):
        v_left = _tracked_obj(track_id=10, cx=50, cy=150)
        v_right = _tracked_obj(track_id=11, cx=350, cy=150)
        v_mid = _tracked_obj(track_id=12, cx=200, cy=200)  # Pending

        summary = self.classifier.classify(_filtered_result([v_left, v_right, v_mid]))

        self.assertEqual(len(summary.new_movements), 2)
        movements = {m.track_id: m.movement for m in summary.new_movements}
        self.assertEqual(movements[10], "left")
        self.assertEqual(movements[11], "right")
        self.assertNotIn(12, movements)

    # --- Missing config handling -------------------------------------- #

    def test_missing_intersection_config(self):
        """Should not crash if intersection_id is not loaded/exists."""
        bad_classifier = DirectionClassifier(self.mgr, "does_not_exist")
        obj = _tracked_obj(track_id=7, cx=200, cy=50)

        with self.assertRaises(KeyError):
            bad_classifier.classify(_filtered_result([obj]))

    # --- Reset -------------------------------------------------------- #

    def test_reset(self):
        obj = _tracked_obj(track_id=8, cx=200, cy=50)
        self.classifier.classify(_filtered_result([obj]))
        self.assertIsNotNone(self.classifier.get_decision(8))

        self.classifier.reset()
        self.assertIsNone(self.classifier.get_decision(8))
        self.assertEqual(len(self.classifier.all_decisions), 0)

    # --- to_dict ------------------------------------------------------ #

    def test_movement_result_to_dict(self):
        mr = MovementResult(track_id=15, class_id=2, label="car", movement="left")
        d = mr.to_dict()
        self.assertEqual(d, {"track_id": 15, "class": "car", "movement": "left"})


# =========================================================================== #
# Visualisation                                                                #
# =========================================================================== #

class TestDirectionClassifierAnnotation(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.mgr = IntersectionManager(str(self._tmpdir.name))
        self.mgr.save("test_int", _sample_intersection_config())
        self.classifier = DirectionClassifier(self.mgr, "test_int")

    def tearDown(self):
        self._tmpdir.cleanup()

    def test_annotation_produces_correct_shape(self):
        frame = _make_frame()
        obj = _tracked_obj(track_id=1, cx=200, cy=50)
        summary = self.classifier.classify(_filtered_result([obj]), frame=frame, annotate=True)

        self.assertIsNotNone(summary.annotated_frame)
        self.assertEqual(summary.annotated_frame.shape, frame.shape)

    def test_annotation_does_not_mutate_original(self):
        frame = _make_frame()
        original = frame.copy()
        obj = _tracked_obj(track_id=2, cx=200, cy=50)
        self.classifier.classify(_filtered_result([obj]), frame=frame, annotate=True)

        np.testing.assert_array_equal(frame, original)

    def test_missing_config_returns_unmodified_frame(self):
        bad_classifier = DirectionClassifier(self.mgr, "missing")
        frame = _make_frame()
        
        # It handles missing config gracefully in _annotate()
        annotated = bad_classifier._annotate(frame, [])
        np.testing.assert_array_equal(annotated, frame)


# =========================================================================== #
# Entry point                                                                  #
# =========================================================================== #

if __name__ == "__main__":
    unittest.main(verbosity=2)
