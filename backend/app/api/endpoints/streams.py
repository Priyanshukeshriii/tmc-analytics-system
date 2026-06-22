"""
streams.py — FastAPI endpoints for controlling video pipelines.
"""

from typing import Any
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pathlib import Path

from processing.stream_manager import stream_manager

router = APIRouter()


class StreamStartRequest(BaseModel):
    source_type: str  # "video", "rtsp", "usb"
    source: str       # e.g., "data/videos/intersection1.mp4"
    intersection_id: str


@router.post("/start")
def start_stream(req: StreamStartRequest) -> dict[str, Any]:
    """Starts a new video processing pipeline."""
    # Create a unique ID for the stream, simple approach for MVP
    import uuid
    stream_id = f"stream_{uuid.uuid4().hex[:8]}"
    
    success, error_msg = stream_manager.start_stream(stream_id, req.source, req.intersection_id)
    if not success:
        raise HTTPException(status_code=400, detail={"message": "Failed to start stream", "error": error_msg})
        
    return {"message": "Stream started successfully", "stream_id": stream_id}


@router.post("/stop")
def stop_stream(stream_id: str) -> dict[str, str]:
    """Stops an active video processing pipeline."""
    success = stream_manager.stop_stream(stream_id)
    if not success:
        raise HTTPException(status_code=404, detail=f"Stream {stream_id} not found or already stopped")
        
    return {"message": f"Stream {stream_id} stopped"}


@router.get("/status")
def get_stream_status() -> dict[str, Any]:
    """Returns the status of all active video pipelines."""
    return stream_manager.get_status()


@router.get("/{video_id}/video")
def get_processed_video(video_id: str) -> FileResponse:
    """Returns the processed video file for streaming/seeking."""
    video_path = Path("data/outputs") / f"{video_id}.mp4"
    if not video_path.exists():
        raise HTTPException(status_code=404, detail="Processed video file not found or still generating.")
    return FileResponse(str(video_path), media_type="video/mp4")


@router.get("/{video_id}/original")
def get_original_video(video_id: str) -> FileResponse:
    """Returns the original uploaded video file for streaming/seeking."""
    upload_dir = Path("data/uploads")
    found_files = list(upload_dir.glob(f"{video_id}.*"))
    if not found_files:
        raise HTTPException(status_code=404, detail="Original video file not found.")
    return FileResponse(str(found_files[0]), media_type="video/mp4")
