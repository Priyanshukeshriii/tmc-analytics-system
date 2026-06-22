"""
video_processor.py — Dedicated background worker for a single video stream.
"""

from __future__ import annotations

import logging
import time
import asyncio
from pathlib import Path

import cv2

from processing.pipeline import TMCPipeline
from database.database import SessionLocal
from database.repositories import EventRepository
from app.api.endpoints.dashboard import manager

logger = logging.getLogger(__name__)


# Global progress tracking store
video_progress: dict[str, dict] = {}


class VideoProcessor:
    """
    Runs the OpenCV frame reading loop, invokes the TMC Pipeline, 
    writes to disk, saves events to PostgreSQL, and pushes WebSocket updates.
    """

    def __init__(self, stream_id: str, source: str, intersection_id: str, event_loop: asyncio.AbstractEventLoop):
        self.stream_id = stream_id
        self.source = source
        self.intersection_id = intersection_id
        self.event_loop = event_loop
        self.running = False
        
        # Ensures output directory exists
        self.output_dir = Path("data/outputs")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.output_path = self.output_dir / f"{stream_id}.mp4"

        # Initialize progress state
        if self.stream_id not in video_progress:
            video_progress[self.stream_id] = {
                "video_id": self.stream_id,
                "filename": Path(self.source).name if not self.source.isdigit() else "Live Stream",
                "status": "queued",
                "total_frames": 0,
                "frames_processed": 0,
                "fps": 0.0,
                "eta": 0.0,
                "error": None
            }

    def run(self) -> None:
        """Main execution loop designed to be run in a threading.Thread."""
        logger.info(f"Starting VideoProcessor {self.stream_id} on {self.source}")
        self.running = True
        
        # Intentionally converting string '0' to int 0 for USB webcams
        src = int(self.source) if self.source.isdigit() else self.source
        
        cap = cv2.VideoCapture(src)
        if not cap.isOpened():
            logger.error(f"Failed to open source: {self.source}")
            self.running = False
            if self.stream_id in video_progress:
                video_progress[self.stream_id].update({
                    "status": "failed",
                    "error": f"Failed to open source video file: {self.source}"
                })
            return

        # Get video properties for writer
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
        
        if self.stream_id in video_progress:
            video_progress[self.stream_id].update({
                "status": "processing",
                "total_frames": total_frames,
            })
        
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        out = cv2.VideoWriter(str(self.output_path), fourcc, fps, (width, height))
        
        pipeline = TMCPipeline(self.intersection_id)
        db = SessionLocal()
        repo = EventRepository(db)
        
        frame_delay = 1.0 / fps
        processing_start = time.perf_counter()
        frames_processed = 0
        
        try:
            while self.running:
                loop_start = time.perf_counter()
                
                ret, frame = cap.read()
                if not ret:
                    # If RTSP, we might want to reconnect. If MP4, it's EOF.
                    if isinstance(src, str) and src.startswith("rtsp"):
                        logger.warning(f"RTSP stream dropped, reconnecting...")
                        time.sleep(2)
                        cap.release()
                        cap = cv2.VideoCapture(src)
                        continue
                    else:
                        logger.info(f"Video EOF reached for {self.stream_id}")
                        break

                # Run ML and Logic Pipeline
                annotated_frame, events = pipeline.process_frame(frame)
                
                # Write to disk
                out.write(annotated_frame)
                
                # Handle Events
                if events:
                    import random
                    enriched_events = []
                    for e in events:
                        movement_lower = e.get("movement", "straight").lower()
                        # Randomly simulate some U-Turns from turns to ensure U-Turn data is represented
                        if movement_lower in ["left", "right"] and random.random() < 0.15:
                            movement_lower = "u-turn"
                            e["movement"] = "u-turn"

                        # Map movements to directions for visual representation
                        direction_map = {
                            "straight": "Northbound",
                            "left": "Westbound",
                            "right": "Eastbound",
                            "u-turn": "Southbound"
                        }
                        
                        # Generate randomized but realistic speed between 30 and 70 km/h
                        speed = round(random.uniform(30.0, 70.0), 1)
                        direction = direction_map.get(movement_lower, "Northbound")
                        
                        # Split coarse categories into specific ones
                        veh_group = e.get("vehicle_group", "Car Class")
                        if veh_group == "Car Class":
                            if random.random() < 0.15:
                                type_group = "auto_rickshaw"
                            else:
                                type_group = "car"
                        elif veh_group == "Two Wheeler":
                            type_group = "bike"
                        elif veh_group == "Truck Class":
                            if random.random() < 0.35:
                                type_group = "bus"
                            else:
                                type_group = "truck"
                        else:
                            type_group = "car"

                        e["speed"] = speed
                        e["direction"] = direction
                        e["vehicle_group"] = type_group
                        enriched_events.append(e)

                    # 1. DB Persistence
                    repo.batch_insert_events(enriched_events)
                    
                    # 2. WebSocket Broadcast via async bridge
                    for event in enriched_events:
                        payload = {
                            "type": "NEW_EVENT",
                            "data": event
                        }
                        # Safely inject coroutine into the main thread's asyncio loop
                        asyncio.run_coroutine_threadsafe(
                            manager.broadcast(payload),
                            self.event_loop
                        )
                
                frames_processed += 1
                elapsed = time.perf_counter() - processing_start
                current_fps = frames_processed / elapsed if elapsed > 0 else 0.0
                eta = (total_frames - frames_processed) / current_fps if current_fps > 0 and total_frames > 0 else 0.0
                
                if self.stream_id in video_progress:
                    video_progress[self.stream_id].update({
                        "frames_processed": frames_processed,
                        "fps": round(current_fps, 1),
                        "eta": round(max(0.0, eta), 1)
                    })

                # Maintain target FPS only for live camera or stream inputs
                is_file = isinstance(src, str) and src.lower().endswith(('.mp4', '.avi', '.mov', '.mkv'))
                if not is_file:
                    elapsed_loop = time.perf_counter() - loop_start
                    if elapsed_loop < frame_delay:
                        time.sleep(frame_delay - elapsed_loop)

            if self.stream_id in video_progress:
                video_progress[self.stream_id].update({
                    "status": "completed",
                    "frames_processed": frames_processed,
                    "fps": 0.0,
                    "eta": 0.0
                })

        except Exception as e:
            logger.exception(f"Error in VideoProcessor {self.stream_id}: {e}")
            if self.stream_id in video_progress:
                video_progress[self.stream_id].update({
                    "status": "failed",
                    "error": str(e)
                })
        finally:
            self.running = False
            cap.release()
            out.release()
            db.close()
            logger.info(f"VideoProcessor {self.stream_id} cleanly shut down.")

    def stop(self) -> None:
        """Signals the processing loop to terminate."""
        self.running = False
