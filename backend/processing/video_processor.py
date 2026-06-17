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
            return

        # Get video properties for writer
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        out = cv2.VideoWriter(str(self.output_path), fourcc, fps, (width, height))
        
        pipeline = TMCPipeline(self.intersection_id)
        db = SessionLocal()
        repo = EventRepository(db)
        
        frame_delay = 1.0 / fps
        
        try:
            while self.running:
                loop_start = time.perf_counter()
                
                ret, frame = cap.read()
                if not ret:
                    # If RTSP, we might want to reconnect. If MP4, it's EOF.
                    # We'll assume EOF for simplicity in this MVP unless it's RTSP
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
                    # 1. DB Persistence (batch insert ignores duplicates safely)
                    repo.batch_insert_events(events)
                    
                    # 2. WebSocket Broadcast via async bridge
                    for event in events:
                        payload = {
                            "type": "NEW_EVENT",
                            "data": event
                        }
                        # Safely inject coroutine into the main thread's asyncio loop
                        asyncio.run_coroutine_threadsafe(
                            manager.broadcast(payload),
                            self.event_loop
                        )
                
                # Maintain target FPS
                elapsed = time.perf_counter() - loop_start
                if elapsed < frame_delay:
                    time.sleep(frame_delay - elapsed)

        except Exception as e:
            logger.exception(f"Error in VideoProcessor {self.stream_id}: {e}")
        finally:
            self.running = False
            cap.release()
            out.release()
            db.close()
            logger.info(f"VideoProcessor {self.stream_id} cleanly shut down.")

    def stop(self) -> None:
        """Signals the processing loop to terminate."""
        self.running = False
