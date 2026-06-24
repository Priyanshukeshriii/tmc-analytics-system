"""
bytetrack_manager.py — ByteTrack tracker lifecycle and configuration.

Wraps ``supervision.ByteTrack`` with TMC-specific configuration and
provides a clean interface for the Tracker class to consume.

Design notes
------------
* ByteTrack uses a two-stage association strategy:
    1. **High-confidence matching** — associates high-confidence detections
       with existing tracks using IoU.
    2. **Low-confidence recovery** — attempts to match remaining tracks
       with lower-confidence detections, which handles partial occlusions.
* ``track_activation_threshold`` controls which detections enter stage 1
  vs stage 2.  Setting it *below* the Detector's confidence threshold
  means every detection that reaches the tracker is treated as "high
  confidence" — stage 2 still helps re-acquire tracks after occlusions.
* ``lost_track_buffer`` is the number of frames a track survives without
  a matching detection.  Higher values = more tolerant of occlusions
  but risks ghost tracks lingering.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import numpy as np
from pydantic import Field
from pydantic_settings import BaseSettings
from supervision import ByteTrack, Detections

logger = logging.getLogger(__name__)


# =========================================================================== #
# Configuration                                                                #
# =========================================================================== #

class TrackerConfig(BaseSettings):
    """
    ByteTrack tracker configuration.

    All fields can be overridden via ``TMC_TRACKER_*`` environment variables.
    """

    # ------------------------------------------------------------------ #
    # ByteTrack core parameters                                            #
    # ------------------------------------------------------------------ #
    track_activation_threshold: float = Field(
        default=0.1,
        ge=0.0,
        le=1.0,
        description=(
            "Minimum confidence to be matched in the *first* (high-conf) "
            "association stage.  Detections below this are only used in "
            "the second recovery stage."
        ),
    )
    lost_track_buffer: int = Field(
        default=60,
        gt=0,
        description=(
            "Number of frames a track is kept alive without a matching "
            "detection.  Acts as the occlusion tolerance window."
        ),
    )
    minimum_matching_threshold: float = Field(
        default=0.35,
        ge=0.0,
        le=1.0,
        description="Minimum IoU required to match a detection to an existing track.",
    )
    frame_rate: int = Field(
        default=30,
        gt=0,
        description=(
            "Expected video frame rate.  ByteTrack uses this to scale "
            "internal Kalman filter noise parameters."
        ),
    )

    # ------------------------------------------------------------------ #
    # Minimum consecutive frames before a track is confirmed                #
    # ------------------------------------------------------------------ #
    minimum_consecutive_frames: int = Field(
        default=1,
        ge=1,
        description=(
            "Number of consecutive frames a detection must be seen in "
            "before the track is emitted.  Setting to 1 means tracks "
            "are emitted immediately (useful for real-time dashboards)."
        ),
    )

    class Config:
        env_prefix = "TMC_TRACKER_"
        env_file = ".env"
        case_sensitive = False


# =========================================================================== #
# ByteTrackManager                                                             #
# =========================================================================== #

class ByteTrackManager:
    """
    Manages the ``supervision.ByteTrack`` instance and converts between
    TMC data classes and the ``supervision.Detections`` format expected
    by ByteTrack.

    Typical usage
    -------------
    >>> mgr = ByteTrackManager()
    >>> sv_dets = mgr.to_sv_detections(frame_detections)
    >>> tracked = mgr.update(sv_dets)
    >>> # tracked.tracker_id now contains persistent integer IDs
    """

    def __init__(self, config: Optional[TrackerConfig] = None) -> None:
        self._config = config or TrackerConfig()
        
        # supervision v0.29 changed ByteTrack constructor argument names.
        # Try new-style args first, fall back to no-arg init if that also fails.
        try:
            self._tracker = ByteTrack(
                track_activation_threshold=self._config.track_activation_threshold,
                lost_track_buffer=self._config.lost_track_buffer,
                minimum_matching_threshold=self._config.minimum_matching_threshold,
                frame_rate=self._config.frame_rate,
            )
        except TypeError:
            try:
                self._tracker = ByteTrack(
                    track_thresh=self._config.track_activation_threshold,
                    track_buffer=self._config.lost_track_buffer,
                    match_thresh=self._config.minimum_matching_threshold,
                    frame_rate=self._config.frame_rate,
                )
            except TypeError:
                # Last resort: default init
                self._tracker = ByteTrack()
        logger.info(
            "ByteTrackManager initialised | activation_thresh=%.2f | "
            "lost_buffer=%d | min_match=%.2f | fps=%d",
            self._config.track_activation_threshold,
            self._config.lost_track_buffer,
            self._config.minimum_matching_threshold,
            self._config.frame_rate,
        )

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    def update(self, sv_detections: Detections) -> Detections:
        """
        Feed a frame's ``supervision.Detections`` into ByteTrack.

        Parameters
        ----------
        sv_detections:
            ``supervision.Detections`` with ``xyxy``, ``confidence``,
            and ``class_id`` populated.

        Returns
        -------
        supervision.Detections
            The *same* detections, but filtered to only those that were
            matched or newly created, with ``tracker_id`` populated.
        """
        tracked = self._tracker.update_with_detections(sv_detections)
        return tracked

    def reset(self) -> None:
        """Reset the tracker state (e.g. between video files)."""
        self._tracker.reset()
        logger.info("ByteTrack state reset.")

    @staticmethod
    def to_sv_detections(
        xyxy: np.ndarray,
        confidence: np.ndarray,
        class_ids: np.ndarray,
    ) -> Detections:
        """
        Build a ``supervision.Detections`` object from raw numpy arrays.

        Parameters
        ----------
        xyxy:
            ``(N, 4)`` float array of ``[x1, y1, x2, y2]`` boxes.
        confidence:
            ``(N,)`` float array of confidence scores.
        class_ids:
            ``(N,)`` int array of COCO class IDs.

        Returns
        -------
        supervision.Detections
        """
        return Detections(
            xyxy=xyxy,
            confidence=confidence,
            class_id=class_ids,
        )

    # ------------------------------------------------------------------ #
    # Properties                                                           #
    # ------------------------------------------------------------------ #

    @property
    def config(self) -> TrackerConfig:
        return self._config
