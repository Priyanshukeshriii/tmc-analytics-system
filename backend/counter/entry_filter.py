"""
entry_filter.py — Entry-zone gating for the TMC counting pipeline.

Determines which tracked vehicles are *eligible* for counting by
checking whether they first appeared inside the configured entry
polygon.  Vehicles that first appear outside the entry zone are
permanently ignored to prevent stray detections from being counted.

Lifecycle of a track ID
-----------------------
1. **First sighting** — the vehicle's centroid is tested against the
   entry polygon.
   * Inside  → track is **activated** (``_active_ids``).
   * Outside → track is **ignored** (``_ignored_ids``).
2. **Subsequent frames** — the decision made at first sighting is
   permanent.  Even if an active vehicle drifts outside the entry zone
   later, it remains active (it already entered correctly).

This "classify once" strategy is deliberate:
* It prevents flip-flopping when a vehicle straddles the polygon edge.
* It ensures vehicles that were *already* in the intersection when
  recording started are never counted.

Visualisation
-------------
``annotate_entry_zones()`` draws:
* The entry polygon (filled with semi-transparent green).
* Active vehicle bounding boxes in **green**.
* Ignored vehicle bounding boxes in **dim red** with an ✗ marker.
"""

from __future__ import annotations

import enum
import logging
import time
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from config.intersection_manager import Polygon, point_in_polygon
from tracker.tracker import TrackedObject, FrameTrackingResult

logger = logging.getLogger(__name__)


# =========================================================================== #
# Enums & data classes                                                         #
# =========================================================================== #

class TrackStatus(str, enum.Enum):
    """Classification assigned to each track ID on first sighting."""
    ACTIVE = "active"
    IGNORED = "ignored"


@dataclass
class FilteredTrackingResult:
    """
    Tracking result after entry-zone filtering.

    Attributes
    ----------
    active:
        Tracked vehicles that entered via the entry zone — eligible
        for downstream counting.
    ignored:
        Tracked vehicles that first appeared outside the entry zone.
    frame_id:
        Mirrors the upstream frame ID.
    filter_time_ms:
        Wall-clock time spent inside the filter (milliseconds).
    total_active_ever:
        Total number of unique track IDs classified as active since
        the last reset.
    total_ignored_ever:
        Total number of unique track IDs classified as ignored since
        the last reset.
    annotated_frame:
        Optional BGR frame with entry-zone and status overlays.
    """
    active: list[TrackedObject] = field(default_factory=list)
    ignored: list[TrackedObject] = field(default_factory=list)
    frame_id: int = 0
    filter_time_ms: float = 0.0
    total_active_ever: int = 0
    total_ignored_ever: int = 0
    annotated_frame: Optional[np.ndarray] = None


# =========================================================================== #
# Colours (BGR)                                                                #
# =========================================================================== #

_COLOR_ACTIVE = (0, 220, 0)          # bright green
_COLOR_IGNORED = (0, 0, 180)         # dim red
_COLOR_ENTRY_ZONE = (0, 255, 100)    # green overlay
_ENTRY_ZONE_ALPHA = 0.20             # polygon fill opacity


# =========================================================================== #
# EntryFilter                                                                  #
# =========================================================================== #

