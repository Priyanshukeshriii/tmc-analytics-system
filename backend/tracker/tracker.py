"""
tracker.py — Vehicle tracker for the TMC pipeline.

Bridges the Detector output (``FrameDetections``) and ByteTrack to
produce ``TrackedObject`` instances with persistent IDs that survive
across frames and temporary occlusions.

Data classes
------------
TrackedObject       — single tracked vehicle: track_id + bbox + class + conf.
FrameTrackingResult — all tracked objects for one frame, plus timing info.

Class
-----
Tracker             — stateful object that feeds each frame's detections
                      through ByteTrack and returns tracking results.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from detector.detector import BoundingBox, DetectionResult, FrameDetections
from tracker.bytetrack_manager import ByteTrackManager, TrackerConfig

logger = logging.getLogger(__name__)


# =========================================================================== #
# Data classes                                                                 #
# =========================================================================== #

@dataclass
class TrackedObject:
    """
    A single tracked vehicle with a persistent ID.

    Attributes
    ----------
    track_id:
        Persistent integer ID assigned by ByteTrack.
        Survives across frames and short occlusions.
    bbox:
        Current bounding box in the latest frame.
    confidence:
        Detection confidence in the latest frame.
    class_id:
        COCO class ID of the detected vehicle.
    label:
        Human-readable vehicle category (e.g. ``"car"``).
    """
    track_id: int
    bbox: BoundingBox
    confidence: float
    class_id: int
    label: str

    def to_dict(self) -> dict:
        """Serialise for JSON / API output."""
        return {
            "track_id": self.track_id,
            "class": self.label,
            "class_id": self.class_id,
            "confidence": self.confidence,
            "bbox": self.bbox.to_list(),
        }


@dataclass
class FrameTrackingResult:
    """
    Tracking output for a single video frame.

    Attributes
    ----------
    tracked_objects:
        List of ``TrackedObject`` instances in this frame.
    frame_id:
        Monotonically increasing counter (mirrors ``FrameDetections.frame_id``).
    active_track_count:
        Number of distinct tracks currently alive (including occluded ones
        that ByteTrack is still buffering).
    tracking_time_ms:
        Wall-clock time spent inside the ByteTrack update (milliseconds).
    annotated_frame:
        Optional BGR frame with tracked bounding boxes and IDs drawn.
    """
    tracked_objects: list[TrackedObject] = field(default_factory=list)
    frame_id: int = 0
    active_track_count: int = 0
    tracking_time_ms: float = 0.0
    annotated_frame: Optional[np.ndarray] = None


# =========================================================================== #
# Annotation colours (BGR) — matches detector config defaults                  #
# =========================================================================== #

_TRACK_COLORS: dict[str, tuple[int, int, int]] = {
    "car": (0, 200, 255),
    "motorcycle": (0, 255, 128),
    "bus": (255, 100, 0),
    "truck": (180, 0, 255),
    "unknown": (200, 200, 200),
}


# =========================================================================== #
# Tracker                                                                      #
# =========================================================================== #

class Tracker:
    """
    Stateful vehicle tracker.

    Consumes ``FrameDetections`` from the Detector and produces
    ``FrameTrackingResult`` with persistent track IDs.

    Typical usage
    -------------
    >>> from detector.detector import Detector
    >>> from tracker.tracker import Tracker
    >>>
    >>> det = Detector()
    >>> trk = Tracker()
    >>>
    >>> frame = cv2.imread("frame.jpg")
    >>> detections = det.detect(frame, annotate=False)
    >>> result = trk.update(detections, frame=frame, annotate=True)
    >>>
    >>> for obj in result.tracked_objects:
    ...     print(obj.to_dict())
    {'track_id': 5, 'class': 'car', 'bbox': [...], ...}

    Parameters
    ----------
    config:
        ``TrackerConfig`` instance.  If ``None``, uses library defaults.
    """

    def __init__(self, config: Optional[TrackerConfig] = None) -> None:
        self._config = config or TrackerConfig()
        self._manager = ByteTrackManager(self._config)
        self._seen_track_ids: set[int] = set()

        logger.info("Tracker initialised.")

    # ----------------------------------------------------------------------- #
    # Public API                                                               #
    # ----------------------------------------------------------------------- #

    def update(
        self,
        frame_detections: FrameDetections,
        frame: Optional[np.ndarray] = None,
        annotate: bool = False,
    ) -> FrameTrackingResult:
        """
        Process one frame's detections through ByteTrack.

        Parameters
        ----------
        frame_detections:
            Output of ``Detector.detect()``.
        frame:
            Original BGR frame; required when ``annotate=True``.
        annotate:
            If ``True``, draw tracked bounding boxes and IDs on a copy
            of *frame*.

        Returns
        -------
        FrameTrackingResult
        """
        detections = frame_detections.detections

        if len(detections) == 0:
            return FrameTrackingResult(
                frame_id=frame_detections.frame_id,
                active_track_count=len(self._seen_track_ids),
            )

        # ---- Convert to numpy arrays for supervision -------------------- #
        xyxy = np.array(
            [[d.bbox.x1, d.bbox.y1, d.bbox.x2, d.bbox.y2] for d in detections],
            dtype=np.float32,
        )
        confidence = np.array(
            [d.confidence for d in detections], dtype=np.float32
        )
        class_ids = np.array(
            [d.class_id for d in detections], dtype=int
        )

        # Build a label lookup so we can recover the label after tracking
        # (ByteTrack may reorder / filter detections)
        det_label_map: dict[int, str] = {
            d.class_id: d.label for d in detections
        }

        sv_dets = self._manager.to_sv_detections(xyxy, confidence, class_ids)

        # ---- Run ByteTrack ---------------------------------------------- #
        t_start = time.perf_counter()
        tracked_dets = self._manager.update(sv_dets)
        tracking_ms = (time.perf_counter() - t_start) * 1000.0

        # ---- Convert back to TrackedObject list ------------------------- #
        tracked_objects: list[TrackedObject] = []

        if tracked_dets.tracker_id is not None:
            for i in range(len(tracked_dets.tracker_id)):
                tid = int(tracked_dets.tracker_id[i])
                x1, y1, x2, y2 = tracked_dets.xyxy[i].tolist()
                cls_id = int(tracked_dets.class_id[i])
                conf = float(tracked_dets.confidence[i])
                label = det_label_map.get(cls_id, "unknown")

                self._seen_track_ids.add(tid)

                tracked_objects.append(
                    TrackedObject(
                        track_id=tid,
                        bbox=BoundingBox(
                            x1=int(x1), y1=int(y1),
                            x2=int(x2), y2=int(y2),
                        ),
                        confidence=round(conf, 4),
                        class_id=cls_id,
                        label=label,
                    )
                )

        # ---- Optional annotation ---------------------------------------- #
        annotated: Optional[np.ndarray] = None
        if annotate and frame is not None:
            annotated = self._annotate_tracks(frame, tracked_objects)

        result = FrameTrackingResult(
            tracked_objects=tracked_objects,
            frame_id=frame_detections.frame_id,
            active_track_count=len(tracked_objects),
            tracking_time_ms=round(tracking_ms, 2),
            annotated_frame=annotated,
        )

        logger.debug(
            "Frame %d | tracks=%d | tracking=%.1f ms",
            frame_detections.frame_id,
            len(tracked_objects),
            tracking_ms,
        )
        return result

    def reset(self) -> None:
        """Reset tracker state and clear the seen-IDs set."""
        self._manager.reset()
        self._seen_track_ids.clear()
        logger.info("Tracker state reset.")

    # ----------------------------------------------------------------------- #
    # Properties                                                               #
    # ----------------------------------------------------------------------- #

    @property
    def config(self) -> TrackerConfig:
        """Return the active ``TrackerConfig``."""
        return self._config

    @property
    def seen_track_ids(self) -> frozenset[int]:
        """Return all track IDs ever assigned in this session (immutable view)."""
        return frozenset(self._seen_track_ids)

    @property
    def total_unique_tracks(self) -> int:
        """Total number of unique track IDs seen since last reset."""
        return len(self._seen_track_ids)

    # ----------------------------------------------------------------------- #
    # Private helpers                                                          #
    # ----------------------------------------------------------------------- #

    def _annotate_tracks(
        self,
        frame: np.ndarray,
        tracked_objects: list[TrackedObject],
    ) -> np.ndarray:
        """Draw tracked bounding boxes with IDs and labels."""
        annotated = frame.copy()

        for obj in tracked_objects:
            color = _TRACK_COLORS.get(obj.label, _TRACK_COLORS["unknown"])
            bbox = obj.bbox

            # Bounding box
            cv2.rectangle(
                annotated,
                (bbox.x1, bbox.y1),
                (bbox.x2, bbox.y2),
                color,
                2,
            )

            # Label: "#{track_id} car 0.87"
            label_text = f"#{obj.track_id} {obj.label} {obj.confidence:.2f}"
            (tw, th), baseline = cv2.getTextSize(
                label_text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1,
            )
            label_y_top = max(bbox.y1 - th - baseline - 4, 0)
            cv2.rectangle(
                annotated,
                (bbox.x1, label_y_top),
                (bbox.x1 + tw + 6, bbox.y1),
                color,
                cv2.FILLED,
            )

            brightness = 0.299 * color[2] + 0.587 * color[1] + 0.114 * color[0]
            text_color = (0, 0, 0) if brightness > 128 else (255, 255, 255)
            cv2.putText(
                annotated,
                label_text,
                (bbox.x1 + 3, bbox.y1 - baseline - 2),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                text_color,
                thickness=1,
                lineType=cv2.LINE_AA,
            )

        return annotated
