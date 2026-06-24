"""
direction_classifier.py — SCATS-style movement classification for tracked vehicles.

Determines vehicle movement by tracking BOTH the entry direction (approach road)
and exit direction (departure road) through a 4-leg intersection.

Movement Classification
-----------------------
Each vehicle is classified using a two-step process:
1. **Entry Direction**: Which approach road (N/S/E/W) did the vehicle enter from?
2. **Exit Direction**: Which approach road (N/S/E/W) did the vehicle depart to?

The (entry, exit) pair is looked up in ``MOVEMENT_MAP`` to produce the
final movement label (e.g. "Southbound Left").

No movement event is emitted until BOTH entry and exit are detected.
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
# SCATS Movement Lookup Table                                                  #
# =========================================================================== #

MOVEMENT_MAP: dict[tuple[str, str], tuple[str, str]] = {
    # South Approach
    ("South", "North"): ("Southbound", "Straight"),
    ("South", "East"):  ("Southbound", "Left"),
    ("South", "West"):  ("Southbound", "Right"),

    # North Approach
    ("North", "South"): ("Northbound", "Straight"),
    ("North", "West"):  ("Northbound", "Left"),
    ("North", "East"):  ("Northbound", "Right"),

    # East Approach
    ("East", "West"):   ("Eastbound", "Straight"),
    ("East", "South"):  ("Eastbound", "Left"),
    ("East", "North"):  ("Eastbound", "Right"),

    # West Approach
    ("West", "East"):   ("Westbound", "Straight"),
    ("West", "North"):  ("Westbound", "Left"),
    ("West", "South"):  ("Westbound", "Right"),
}

# U-Turn: same entry and exit
_UTURN_BOUND_MAP = {
    "North": "Northbound",
    "South": "Southbound",
    "East": "Eastbound",
    "West": "Westbound",
}


# =========================================================================== #
# Data classes                                                                 #
# =========================================================================== #

@dataclass
class MovementResult:
    """A confirmed movement decision for a single vehicle."""
    track_id: int
    class_id: int
    label: str
    movement: str           # "Left", "Right", "Straight", "U-Turn"
    entry_direction: str    # "North", "South", "East", "West"
    exit_direction: str     # "North", "South", "East", "West"
    bound_direction: str    # "Northbound", "Southbound", "Eastbound", "Westbound"
    speed: Optional[float] = None

    def to_dict(self) -> dict:
        """Serialise for JSON / API output."""
        return {
            "track_id": self.track_id,
            "class": self.label,
            "movement": self.movement,
            "entry_direction": self.entry_direction,
            "exit_direction": self.exit_direction,
            "bound_direction": self.bound_direction,
            "speed": self.speed,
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

_ZONE_COLORS = {
    "North": (255, 200, 0),     # Cyan-ish
    "South": (0, 200, 255),     # Orange-ish
    "East": (255, 0, 255),      # Magenta
    "West": (0, 255, 255),      # Yellow
}
_MOVEMENT_COLORS = {
    "Left": (0, 255, 255),      # Yellow
    "Right": (255, 0, 255),     # Magenta
    "Straight": (255, 255, 0),  # Cyan
    "U-Turn": (0, 0, 255),      # Red
}
_ZONE_ALPHA = 0.20


# =========================================================================== #
# DirectionClassifier                                                          #
# =========================================================================== #

class DirectionClassifier:
    """
    SCATS-style movement classifier using entry/exit direction pairs.

    Determines vehicle movement by detecting which directional zone
    (North/South/East/West) a vehicle enters from AND exits to, then
    looking up the movement in ``MOVEMENT_MAP``.

    Features:
    * **No event until both entry + exit detected**: Prevents incomplete data.
    * **Avoids duplicate decisions**: Once a track ID is classified, it
      is permanently cached and never re-evaluated.
    * **Trajectory fallback**: Vehicles that never reach an exit zone
      use trajectory angle analysis after sufficient frames.
    * **Lost-track cleanup**: When a track disappears, it is immediately
      classified from its trajectory if possible.

    Typical usage
    -------------
    >>> classifier = DirectionClassifier(mgr, "main_st")
    >>> summary = classifier.classify(filtered_result)
    >>> for mov in summary.new_movements:
    ...     print(f"Vehicle {mov.track_id}: {mov.bound_direction} {mov.movement}")
    """

    def __init__(
        self,
        intersection_manager: IntersectionManager,
        intersection_id: str,
        min_frames_in_zone: int = 1,
        frame_width: int = 1920,
        frame_height: int = 1080,
    ) -> None:
        self._intersection_manager = intersection_manager
        self.intersection_id = intersection_id
        self.min_frames_in_zone = max(1, min_frames_in_zone)
        self.frame_width = frame_width
        self.frame_height = frame_height

        # ---- FIX: Aggressive fallback thresholds ----
        # Old values: 8 frames, 118px distance — way too high for tracks
        # that only survive 2-3 frames. New: 3 frames, 30px.
        self._fallback_min_frames = 3
        self._fallback_min_distance = 30.0

        # Caches
        self._decisions: dict[int, MovementResult] = {}
        self._entry_directions: dict[int, str] = {}           # track_id → "North"/"South"/etc.
        self._entry_zone_counts: dict[int, dict[str, int]] = {}  # track_id → {zone: frame_count}
        self._exit_zone_counts: dict[int, dict[str, int]] = {}   # track_id → {zone: frame_count}
        self._centroids_history: dict[int, list[tuple[float, float, int]]] = {}
        # Store last-seen TrackedObject for lost-track classification
        self._last_seen_objects: dict[int, TrackedObject] = {}
        # Track IDs seen in the previous frame (for lost-track detection)
        self._previous_active_ids: set[int] = set()

        logger.info(
            "DirectionClassifier initialised | int_id='%s' | min_frames=%d | "
            "fallback_dist=%.1f | fallback_frames=%d | resolution=%dx%d",
            intersection_id, self.min_frames_in_zone,
            self._fallback_min_distance, self._fallback_min_frames,
            frame_width, frame_height,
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
            If ``True``, draws directional zones and highlights classified vehicles.

        Returns
        -------
        ClassificationSummary
        """
        t_start = time.perf_counter()
        new_movements: list[MovementResult] = []

        current_active_ids: set[int] = set()

        for obj in filtered_result.active:
            tid = obj.track_id
            current_active_ids.add(tid)

            # Save the TrackedObject for lost-track classification
            self._last_seen_objects[tid] = obj

            # 1. Skip if already permanently classified
            if tid in self._decisions:
                continue

            # 2. Get centroid and record history
            cx, cy = obj.bbox.center

            if tid not in self._centroids_history:
                self._centroids_history[tid] = []
            self._centroids_history[tid].append((cx, cy, filtered_result.frame_id))
            history = self._centroids_history[tid]

            # 3. Detect which directional zone the centroid is in
            current_zone = self._intersection_manager.classify_approach_zone(
                self.intersection_id, (cx, cy)
            )

            if current_zone:
                # --- Step 1: Determine ENTRY direction ---
                if tid not in self._entry_directions:
                    counts = self._entry_zone_counts.setdefault(tid, {})
                    counts[current_zone] = counts.get(current_zone, 0) + 1

                    if counts[current_zone] >= self.min_frames_in_zone:
                        self._entry_directions[tid] = current_zone
                        logger.info(
                            "TRACK %d | ENTRY DETECTED: %s",
                            tid, current_zone,
                        )
                else:
                    # --- Step 2: Determine EXIT direction ---
                    entry_dir = self._entry_directions[tid]

                    # Exit must be a DIFFERENT zone than entry
                    if current_zone != entry_dir:
                        counts = self._exit_zone_counts.setdefault(tid, {})
                        counts[current_zone] = counts.get(current_zone, 0) + 1

                        if counts[current_zone] >= self.min_frames_in_zone:
                            # Both entry and exit detected → classify!
                            result = self._make_movement_result(
                                obj, entry_dir, current_zone, history
                            )
                            self._decisions[tid] = result
                            new_movements.append(result)
                            logger.info(
                                "TRACK %d | ZONE EXIT: %s (entry was %s)",
                                tid, current_zone, entry_dir,
                            )

                    elif current_zone == entry_dir and len(history) >= self._fallback_min_frames:
                        # Vehicle returned to same zone after traveling — U-Turn
                        start_x, start_y, _ = history[0]
                        mid_idx = len(history) // 2
                        mid_x, mid_y, _ = history[mid_idx]
                        mid_dist = ((mid_x - start_x)**2 + (mid_y - start_y)**2)**0.5
                        if mid_dist >= self._fallback_min_distance:
                            result = self._make_movement_result(
                                obj, entry_dir, current_zone, history
                            )
                            self._decisions[tid] = result
                            new_movements.append(result)

            else:
                # Not in any directional zone — check trajectory fallback
                if tid in self._entry_directions and len(history) >= self._fallback_min_frames:
                    entry_dir = self._entry_directions[tid]
                    start_x, start_y, _ = history[0]
                    end_x, end_y, _ = history[-1]
                    dist = ((end_x - start_x)**2 + (end_y - start_y)**2)**0.5

                    if dist >= self._fallback_min_distance:
                        # Infer exit direction from trajectory angle
                        exit_dir = self._infer_direction_from_angle(
                            end_x - start_x, end_y - start_y
                        )
                        if exit_dir and exit_dir != entry_dir:
                            result = self._make_movement_result(
                                obj, entry_dir, exit_dir, history
                            )
                            self._decisions[tid] = result
                            new_movements.append(result)
                            logger.info(
                                "TRACK %d | FALLBACK classification: %s -> %s",
                                tid, entry_dir, exit_dir,
                            )

                elif tid not in self._entry_directions and len(history) >= self._fallback_min_frames:
                    # Never entered a zone — infer both entry and exit from trajectory
                    start_x, start_y, _ = history[0]
                    end_x, end_y, _ = history[-1]
                    dist = ((end_x - start_x)**2 + (end_y - start_y)**2)**0.5

                    if dist >= self._fallback_min_distance:
                        entry_dir = self._infer_direction_from_angle(
                            start_x - self.frame_width / 2,
                            start_y - self.frame_height / 2,
                        )
                        exit_dir = self._infer_direction_from_angle(
                            end_x - start_x, end_y - start_y
                        )
                        if entry_dir and exit_dir and entry_dir != exit_dir:
                            self._entry_directions[tid] = entry_dir
                            result = self._make_movement_result(
                                obj, entry_dir, exit_dir, history
                            )
                            self._decisions[tid] = result
                            new_movements.append(result)
                            logger.info(
                                "TRACK %d | FULL FALLBACK: %s -> %s",
                                tid, entry_dir, exit_dir,
                            )

        # ---- FIX: Lost-track cleanup ----
        # Classify any tracks that disappeared since last frame.
        # This is critical because most tracks only survive 2-3 frames
        # and never get a chance to reach an exit zone while alive.
        lost_ids = self._previous_active_ids - current_active_ids
        for tid in lost_ids:
            if tid in self._decisions:
                continue  # Already classified

            history = self._centroids_history.get(tid)
            if not history:
                continue  # No data at all

            obj = self._last_seen_objects.get(tid)
            if obj is None:
                continue

            start_x, start_y, _ = history[0]
            end_x, end_y, _ = history[-1]

            entry_dir = self._entry_directions.get(tid)

            if entry_dir:
                # Have entry direction — determine exit direction
                exit_dir = None

                if len(history) >= 2:
                    dist = ((end_x - start_x)**2 + (end_y - start_y)**2)**0.5
                    if dist >= 10.0:
                        # Use trajectory angle for exit
                        exit_dir = self._infer_direction_from_angle(
                            end_x - start_x, end_y - start_y
                        )

                # If trajectory didn't work, use position-based inference:
                # Which edge of the frame is the last centroid closest to?
                if exit_dir is None or exit_dir == entry_dir:
                    exit_dir = self._infer_direction_from_position(end_x, end_y)

                if exit_dir and exit_dir != entry_dir:
                    result = self._make_movement_result(
                        obj, entry_dir, exit_dir, history
                    )
                    self._decisions[tid] = result
                    new_movements.append(result)
                    logger.info(
                        "TRACK %d | LOST-TRACK: %s -> %s (frames=%d)",
                        tid, entry_dir, exit_dir, len(history),
                    )
            else:
                # No entry direction — infer both from position
                # Entry = direction from frame center to FIRST centroid
                # Exit = direction from frame center to LAST centroid (or trajectory)
                inferred_entry = self._infer_direction_from_position(start_x, start_y)
                inferred_exit = None

                if len(history) >= 2:
                    dist = ((end_x - start_x)**2 + (end_y - start_y)**2)**0.5
                    if dist >= 15.0:
                        inferred_exit = self._infer_direction_from_angle(
                            end_x - start_x, end_y - start_y
                        )

                if inferred_exit is None:
                    inferred_exit = self._infer_direction_from_position(end_x, end_y)

                if inferred_entry and inferred_exit and inferred_entry != inferred_exit:
                    self._entry_directions[tid] = inferred_entry
                    result = self._make_movement_result(
                        obj, inferred_entry, inferred_exit, history
                    )
                    self._decisions[tid] = result
                    new_movements.append(result)
                    logger.info(
                        "TRACK %d | LOST-TRACK INFERRED: %s -> %s",
                        tid, inferred_entry, inferred_exit,
                    )

        # Update previous active IDs for next frame's lost-track detection
        self._previous_active_ids = current_active_ids

        # Clean up old data for classified or long-gone tracks to prevent memory leak
        self._cleanup_stale_tracks(current_active_ids)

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
        self._entry_directions.clear()
        self._entry_zone_counts.clear()
        self._exit_zone_counts.clear()
        self._centroids_history.clear()
        self._last_seen_objects.clear()
        self._previous_active_ids.clear()
        logger.info("DirectionClassifier state reset.")

    # ------------------------------------------------------------------ #
    # Private helpers                                                      #
    # ------------------------------------------------------------------ #

    def _cleanup_stale_tracks(self, current_active_ids: set[int]) -> None:
        """Remove history for tracks that are gone and already classified."""
        stale = set()
        for tid in self._centroids_history:
            if tid not in current_active_ids and tid in self._decisions:
                stale.add(tid)
        for tid in stale:
            self._centroids_history.pop(tid, None)
            self._entry_zone_counts.pop(tid, None)
            self._exit_zone_counts.pop(tid, None)
            self._last_seen_objects.pop(tid, None)

    def _make_movement_result(
        self,
        obj: TrackedObject,
        entry_dir: str,
        exit_dir: str,
        history: list[tuple[float, float, int]],
    ) -> MovementResult:
        """Create a MovementResult from entry/exit directions."""
        speed = self._estimate_speed(history)

        key = (entry_dir, exit_dir)
        if key in MOVEMENT_MAP:
            bound_direction, movement = MOVEMENT_MAP[key]
        elif entry_dir == exit_dir:
            # U-Turn
            bound_direction = _UTURN_BOUND_MAP.get(entry_dir, f"{entry_dir}bound")
            movement = "U-Turn"
        else:
            # Should not happen with valid directions
            bound_direction = f"{entry_dir}bound"
            movement = "Unknown"

        result = MovementResult(
            track_id=obj.track_id,
            class_id=obj.class_id,
            label=obj.label,
            movement=movement,
            entry_direction=entry_dir,
            exit_direction=exit_dir,
            bound_direction=bound_direction,
            speed=speed,
        )

        logger.info(
            "TRACK %d | ENTRY: %s | EXIT: %s | MOVEMENT: %s %s | SPEED: %s km/h",
            obj.track_id, entry_dir, exit_dir, bound_direction, movement, speed,
        )

        return result

    def _estimate_speed(self, history: list[tuple[float, float, int]]) -> float:
        """Estimate vehicle speed from centroid trajectory history.

        Bug #6 fix: PPM is scaled proportionally to frame resolution.
        The base PPM of 12.0 was calibrated for 640px width. At 1920px
        that becomes 12 * (1920/640) = 36.0 pixels per meter.

        Bug #4 fix: No minimum floor — stopped vehicles return 0.0.
        """
        if len(history) < 2:
            return 0.0

        start_x, start_y, start_f = history[0]
        end_x, end_y, end_f = history[-1]

        dx = end_x - start_x
        dy = end_y - start_y
        dist_pixels = (dx**2 + dy**2)**0.5

        # Scale PPM from reference resolution (640px) to actual frame width
        base_ppm = 12.0
        ppm = base_ppm * (self.frame_width / 640.0)
        dist_meters = dist_pixels / ppm

        # Assume 30 FPS
        frames_elapsed = end_f - start_f
        if frames_elapsed <= 0:
            return 0.0

        time_seconds = frames_elapsed / 30.0
        speed_ms = dist_meters / time_seconds
        speed_kmh = speed_ms * 3.6

        # No minimum floor (Bug #4); max clamp at 120 km/h
        speed_kmh = min(120.0, max(0.0, speed_kmh))

        return round(speed_kmh, 1)

    @staticmethod
    def _infer_direction_from_angle(dx: float, dy: float) -> str | None:
        """
        Infer a cardinal direction from a displacement vector.

        In image coordinates, y increases downward:
        - Moving up (negative dy) → came from South / heading to North
        - Moving down (positive dy) → came from North / heading to South
        - Moving right (positive dx) → heading East
        - Moving left (negative dx) → heading West
        """
        if abs(dx) < 1 and abs(dy) < 1:
            return None

        if abs(dy) > abs(dx):
            return "North" if dy < 0 else "South"
        else:
            return "East" if dx > 0 else "West"

    def _infer_direction_from_position(self, x: float, y: float) -> str | None:
        """
        Infer a cardinal direction based on which edge of the frame
        a point is closest to.

        This is used for single-frame tracks where trajectory-based
        inference is impossible. The direction returned is the approach
        road closest to the given position.

        Example: a point at (960, 900) in a 1920x1080 frame is closest
        to the bottom edge → returns "South".
        """
        # Distance to each edge
        dist_north = y
        dist_south = self.frame_height - y
        dist_west = x
        dist_east = self.frame_width - x

        min_dist = min(dist_north, dist_south, dist_west, dist_east)

        if min_dist == dist_north:
            return "North"
        elif min_dist == dist_south:
            return "South"
        elif min_dist == dist_east:
            return "East"
        else:
            return "West"

    # ------------------------------------------------------------------ #
    # Visualisation                                                        #
    # ------------------------------------------------------------------ #

    def _annotate(
        self,
        frame: np.ndarray,
        active_objects: list[TrackedObject],
    ) -> np.ndarray:
        """Draw directional zones and highlight classified vehicles."""
        annotated = frame.copy()

        try:
            cfg = self._intersection_manager.get(self.intersection_id)
        except KeyError:
            return annotated

        # ---- Draw directional zones ---------------------------------- #
        overlay = annotated.copy()
        zone_mapping = {
            "north_zone": "North",
            "south_zone": "South",
            "east_zone": "East",
            "west_zone": "West",
        }

        for zone_key, dir_name in zone_mapping.items():
            poly = cfg.get_zone(zone_key)
            if poly is not None:
                color = _ZONE_COLORS[dir_name]
                pts = poly.points.astype(np.int32)

                # Fill & border
                cv2.fillPoly(overlay, [pts], color)
                cv2.polylines(annotated, [pts], isClosed=True, color=color, thickness=2)

                # Label
                cx, cy = int(pts[:, 0].mean()), int(pts[:, 1].mean())
                cv2.putText(
                    annotated, f"{dir_name.upper()} ZONE",
                    (cx - 50, cy),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2, cv2.LINE_AA
                )

        cv2.addWeighted(overlay, _ZONE_ALPHA, annotated, 1 - _ZONE_ALPHA, 0, annotated)

        # ---- Highlight classified vehicles --------------------------- #
        for obj in active_objects:
            decision = self._decisions.get(obj.track_id)
            if decision:
                color = _MOVEMENT_COLORS.get(decision.movement, (255, 255, 255))
                bbox = obj.bbox

                # Thicker bounding box
                cv2.rectangle(
                    annotated,
                    (bbox.x1, bbox.y1),
                    (bbox.x2, bbox.y2),
                    color,
                    3
                )

                # Label with bound direction + movement
                label = f"#{obj.track_id} [{decision.bound_direction} {decision.movement}]"
                (tw, th), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 2)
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
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 2, cv2.LINE_AA
                )
            else:
                # Show entry direction if known but not yet classified
                entry = self._entry_directions.get(obj.track_id)
                if entry:
                    bbox = obj.bbox
                    label = f"#{obj.track_id} [Entry: {entry}]"
                    cv2.putText(
                        annotated, label,
                        (bbox.x1, bbox.y1 - 5),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1, cv2.LINE_AA
                    )

        return annotated
