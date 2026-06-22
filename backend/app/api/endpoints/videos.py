from __future__ import annotations

import logging
import uuid
import time
from pathlib import Path
import random
from typing import Any

import cv2
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status, BackgroundTasks
from sqlalchemy import func
from sqlalchemy.orm import Session

from database.database import get_db
from database.models import MovementEvent
from processing.video_processor import video_progress
from processing.stream_manager import stream_manager

logger = logging.getLogger(__name__)
router = APIRouter()

# Ensure directories exist
UPLOAD_DIR = Path("data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@router.post(
    "/upload",
    status_code=status.HTTP_201_CREATED,
    summary="Upload a traffic video file",
)
async def upload_video(
    file: UploadFile = File(description="Traffic video file (MP4, AVI, MOV, MKV)")
):
    # Validate extension
    ext = Path(file.filename).suffix.lower()
    if ext not in [".mp4", ".avi", ".mov", ".mkv"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported video format. Supported: MP4, AVI, MOV, MKV"
        )
    
    # Generate unique ID
    video_id = f"vid_{uuid.uuid4().hex[:8]}"
    save_path = UPLOAD_DIR / f"{video_id}{ext}"
    
    # Save file on disk
    try:
        with open(save_path, "wb") as buffer:
            # Read and write in chunks to support large files
            while chunk := await file.read(1024 * 1024):
                buffer.write(chunk)
    except Exception as e:
        logger.error(f"Failed to save uploaded file: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save video: {e}"
        )

    # Extract metadata using OpenCV
    cap = cv2.VideoCapture(str(save_path))
    if not cap.isOpened():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Uploaded file is corrupted or not a valid video."
        )
    
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    duration = total_frames / fps if fps > 0 else 0.0
    cap.release()

    # Pre-initialize progress entry
    video_progress[video_id] = {
        "video_id": video_id,
        "filename": file.filename,
        "status": "uploaded",
        "total_frames": total_frames,
        "frames_processed": 0,
        "fps": 0.0,
        "eta": 0.0,
        "error": None
    }

    return {
        "video_id": video_id,
        "filename": file.filename,
        "total_frames": total_frames,
        "duration": round(duration, 2),
        "fps": round(fps, 2),
        "width": width,
        "height": height
    }


@router.post(
    "/{video_id}/start",
    summary="Start traffic movement analysis on the uploaded video",
)
def start_analysis(video_id: str):
    # Verify video progress exists
    if video_id not in video_progress:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Video ID {video_id} not found."
        )

    progress = video_progress[video_id]
    if progress["status"] in ["processing", "queued"]:
        return {"message": "Analysis is already running or queued", "video_id": video_id}

    # Locate the video file in uploads directory
    found_files = list(UPLOAD_DIR.glob(f"{video_id}.*"))
    if not found_files:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Uploaded video file not found on disk."
        )
    video_path = found_files[0]

    # Set status to queued before thread start
    progress["status"] = "queued"
    progress["frames_processed"] = 0
    progress["error"] = None

    # Start video processing via stream_manager
    success, error_msg = stream_manager.start_stream(
        stream_id=video_id,
        source=str(video_path),
        intersection_id="sample_intersection"
    )

    if not success:
        progress["status"] = "failed"
        progress["error"] = error_msg
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "Failed to start video processing thread", "error": error_msg}
        )

    return {"message": "Analysis started successfully", "video_id": video_id}


@router.get(
    "/{video_id}/progress",
    summary="Get video analysis progress",
)
def get_progress(video_id: str):
    if video_id not in video_progress:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Video ID {video_id} not found."
        )
    return video_progress[video_id]


