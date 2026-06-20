"""
stream_manager.py — Thread manager for active video processing pipelines.
"""

from __future__ import annotations

import logging
import asyncio
import threading
from typing import Any, Tuple

from processing.video_processor import VideoProcessor
from app.core.event_loop_manager import event_loop_manager

logger = logging.getLogger(__name__)


class StreamManager:
    """Manages the lifecycle of multiple VideoProcessor background threads."""

    def __init__(self):
        self.active_streams: dict[str, dict[str, Any]] = {}

    def start_stream(self, stream_id: str, source: str, intersection_id: str) -> Tuple[bool, str]:
        """Starts a new video processing thread if one is not already running."""
        if stream_id in self.active_streams:
            msg = f"Stream {stream_id} is already running."
            logger.warning(msg)
            return False, msg

        # Retrieve the FastAPI event loop captured during application startup
        main_loop = event_loop_manager.get_loop()
        if main_loop is None:
            msg = "No running asyncio event loop found. FastAPI startup failed to capture the event loop."
            logger.error(msg)
            return False, msg

        processor = VideoProcessor(stream_id, source, intersection_id, main_loop)
        thread = threading.Thread(target=processor.run, name=f"VideoThread-{stream_id}", daemon=True)
        
        self.active_streams[stream_id] = {
            "processor": processor,
            "thread": thread,
            "source": source,
            "intersection_id": intersection_id
        }
        
        thread.start()
        logger.info(f"Started thread for stream {stream_id}")
        return True, ""

    def stop_stream(self, stream_id: str) -> bool:
        """Signals a stream to stop and cleans up tracking."""
        stream_data = self.active_streams.get(stream_id)
        if not stream_data:
            return False

        logger.info(f"Stopping stream {stream_id}...")
        processor: VideoProcessor = stream_data["processor"]
        processor.stop()
        
        # We don't join() because we might be calling this from a web request,
        # and we don't want to block the HTTP response while OpenCV winds down.
        # The thread is daemonized and handles its own cv2.release().
        del self.active_streams[stream_id]
        return True

    def get_status(self) -> dict[str, Any]:
        """Returns the status of all active streams."""
        return {
            stream_id: {
                "source": data["source"],
                "intersection_id": data["intersection_id"],
                "running": data["processor"].running
            }
            for stream_id, data in self.active_streams.items()
        }


# Global singleton manager
stream_manager = StreamManager()
