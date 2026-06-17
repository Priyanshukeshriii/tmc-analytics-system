"""
direction_classifier.py — Movement classification for eligible tracked vehicles.

Determines whether a tracked vehicle performs a left turn, right turn,
or straight movement by checking when it reaches an exit zone.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from config.intersection_manager import IntersectionManager
from counter.entry_filter import FilteredTrackingResult
from tracker.tracker import TrackedObject

logger = logging.getLogger(__name__)


# =========================================================================== #
# Data classes                                                                 #
# =========================================================================== #

@dataclass
class MovementResult:
    """A confirmed movement decision for a single vehicle."""
    track_id: int
    class_id: int
    label: str
    movement: str  # "left", "right", or "straight"

    def to_dict(self) -> dict:
        """Serialise for JSON / API output."""
        return {
            "track_id": self.track_id,
            "class": self.label,
            "movement": self.movement
        }


@dataclass
class ClassificationSummary:
    """Output of the direction classifier for a single frame."""
    new_movements: list[MovementResult] = field(default_factory=list)
    frame_id: int = 0
    classification_time_ms: float = 0.0
    annotated_frame: Optional[np.ndarray] = None


# =========================================================================== #
# Colours (BGR) for Visualisation                                              #
# =========================================================================== #

_EXIT_COLORS = {
    "left": (0, 255, 255),      # Yellow
    "straight": (255, 255, 0),  # Cyan
    "right": (255, 0, 255),     # Magenta
}
_ZONE_ALPHA = 0.20


# =========================================================================== #
# DirectionClassifier                                                          #
# =========================================================================== #

class DirectionClassifier:
    """
    Determines vehicle movement (left, right, straight) by checking when
    active vehicles reach an exit zone.

    Features:
    * **Avoids duplicate decisions**: Once a track ID is classified, it
      is permanently cached and never re-evaluated.
    * **Configurable thresholds**: ``min_frames_in_zone`` ensures that
      spurious 1-frame boundary jitters don't trigger a false decision.
    * **Partial trajectory handling**: Vehicles that disappear before
      reaching an exit zone are simply never classified (no false output).

    Typical usage
    -------------
    >>> classifier = DirectionClassifier(mgr, "main_st", min_frames_in_zone=2)
    >>> summary = classifier.classify(filtered_result)
    >>> for mov in summary.new_movements:
    ...     print(f"Vehicle {mov.track_id} turned {mov.movement}")
    """

    def __init__(
        self,
        intersection_manager: IntersectionManager,
        intersection_id: str,
        min_frames_in_zone: int = 1,
    ) -> None:
        self._intersection_manager = intersection_manager
        self.intersection_id = intersection_id
        self.min_frames_in_zone = max(1, min_frames_in_zone)

        # Caches
        self._decisions: dict[int, MovementResult] = {}
        self._zone_counts: dict[int, dict[str, int]] = {}

        logger.info(
            "DirectionClassifier initialised | int_id='%s' | min_frames=%d",
            intersection_id, self.min_frames_in_zone
        )

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    def classify(
        self,
        filtered_result: FilteredTrackingResult,
        frame: Optional[np.ndarray] = None,
        annotate: bool = False,
    ) -> ClassificationSummary:
        """
        Processes active vehicles and returns newly classified movements.

        Parameters
        ----------
        filtered_result:
            Output from ``EntryFilter.filter()``. Only ``active`` vehicles
            are considered.
        frame:
            Original or already-annotated BGR frame.
        annotate:
            If ``True``, draws exit zones and highlights classified vehicles.

        Returns
        -------
        ClassificationSummary
        """
        t_start = time.perf_counter()
        new_movements: list[MovementResult] = []

        for obj in filtered_result.active:
            tid = obj.track_id

            # 1. Skip if already permanently classified
            if tid in self._decisions:
                continue

            # 2. Check which exit zone the centroid is in
            cx, cy = obj.bbox.center
            direction = self._intersection_manager.classify_exit_zone(
                self.intersection_id, (cx, cy)
            )

            # 3. Accumulate frames in zone and commit if threshold reached
            if direction:
                counts = self._zone_counts.setdefault(tid, {})
                counts[direction] = counts.get(direction, 0) + 1

                if counts[direction] >= self.min_frames_in_zone:
                    result = MovementResult(
                        track_id=tid,
                        class_id=obj.class_id,
                        label=obj.label,
                        movement=direction,
                    )
                    self._decisions[tid] = result
                    new_movements.append(result)
                    logger.debug("Track #%d classified as %s", tid, direction)

        class_ms = (time.perf_counter() - t_start) * 1000.0

        annotated: Optional[np.ndarray] = None
        if annotate and frame is not None:
            annotated = self._annotate(frame, filtered_result.active)

        return ClassificationSummary(
            new_movements=new_movements,
            frame_id=filtered_result.frame_id,
            classification_time_ms=round(class_ms, 2),
            annotated_frame=annotated,
        )

    def get_decision(self, track_id: int) -> Optional[MovementResult]:
        """Return the classification for a track ID if one has been made."""
        return self._decisions.get(track_id)

    @property
    def all_decisions(self) -> dict[int, MovementResult]:
        """A copy of all decisions made since the last reset."""
        return dict(self._decisions)

    def reset(self) -> None:
        """Clear all classification state and frame counters."""
        self._decisions.clear()
        self._zone_counts.clear()
        logger.info("DirectionClassifier state reset.")

    # ------------------------------------------------------------------ #
    # Visualisation                                                        #
    # ------------------------------------------------------------------ #

    def _annotate(
        self,
        frame: np.ndarray,
        active_objects: list[TrackedObject],
    ) -> np.ndarray:
        """Draw exit zones and highlight classified vehicles."""
        annotated = frame.copy()

        try:
            cfg = self._intersection_manager.get(self.intersection_id)
        except KeyError:
            return annotated

        # ---- Draw exit zones ----------------------------------------- #
        overlay = annotated.copy()
        zone_mapping = {
            "left_exit_zone": "left",
            "right_exit_zone": "right",
            "straight_exit_zone": "straight",
        }

        for zone_key, dir_name in zone_mapping.items():
            poly = cfg.get_zone(zone_key)
            if poly is not None:
                color = _EXIT_COLORS[dir_name]
                pts = poly.points.astype(np.int32)

                # Fill & border
                cv2.fillPoly(overlay, [pts], color)
                cv2.polylines(annotated, [pts], isClosed=True, color=color, thickness=2)

                # Label
                cx, cy = int(pts[:, 0].mean()), int(pts[:, 1].mean())
                cv2.putText(
                    annotated, f"EXIT: {dir_name.upper()}",
                    (cx - 40, cy),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2, cv2.LINE_AA
                )

        cv2.addWeighted(overlay, _ZONE_ALPHA, annotated, 1 - _ZONE_ALPHA, 0, annotated)

        # ---- Highlight classified vehicles --------------------------- #
        for obj in active_objects:
            decision = self._decisions.get(obj.track_id)
            if decision:
                color = _EXIT_COLORS[decision.movement]
                bbox = obj.bbox

                # Thicker bounding box
                cv2.rectangle(
                    annotated,
                    (bbox.x1, bbox.y1),
                    (bbox.x2, bbox.y2),
                    color,
                    3
                )

                # Overwrite label with [DIRECTION]
                label = f"#{obj.track_id} [{decision.movement.upper()}]"
                (tw, th), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
                y_top = max(bbox.y1 - th - baseline - 4, 0)

                cv2.rectangle(
                    annotated,
                    (bbox.x1, y_top),
                    (bbox.x1 + tw + 4, bbox.y1),
                    color,
                    cv2.FILLED
                )
                cv2.putText(
                    annotated, label,
                    (bbox.x1 + 2, bbox.y1 - baseline - 2),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2, cv2.LINE_AA
                )

        return annotated