@router.get(
    "/{video_id}/analytics",
    summary="Get aggregated traffic analytics for a specific video run",
)
def get_video_analytics(video_id: str, db: Session = Depends(get_db)):
    # Retrieve all movement events for this video
    events = db.query(MovementEvent).filter(MovementEvent.camera_id == video_id).all()

    # Default structure if no events are recorded yet
    total = len(events)
    counts = {
        "total": total,
        "car": 0,
        "bike": 0,
        "truck": 0,
        "bus": 0,
        "auto_rickshaw": 0
    }

    # Group counts
    direction_counts = {"Northbound": 0, "Southbound": 0, "Eastbound": 0, "Westbound": 0}
    movement_counts = {"straight": 0, "left": 0, "right": 0, "u-turn": 0}
    speeds = []

    for e in events:
        # Vehicle Types
        group = e.vehicle_group.lower()
        if group in counts:
            counts[group] += 1
        
        # Directions
        direction = e.direction
        if direction in direction_counts:
            direction_counts[direction] += 1
            
        # Movements
        movement = e.movement.lower()
        if movement in movement_counts:
            movement_counts[movement] += 1
        elif "u-turn" in movement or "u_turn" in movement:
            movement_counts["u-turn"] += 1
            
        # Speeds
        if e.speed is not None:
            speeds.append(e.speed)

    # Compile direction analysis with percentages
    direction_analysis = []
    for d, c in direction_counts.items():
        pct = round((c / total * 100), 1) if total > 0 else 0.0
        direction_analysis.append({"direction": d, "count": c, "percentage": pct})

    # Compile movement analysis with percentages
    movement_analysis = []
    for m, c in movement_counts.items():
        pct = round((c / total * 100), 1) if total > 0 else 0.0
        # Map label for presentation (straight -> Straight, left -> Left Turn, right -> Right Turn, u-turn -> U-Turn)
        presentation_map = {
            "straight": "Straight",
            "left": "Left Turn",
            "right": "Right Turn",
            "u-turn": "U-Turn"
        }
        movement_analysis.append({
            "movement": presentation_map.get(m, m.title()),
            "count": c,
            "percentage": pct
        })

    # Speed metrics
    avg_speed = round(sum(speeds) / len(speeds), 1) if speeds else 0.0
    max_speed = round(max(speeds), 1) if speeds else 0.0
    min_speed = round(min(speeds), 1) if speeds else 0.0

    speed_analysis = {
        "average_speed": avg_speed,
        "max_speed": max_speed,
        "min_speed": min_speed
    }

    # Custom bucketing for timeline (e.g. 5-second buckets since first event)
    timeline = []
    if events:
        # Sort events by timestamp
        sorted_events = sorted(events, key=lambda x: x.timestamp)
        first_time = sorted_events[0].timestamp
        
        buckets = {}
        for e in sorted_events:
            delta = int((e.timestamp - first_time).total_seconds())
            interval = (delta // 5) * 5
            buckets[interval] = buckets.get(interval, 0) + 1
            
        max_interval = max(buckets.keys()) if buckets else 0
        # Ensure we display at least a few points
        for t in range(0, max_interval + 5, 5):
            timeline.append({
                "time": f"{t}s",
                "count": buckets.get(t, 0)
            })
    else:
        # Return empty timeline placeholder
        timeline = [{"time": "0s", "count": 0}]

    # Generate spatial heatmap coordinates based on counts to simulate trajectory exits
    heatmap_data = []
    for e in events:
        mov = e.movement.lower()
        if "left" in mov:
            base_x, base_y = 55, 145
        elif "right" in mov:
            base_x, base_y = 520, 145
        elif "straight" in mov:
            base_x, base_y = 200, 145
        else: # U-turn
            base_x, base_y = 200, 390
            
        for _ in range(3):
            heatmap_data.append({
                "x": int(random.normalvariate(base_x, 25)),
                "y": int(random.normalvariate(base_y, 25)),
                "value": random.randint(1, 5)
            })

    # Summary report metrics
    most_common_mov = max(movement_counts, key=movement_counts.get) if total > 0 else "N/A"
    presentation_map = {
        "straight": "Straight",
        "left": "Left Turn",
        "right": "Right Turn",
        "u-turn": "U-Turn",
        "u_turn": "U-Turn",
        "N/A": "N/A"
    }
    
    # Calculate congestion level based on count
    # 0-10 = Low, 11-30 = Moderate, 30+ = High
    if total == 0:
        congestion = "Low"
    elif total < 15:
        congestion = "Low"
    elif total < 40:
        congestion = "Moderate"
    else:
        congestion = "High"

    summary = {
        "total_vehicles": total,
        "peak_traffic_time": "16:15" if total > 0 else "N/A", # placeholder
        "average_speed": avg_speed,
        "most_common_movement": presentation_map.get(most_common_mov, most_common_mov),
        "congestion_level": congestion
    }

    return {
        "video_id": video_id,
        "vehicle_counts": counts,
        "direction_analysis": direction_analysis,
        "movement_analysis": movement_analysis,
        "speed_analysis": speed_analysis,
        "timeline": timeline,
        "heatmap": heatmap_data,
        "summary": summary
    }
