"""
test_detector.py — Unit tests for the TMC vehicle detection module.

Tests are structured in three groups:
  1. DetectorConfig — field validation and env-var override.
  2. model_loader   — device resolution logic (no GPU required).
  3. Detector       — detect(), annotate(), error handling (model mocked).

All YOLO model I/O is mocked so tests run offline and without a GPU.
"""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch, PropertyMock

import numpy as np


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #

def _make_frame(h: int = 480, w: int = 640) -> np.ndarray:
    """Return a solid-colour BGR frame."""
    return np.zeros((h, w, 3), dtype=np.uint8)


def _make_mock_yolo_result(
    boxes_xyxy: list[list[float]],
    confs: list[float],
    cls_ids: list[int],
) -> MagicMock:
    """
    Construct a mock Ultralytics ``Results`` object that the parser can consume.
    """
    import torch

    result = MagicMock()
    result.boxes = MagicMock()
    result.boxes.__len__ = MagicMock(return_value=len(boxes_xyxy))
    result.boxes.xyxy = [torch.tensor(b, dtype=torch.float32) for b in boxes_xyxy]
    result.boxes.conf = [torch.tensor(c) for c in confs]
    result.boxes.cls = [torch.tensor(float(ci)) for ci in cls_ids]
    return result


# =========================================================================== #
# 1. DetectorConfig                                                            #
# =========================================================================== #

class TestDetectorConfig(unittest.TestCase):

    def test_defaults(self):
        from detector.config import DetectorConfig
        cfg = DetectorConfig()
        self.assertEqual(cfg.model_path, "yolo11n.pt")
        self.assertAlmostEqual(cfg.confidence_threshold, 0.4)
        self.assertIn(2, cfg.target_class_ids)   # car
        self.assertIn(7, cfg.target_class_ids)   # truck

    def test_confidence_bounds(self):
        from detector.config import DetectorConfig
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            DetectorConfig(confidence_threshold=1.5)
        with self.assertRaises(ValidationError):
            DetectorConfig(confidence_threshold=-0.1)

    def test_class_label_map_completeness(self):
        from detector.config import DetectorConfig
        cfg = DetectorConfig()
        for cls_id in cfg.target_class_ids:
            self.assertIn(cls_id, cfg.class_label_map,
                          f"Class ID {cls_id} missing from class_label_map")

    def test_env_override(self):
        """Confidence threshold should be overrideable via env var."""
        from detector.config import DetectorConfig
        import os
        os.environ["TMC_DETECTOR_CONFIDENCE_THRESHOLD"] = "0.75"
        try:
            cfg = DetectorConfig()
            self.assertAlmostEqual(cfg.confidence_threshold, 0.75)
        finally:
            del os.environ["TMC_DETECTOR_CONFIDENCE_THRESHOLD"]

    def test_custom_model_path(self):
        from detector.config import DetectorConfig
        cfg = DetectorConfig(model_path="yolo11s.pt")
        self.assertEqual(cfg.model_path, "yolo11s.pt")


# =========================================================================== #
# 2. model_loader — device resolution (no hardware required)                  #
# =========================================================================== #

class TestResolveDevice(unittest.TestCase):

    @patch("detector.model_loader.torch.cuda.is_available", return_value=True)
    @patch("detector.model_loader.torch.cuda.get_device_name", return_value="Test GPU")
    def test_auto_prefers_cuda(self, mock_name, mock_cuda):
        from detector.model_loader import resolve_device
        self.assertEqual(resolve_device("auto"), "cuda:0")

    @patch("detector.model_loader.torch.cuda.is_available", return_value=False)
    def test_auto_falls_back_to_cpu_when_no_gpu(self, mock_cuda):
        from detector.model_loader import resolve_device
        # Also patch MPS so we can guarantee CPU path on CI
        with patch("detector.model_loader.torch.backends", MagicMock(mps=MagicMock(is_available=MagicMock(return_value=False)))):
            device = resolve_device("auto")
        self.assertEqual(device, "cpu")

    @patch("detector.model_loader.torch.cuda.is_available", return_value=False)
    def test_explicit_cuda_falls_back(self, mock_cuda):
        from detector.model_loader import resolve_device
        device = resolve_device("cuda")
        self.assertEqual(device, "cpu")

    def test_explicit_cpu_passthrough(self):
        from detector.model_loader import resolve_device
        self.assertEqual(resolve_device("cpu"), "cpu")


# =========================================================================== #
# 3. Detector                                                                  #
# =========================================================================== #

