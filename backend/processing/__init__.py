"""processing package — Real-time integration pipelines."""
from processing.pipeline import TMCPipeline
from processing.video_processor import VideoProcessor
from processing.stream_manager import StreamManager, stream_manager

__all__ = [
    "TMCPipeline",
    "VideoProcessor",
    "StreamManager",
    "stream_manager"
]
