"""detector package — YOLOv11 vehicle detection for the TMC system."""
from detector.config import DetectorConfig
from detector.model_loader import load_model, resolve_device, clear_model_cache
from detector.detector import Detector, BoundingBox, DetectionResult, FrameDetections

__all__ = [
    "DetectorConfig",
    "load_model",
    "resolve_device",
    "clear_model_cache",
    "Detector",
    "BoundingBox",
    "DetectionResult",
    "FrameDetections",
]