class TestDetector(unittest.TestCase):
    """Tests for Detector class with YOLO model fully mocked."""

    def _make_detector(self, **config_kwargs):
        """Build a Detector with a mocked YOLO model."""
        from detector.config import DetectorConfig
        from detector.detector import Detector

        cfg = DetectorConfig(**config_kwargs)
        mock_model = MagicMock()

        with patch("detector.detector.load_model", return_value=(mock_model, "cpu")):
            det = Detector(cfg)

        return det, mock_model

    # --- Frame validation -------------------------------------------------- #

    def test_raises_on_none_frame(self):
        from detector.detector import Detector
        det, _ = self._make_detector()
        with self.assertRaises(ValueError, msg="None frame should raise ValueError"):
            det.detect(None)

    def test_raises_on_wrong_type(self):
        det, _ = self._make_detector()
        with self.assertRaises(ValueError):
            det.detect([[1, 2, 3], [4, 5, 6]])  # list, not ndarray

    def test_raises_on_wrong_shape(self):
        det, _ = self._make_detector()
        greyscale = np.zeros((480, 640), dtype=np.uint8)
        with self.assertRaises(ValueError):
            det.detect(greyscale)

    # --- Zero-detection frame ---------------------------------------------- #

    def test_empty_detections(self):
        det, mock_model = self._make_detector()
        empty_result = MagicMock()
        empty_result.boxes = None
        mock_model.predict.return_value = [empty_result]

        frame = _make_frame()
        fd = det.detect(frame, annotate=False)

        self.assertEqual(len(fd.detections), 0)
        self.assertIsNone(fd.annotated_frame)
        self.assertGreater(fd.inference_time_ms, 0)

    # --- Single vehicle detection ------------------------------------------ #

    def test_single_car_detected(self):
        det, mock_model = self._make_detector()
        mock_model.predict.return_value = [
            _make_mock_yolo_result(
                boxes_xyxy=[[100.0, 150.0, 300.0, 400.0]],
                confs=[0.87],
                cls_ids=[2],  # car
            )
        ]

        frame = _make_frame()
        fd = det.detect(frame, annotate=False)

        self.assertEqual(len(fd.detections), 1)
        d = fd.detections[0]
        self.assertEqual(d.label, "car")
        self.assertEqual(d.class_id, 2)
        self.assertAlmostEqual(d.confidence, 0.87, places=2)
        self.assertEqual(d.bbox.x1, 100)
        self.assertEqual(d.bbox.y1, 150)

    # --- Multiple vehicles ------------------------------------------------- #

    def test_multiple_vehicles_sorted_by_confidence(self):
        det, mock_model = self._make_detector()
        mock_model.predict.return_value = [
            _make_mock_yolo_result(
                boxes_xyxy=[
                    [10.0, 10.0, 100.0, 100.0],   # truck  conf=0.55
                    [200.0, 200.0, 400.0, 400.0],  # car    conf=0.92
                    [50.0, 50.0, 150.0, 200.0],    # bus    conf=0.70
                ],
                confs=[0.55, 0.92, 0.70],
                cls_ids=[7, 2, 5],
            )
        ]

        frame = _make_frame()
        fd = det.detect(frame, annotate=False)

        self.assertEqual(len(fd.detections), 3)
        self.assertEqual(fd.detections[0].label, "car")       # 0.92 first
        self.assertEqual(fd.detections[1].label, "bus")       # 0.70 second
        self.assertEqual(fd.detections[2].label, "truck")     # 0.55 last

    # --- Annotation -------------------------------------------------------- #

    def test_annotation_produces_ndarray(self):
        det, mock_model = self._make_detector()
        mock_model.predict.return_value = [
            _make_mock_yolo_result(
                boxes_xyxy=[[50.0, 50.0, 200.0, 200.0]],
                confs=[0.80],
                cls_ids=[3],  # motorcycle
            )
        ]

        frame = _make_frame()
        fd = det.detect(frame, annotate=True)

        self.assertIsNotNone(fd.annotated_frame)
        self.assertIsInstance(fd.annotated_frame, np.ndarray)
        # Annotated frame must have same dimensions as input
        self.assertEqual(fd.annotated_frame.shape, frame.shape)
        # Original frame must NOT be modified in-place
        self.assertTrue(np.array_equal(frame, np.zeros_like(frame)))

    def test_annotation_does_not_mutate_original_frame(self):
        det, mock_model = self._make_detector()
        mock_model.predict.return_value = [
            _make_mock_yolo_result(
                boxes_xyxy=[[0.0, 0.0, 100.0, 100.0]],
                confs=[0.6],
                cls_ids=[2],
            )
        ]
        frame = _make_frame()
        original_copy = frame.copy()
        det.detect(frame, annotate=True)
        self.assertTrue(np.array_equal(frame, original_copy))

    # --- BoundingBox helpers ----------------------------------------------- #

    def test_bounding_box_properties(self):
        from detector.detector import BoundingBox
        bb = BoundingBox(x1=10, y1=20, x2=110, y2=170)
        self.assertEqual(bb.width, 100)
        self.assertEqual(bb.height, 150)
        self.assertEqual(bb.area, 15000)
        self.assertEqual(bb.center, (60, 95))
        self.assertEqual(bb.to_list(), [10, 20, 110, 170])

    # --- Frame counter ----------------------------------------------------- #

    def test_frame_id_increments(self):
        det, mock_model = self._make_detector()
        empty = MagicMock()
        empty.boxes = None
        mock_model.predict.return_value = [empty]

        frame = _make_frame()
        fd1 = det.detect(frame, annotate=False)
        fd2 = det.detect(frame, annotate=False)
        fd3 = det.detect(frame, annotate=False)
        self.assertEqual(fd1.frame_id, 1)
        self.assertEqual(fd2.frame_id, 2)
        self.assertEqual(fd3.frame_id, 3)

    # --- Device / config accessors ----------------------------------------- #

    def test_device_property(self):
        det, _ = self._make_detector()
        self.assertEqual(det.device, "cpu")

    def test_config_property(self):
        from detector.config import DetectorConfig
        det, _ = self._make_detector(confidence_threshold=0.65)
        self.assertIsInstance(det.config, DetectorConfig)
        self.assertAlmostEqual(det.config.confidence_threshold, 0.65)


# =========================================================================== #
# Entry point                                                                  #
# =========================================================================== #

if __name__ == "__main__":
    unittest.main(verbosity=2)