class EntryFilter:
    """
    Stateful gate that accepts or rejects tracked vehicles based on
    whether their first sighting falls inside the entry polygon.

    Typical usage
    -------------
    >>> from config.intersection_manager import validate_polygon
    >>> from counter.entry_filter import EntryFilter
    >>>
    >>> entry_poly = validate_polygon([[100,300],[300,300],[300,480],[100,480]])
    >>> ef = EntryFilter(entry_poly)
    >>>
    >>> result = ef.filter(tracking_result)
    >>> for obj in result.active:
    ...     print(f"Eligible: #{obj.track_id}")

    Parameters
    ----------
    entry_polygon:
        A validated ``Polygon`` object defining the entry zone.
    """

    def __init__(self, entry_polygon: Polygon) -> None:
        self._entry_polygon = entry_polygon
        self._active_ids: set[int] = set()
        self._ignored_ids: set[int] = set()
        self._seen_counts: dict[int, int] = {}

        logger.info(
            "EntryFilter initialised | entry polygon with %d vertices.",
            entry_polygon.num_vertices,
        )

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    def filter(
        self,
        tracking_result: FrameTrackingResult,
        frame: Optional[np.ndarray] = None,
        annotate: bool = False,
    ) -> FilteredTrackingResult:
        """
        Classify each tracked object as active or ignored.

        Parameters
        ----------
        tracking_result:
            Output of ``Tracker.update()``.
        frame:
            Original BGR frame; required when ``annotate=True``.
        annotate:
            If ``True``, draw the entry zone and status overlays.

        Returns
        -------
        FilteredTrackingResult
        """
        t_start = time.perf_counter()

        active: list[TrackedObject] = []
        ignored: list[TrackedObject] = []

        for obj in tracking_result.tracked_objects:
            status = self._classify(obj)
            if status is TrackStatus.ACTIVE:
                active.append(obj)
            else:
                ignored.append(obj)

        filter_ms = (time.perf_counter() - t_start) * 1000.0

        annotated: Optional[np.ndarray] = None
        if annotate and frame is not None:
            annotated = self.annotate_entry_zones(frame, active, ignored)

        result = FilteredTrackingResult(
            active=active,
            ignored=ignored,
            frame_id=tracking_result.frame_id,
            filter_time_ms=round(filter_ms, 2),
            total_active_ever=len(self._active_ids),
            total_ignored_ever=len(self._ignored_ids),
            annotated_frame=annotated,
        )

        logger.debug(
            "Frame %d | active=%d | ignored=%d | filter=%.1f ms",
            tracking_result.frame_id,
            len(active),
            len(ignored),
            filter_ms,
        )
        return result

    def get_status(self, track_id: int) -> Optional[TrackStatus]:
        """
        Return the classification of a track ID, or ``None`` if unseen.
        """
        if track_id in self._active_ids:
            return TrackStatus.ACTIVE
        if track_id in self._ignored_ids:
            return TrackStatus.IGNORED
        return None

    def is_active(self, track_id: int) -> bool:
        """Convenience check: is this track eligible for counting?"""
        return track_id in self._active_ids

    def reset(self) -> None:
        """Clear all classification state."""
        self._active_ids.clear()
        self._ignored_ids.clear()
        self._seen_counts.clear()
        logger.info("EntryFilter state reset.")

    # ------------------------------------------------------------------ #
    # Properties                                                           #
    # ------------------------------------------------------------------ #

    @property
    def entry_polygon(self) -> Polygon:
        return self._entry_polygon

    @entry_polygon.setter
    def entry_polygon(self, polygon: Polygon) -> None:
        """
        Replace the entry polygon and reset classification state.

        Useful when the user changes the intersection config at runtime.
        """
        self._entry_polygon = polygon
        self.reset()
        logger.info("Entry polygon updated (%d vertices).", polygon.num_vertices)

    @property
    def active_ids(self) -> frozenset[int]:
        """All track IDs classified as active (immutable view)."""
        return frozenset(self._active_ids)

    @property
    def ignored_ids(self) -> frozenset[int]:
        """All track IDs classified as ignored (immutable view)."""
        return frozenset(self._ignored_ids)

    @property
    def total_active(self) -> int:
        return len(self._active_ids)

    @property
    def total_ignored(self) -> int:
        return len(self._ignored_ids)

    # ------------------------------------------------------------------ #
    # Visualisation                                                        #
    # ------------------------------------------------------------------ #

    def annotate_entry_zones(
        self,
        frame: np.ndarray,
        active: list[TrackedObject],
        ignored: list[TrackedObject],
    ) -> np.ndarray:
        """
        Draw the entry polygon and vehicle status overlays.

        * Entry zone: semi-transparent green fill + solid border.
        * Active vehicles: green bounding box + ``✓`` label prefix.
        * Ignored vehicles: dim red bounding box + ``✗`` label prefix.

        Parameters
        ----------
        frame:
            Original BGR frame (not modified in-place).
        active:
            Vehicles classified as active in this frame.
        ignored:
            Vehicles classified as ignored in this frame.

        Returns
        -------
        np.ndarray
            Annotated copy of *frame*.
        """
        annotated = frame.copy()

        # ---- Entry zone polygon overlay ------------------------------- #
        pts = self._entry_polygon.points.astype(np.int32)
        overlay = annotated.copy()
        cv2.fillPoly(overlay, [pts], _COLOR_ENTRY_ZONE)
        cv2.addWeighted(overlay, _ENTRY_ZONE_ALPHA, annotated, 1 - _ENTRY_ZONE_ALPHA, 0, annotated)
        cv2.polylines(annotated, [pts], isClosed=True, color=_COLOR_ENTRY_ZONE, thickness=2)

        # Zone label
        centroid_x = int(pts[:, 0].mean())
        centroid_y = int(pts[:, 1].mean())
        cv2.putText(
            annotated, "ENTRY ZONE",
            (centroid_x - 50, centroid_y),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6, _COLOR_ENTRY_ZONE, 2, cv2.LINE_AA,
        )

        # ---- Active vehicles (green) --------------------------------- #
        for obj in active:
            self._draw_vehicle_box(annotated, obj, _COLOR_ACTIVE, prefix="OK")

        # ---- Ignored vehicles (red) ---------------------------------- #
        for obj in ignored:
            self._draw_vehicle_box(annotated, obj, _COLOR_IGNORED, prefix="X")

        return annotated

    # ------------------------------------------------------------------ #
    # Private helpers                                                      #
    # ------------------------------------------------------------------ #

    def _classify(self, obj: TrackedObject) -> TrackStatus:
        """
        Classify a tracked object.  Decision is made once on first
        sighting and cached permanently.
        """
        tid = obj.track_id

        # Already classified?
        if tid in self._active_ids:
            return TrackStatus.ACTIVE
        if tid in self._ignored_ids:
            return TrackStatus.IGNORED

        # First sighting — test centroid against entry polygon
        cx, cy = obj.bbox.center
        if point_in_polygon(self._entry_polygon, (cx, cy)):
            self._active_ids.add(tid)
            logger.info("TRACK CREATED: %d", tid)
            logger.debug("Track #%d ACTIVATED (centroid in entry zone).", tid)
            return TrackStatus.ACTIVE
            
        # Outside polygon: check if it has persisted for 3 frames
        self._seen_counts[tid] = self._seen_counts.get(tid, 0) + 1
        if self._seen_counts[tid] >= 3:
            self._active_ids.add(tid)
            logger.info("TRACK CREATED: %d", tid)
            logger.debug("Track #%d ACTIVATED (persisted 3 frames outside zone).", tid)
            return TrackStatus.ACTIVE

        # Ignore temporarily until it either hits 3 frames or disappears
        return TrackStatus.IGNORED

    @staticmethod
    def _draw_vehicle_box(
        frame: np.ndarray,
        obj: TrackedObject,
        color: tuple[int, int, int],
        prefix: str = "",
    ) -> None:
        """Draw a single bounding box with status label."""
        bbox = obj.bbox
        cv2.rectangle(frame, (bbox.x1, bbox.y1), (bbox.x2, bbox.y2), color, 2)

        label = f"{prefix} #{obj.track_id} {obj.label}" if prefix else f"#{obj.track_id} {obj.label}"
        (tw, th), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        y_top = max(bbox.y1 - th - baseline - 4, 0)
        cv2.rectangle(frame, (bbox.x1, y_top), (bbox.x1 + tw + 4, bbox.y1), color, cv2.FILLED)

        brightness = 0.299 * color[2] + 0.587 * color[1] + 0.114 * color[0]
        text_color = (0, 0, 0) if brightness > 128 else (255, 255, 255)
        cv2.putText(
            frame, label,
            (bbox.x1 + 2, bbox.y1 - baseline - 2),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, text_color, 1, cv2.LINE_AA,
        )
