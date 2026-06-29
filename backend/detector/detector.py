"""
detector.py — YOLOv11 vehicle detector for the TMC pipeline.

Class
-----
Detector
    Wraps a YOLO model and exposes a clean ``detect()`` method that accepts
    a raw BGR frame (numpy array) and returns structured ``DetectionResult``
    objects plus an optionally annotated frame.

Data classes
------------
BoundingBox         — (x1, y1, x2, y2) in pixel coordinates.
DetectionResult     — Single detection: bbox, confidence, class id, label.
FrameDetections     — All detections for one frame plus timing metadata.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np
from ultralytics import YOLO

from detector.config import DetectorConfig
from detector.model_loader import load_model

logger = logging.getLogger(__name__)


# =========================================================================== #
# Data classes                                                                 #
# =========================================================================== #

@dataclass
class BoundingBox:
    """Axis-aligned bounding box in pixel coordinates (top-left origin)."""
    x1: int
    y1: int
    x2: int
    y2: int

    @property
    def width(self) -> int:
        return self.x2 - self.x1

    @property
    def height(self) -> int:
        return self.y2 - self.y1

    @property
    def area(self) -> int:
        return self.width * self.height

    @property
    def center(self) -> tuple[int, int]:
        """Returns ``(cx, cy)`` centre pixel."""
        return (self.x1 + self.width // 2, self.y1 + self.height // 2)

    def to_tlwh(self) -> tuple[int, int, int, int]:
        """Convert to ``(top, left, width, height)`` format."""
        return (self.x1, self.y1, self.width, self.height)

    def to_list(self) -> list[int]:
        """Return ``[x1, y1, x2, y2]``."""
        return [self.x1, self.y1, self.x2, self.y2]


@dataclass
class DetectionResult:
    """Single vehicle detection produced by the Detector."""
    bbox: BoundingBox
    confidence: float
    class_id: int
    label: str          # human-readable category e.g. 'car', 'truck'


@dataclass
class FrameDetections:
    """
    All detections for a single video frame.

    Attributes
    ----------
    detections:
        Ordered list of ``DetectionResult`` objects (highest confidence first).
    frame_id:
        Monotonically increasing counter set by the caller.
    inference_time_ms:
        Wall-clock time spent inside the YOLO model (milliseconds).
    annotated_frame:
        BGR frame with bounding boxes drawn; ``None`` if annotation was
        skipped (``annotate=False`` in ``Detector.detect()``).
    """
    detections: list[DetectionResult] = field(default_factory=list)
    frame_id: int = 0
    inference_time_ms: float = 0.0
    annotated_frame: Optional[np.ndarray] = None


# =========================================================================== #
# Detector                                                                     #
# =========================================================================== #

class Detector:
    """
    YOLOv11 vehicle detector.

    Typical usage
    -------------
    >>> from detector.config import DetectorConfig
    >>> from detector.detector import Detector
    >>> import cv2
    >>>
    >>> cfg = DetectorConfig(confidence_threshold=0.5)
    >>> det = Detector(cfg)
    >>>
    >>> frame = cv2.imread("test_frame.jpg")
    >>> result = det.detect(frame, annotate=True)
    >>> cv2.imshow("Detections", result.annotated_frame)

    Parameters
    ----------
    config:
        ``DetectorConfig`` instance. If ``None``, uses library defaults.
    """

    def __init__(self, config: Optional[DetectorConfig] = None) -> None:
        self._config = config or DetectorConfig()
        self._model: YOLO
        self._device: str
        self._model, self._device = load_model(self._config)
        self._frame_counter = 0

        logger.info(
            "Detector initialised | model=%s | device=%s | confidence=%.2f",
            self._config.model_path,
            self._device,
            self._config.confidence_threshold,
        )

    # ----------------------------------------------------------------------- #
    # Public API                                                               #
    # ----------------------------------------------------------------------- #

    def detect(
        self,
        frame: np.ndarray,
        annotate: bool = True,
    ) -> FrameDetections:
        """
        Run YOLOv11 inference on a single BGR frame.

        Parameters
        ----------
        frame:
            OpenCV BGR image as a ``numpy.ndarray`` with shape
            ``(H, W, 3)`` and dtype ``uint8``.
        annotate:
            When ``True`` (default), draws bounding boxes and labels on a
            copy of the frame and stores it in
            ``FrameDetections.annotated_frame``.

        Returns
        -------
        FrameDetections
            Structured detections plus optional annotated frame.

        Raises
        ------
        ValueError
            If *frame* is ``None`` or not a valid BGR image array.
        """
        self._validate_frame(frame)
        self._frame_counter += 1

        t_start = time.perf_counter()
        raw_results = self._run_inference(frame)
        inference_ms = (time.perf_counter() - t_start) * 1000.0

        detections = self._parse_results(raw_results)

        annotated: Optional[np.ndarray] = None
        if annotate:
            annotated = self._annotate_frame(frame, detections)

        result = FrameDetections(
            detections=detections,
            frame_id=self._frame_counter,
            inference_time_ms=round(inference_ms, 2),
            annotated_frame=annotated,
        )

        logger.debug(
            "Frame %d | detections=%d | inference=%.1f ms",
            self._frame_counter,
            len(detections),
            inference_ms,
        )
        return result

    # ----------------------------------------------------------------------- #
    # Properties                                                               #
    # ----------------------------------------------------------------------- #

    @property
    def config(self) -> DetectorConfig:
        """Return the active ``DetectorConfig``."""
        return self._config

    @property
    def device(self) -> str:
        """Return the device string the model is running on."""
        return self._device

    @property
    def model(self) -> YOLO:
        """Return the underlying ``ultralytics.YOLO`` model."""
        return self._model

    # ----------------------------------------------------------------------- #
    # Private helpers                                                           #
    # ----------------------------------------------------------------------- #

    def _validate_frame(self, frame: np.ndarray) -> None:
        if frame is None:
            raise ValueError("Frame must not be None.")
        if not isinstance(frame, np.ndarray):
            raise ValueError(
                f"Frame must be a numpy.ndarray, got {type(frame).__name__}."
            )
        if frame.ndim != 3 or frame.shape[2] != 3:
            raise ValueError(
                f"Frame must be a (H, W, 3) BGR array, got shape {frame.shape}."
            )

    def _run_inference(self, frame: np.ndarray) -> list:
        """
        Execute YOLO inference and return raw Ultralytics ``Results``.

        Uses ``classes`` filtering so YOLO skips irrelevant class heads
        entirely — faster than post-hoc filtering.
        """
        results = self._model.predict(
            source=frame,
            conf=self._config.confidence_threshold,
            iou=self._config.iou_threshold,
            max_det=self._config.max_detections,
            classes=self._config.target_class_ids,
            device=self._device,
            verbose=False,   # suppress per-frame YOLO console spam
        )
        return results

    def _parse_results(self, raw_results: list) -> list[DetectionResult]:
        """
        Convert Ultralytics ``Results`` to a list of ``DetectionResult``.

        Returns detections sorted by confidence (highest first).
        """
        detections: list[DetectionResult] = []

        for result in raw_results:
            if result.boxes is None:
                continue

            boxes = result.boxes

            for i in range(len(boxes)):
                # Coordinates are float; cast to int for pixel-precise bbox
                x1, y1, x2, y2 = boxes.xyxy[i].tolist()
                conf: float = float(boxes.conf[i])
                cls_id: int = int(boxes.cls[i])
                label: str = self._config.class_label_map.get(cls_id, "unknown")
                
                width = x2 - x1
                height = y2 - y1
                area = width * height
                
                # Bike area check: reject if bounding box is too large
                if cls_id == 3 and area > 50000:
                    label = "unknown"
                    
                # Auto rickshaw heuristic: based on size and aspect ratio
                if 10000 < area < 30000 and width > height * 1.2:
                    label = "auto_rickshaw"

                det = DetectionResult(
                    bbox=BoundingBox(
                        x1=int(x1), y1=int(y1),
                        x2=int(x2), y2=int(y2),
                    ),
                    confidence=round(conf, 4),
                    class_id=cls_id,
                    label=label,
                )
                detections.append(det)

        # Sort by confidence descending
        detections.sort(key=lambda d: d.confidence, reverse=True)
        return detections

    def _annotate_frame(
        self,
        frame: np.ndarray,
        detections: list[DetectionResult],
    ) -> np.ndarray:
        """
        Draw bounding boxes and labels onto a copy of *frame*.

        Each vehicle category is drawn in a distinct BGR colour defined in
        ``DetectorConfig.annotation_colors``.

        Parameters
        ----------
        frame:
            Original BGR frame (will NOT be modified in-place).
        detections:
            Parsed detections for this frame.

        Returns
        -------
        np.ndarray
            Annotated BGR frame copy.
        """
        annotated = frame.copy()
        cfg = self._config

        for det in detections:
            color = cfg.annotation_colors.get(
                det.label,
                cfg.annotation_colors["unknown"],
            )
            bbox = det.bbox

            # Bounding box rectangle
            cv2.rectangle(
                annotated,
                (bbox.x1, bbox.y1),
                (bbox.x2, bbox.y2),
                color,
                cfg.annotation_box_thickness,
            )

            # Label background for readability
            label_text = f"{det.label} {det.confidence:.2f}"
            (text_w, text_h), baseline = cv2.getTextSize(
                label_text,
                cv2.FONT_HERSHEY_SIMPLEX,
                cfg.annotation_font_scale,
                1,
            )
            label_y_top = max(bbox.y1 - text_h - baseline - 4, 0)
            cv2.rectangle(
                annotated,
                (bbox.x1, label_y_top),
                (bbox.x1 + text_w + 4, bbox.y1),
                color,
                cv2.FILLED,
            )

            # Label text — use black for light colours, white otherwise
            brightness = 0.299 * color[2] + 0.587 * color[1] + 0.114 * color[0]
            text_color = (0, 0, 0) if brightness > 128 else (255, 255, 255)
            cv2.putText(
                annotated,
                label_text,
                (bbox.x1 + 2, bbox.y1 - baseline - 2),
                cv2.FONT_HERSHEY_SIMPLEX,
                cfg.annotation_font_scale,
                text_color,
                thickness=1,
                lineType=cv2.LINE_AA,
            )

        return annotated
