"""
api/endpoints/detection_run.py — FastAPI endpoint for running frame-level detection.

This endpoint accepts a JPEG/PNG image uploaded as multipart form data and
returns the structured detection results as JSON.  An optional ?annotate=true
query parameter returns the annotated frame as a base-64 encoded PNG string.

The Detector instance is constructed once per application startup and injected
via FastAPI's dependency injection system to avoid reloading the model on
every request.
"""
from __future__ import annotations

import base64
import logging
from functools import lru_cache
from typing import Optional, Annotated

import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel

from detector.config import DetectorConfig
from detector.detector import Detector, FrameDetections

logger = logging.getLogger(__name__)
router = APIRouter()


# --------------------------------------------------------------------------- #
# Dependency: singleton Detector                                               #
# --------------------------------------------------------------------------- #

@lru_cache(maxsize=1)
def _get_detector() -> Detector:
    """Cached singleton — model loads once at first request."""
    config = DetectorConfig()
    logger.info("Initialising Detector (model=%s)…", config.model_path)
    return Detector(config)


def get_detector() -> Detector:
    return _get_detector()


# --------------------------------------------------------------------------- #
# Response schema                                                              #
# --------------------------------------------------------------------------- #

class BBoxOut(BaseModel):
    x1: int
    y1: int
    x2: int
    y2: int
    width: int
    height: int
    center_x: int
    center_y: int


class DetectionOut(BaseModel):
    label: str
    class_id: int
    confidence: float
    bbox: BBoxOut


class DetectionResponse(BaseModel):
    frame_id: int
    inference_time_ms: float
    total_detections: int
    detections: list[DetectionOut]
    annotated_frame_b64: Optional[str] = None


# --------------------------------------------------------------------------- #
# Endpoint                                                                     #
# --------------------------------------------------------------------------- #

@router.post(
    "/detect",
    response_model=DetectionResponse,
    summary="Run vehicle detection on an uploaded image frame",
    description=(
        "Upload a single video frame (JPEG or PNG) and receive structured "
        "bounding-box detections for cars, trucks, buses, and motorcycles. "
        "Pass `annotate=true` to receive a base-64 encoded annotated PNG."
    ),
    status_code=status.HTTP_200_OK,
)
async def detect_frame(
    file: Annotated[UploadFile, File(description="JPEG or PNG image frame")],
    annotate: bool = Query(False, description="Return annotated frame as base-64 PNG"),
    detector: Detector = Depends(get_detector),
) -> DetectionResponse:
    # ---- Decode uploaded image -------------------------------------------- #
    contents = await file.read()
    np_arr = np.frombuffer(contents, dtype=np.uint8)
    frame = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)

    if frame is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Could not decode the uploaded file as a valid image.",
        )

    # ---- Run detection ----------------------------------------------------- #
    try:
        result: FrameDetections = detector.detect(frame, annotate=annotate)
    except Exception as exc:
        logger.exception("Detection failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Detection error: {exc}",
        )

    # ---- Build response ---------------------------------------------------- #
    dets_out = [
        DetectionOut(
            label=d.label,
            class_id=d.class_id,
            confidence=d.confidence,
            bbox=BBoxOut(
                x1=d.bbox.x1, y1=d.bbox.y1,
                x2=d.bbox.x2, y2=d.bbox.y2,
                width=d.bbox.width, height=d.bbox.height,
                center_x=d.bbox.center[0], center_y=d.bbox.center[1],
            ),
        )
        for d in result.detections
    ]

    annotated_b64: Optional[str] = None
    if annotate and result.annotated_frame is not None:
        _, enc = cv2.imencode(".png", result.annotated_frame)
        annotated_b64 = base64.b64encode(enc.tobytes()).decode("utf-8")

    return DetectionResponse(
        frame_id=result.frame_id,
        inference_time_ms=result.inference_time_ms,
        total_detections=len(dets_out),
        detections=dets_out,
        annotated_frame_b64=annotated_b64,
    )
