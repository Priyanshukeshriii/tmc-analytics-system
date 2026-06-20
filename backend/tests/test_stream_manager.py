"""
test_stream_manager.py — Integration tests for stream lifecycle and event loop capturing.
"""

import asyncio
import threading
import time
from unittest.mock import patch, MagicMock

from fastapi.testclient import TestClient

from app.main import app
from processing.stream_manager import stream_manager
from processing.video_processor import VideoProcessor
from app.core.event_loop_manager import event_loop_manager
from app.api.endpoints.dashboard import manager as ws_manager


def test_stream_lifecycle_and_broadcast():
    # We must use the TestClient as a context manager to trigger FastAPI's lifespan (startup/shutdown)
    with TestClient(app) as client:
        # 1. Verify event loop was captured during startup
        main_loop = event_loop_manager.get_loop()
        assert main_loop is not None
        assert isinstance(main_loop, asyncio.AbstractEventLoop)
        assert main_loop.is_running()

        # Create a mocked run method for VideoProcessor so we don't actually need OpenCV/files
        original_run = VideoProcessor.run
        
        def mock_run(self):
            self.running = True
            
            # Simulate a WebSocket broadcast being scheduled from the background thread
            payload = {"type": "NEW_EVENT", "data": "test"}
            
            # Schedule broadcast using the captured event loop
            future = asyncio.run_coroutine_threadsafe(
                ws_manager.broadcast(payload),
                self.event_loop
            )
            
            # Wait for future to complete just to be sure it executes
            future.result(timeout=2.0)
            
            # Stay running briefly so the status endpoint can catch it
            time.sleep(0.5)
            self.running = False
            
        with patch.object(VideoProcessor, 'run', autospec=True, side_effect=mock_run):
            
            # 2. Start a stream successfully
            req_data = {
                "source_type": "video",
                "source": "dummy.mp4",
                "intersection_id": "test_intersection"
            }
            response = client.post("/api/v1/streams/start", json=req_data)
            assert response.status_code == 200
            
            resp_json = response.json()
            assert resp_json["message"] == "Stream started successfully"
            stream_id = resp_json["stream_id"]
            
            # 3. Check stream status endpoint reports it running
            # Allow thread time to start
            time.sleep(0.1)
            
            status_response = client.get("/api/v1/streams/status")
            assert status_response.status_code == 200
            
            status_data = status_response.json()
            assert stream_id in status_data
            assert status_data[stream_id]["running"] is True
            assert status_data[stream_id]["source"] == "dummy.mp4"
            assert status_data[stream_id]["intersection_id"] == "test_intersection"

            # 4. Prove background thread launched (tracked by manager)
            assert stream_id in stream_manager.active_streams
            stream_info = stream_manager.active_streams[stream_id]
            thread = stream_info["thread"]
            assert isinstance(thread, threading.Thread)
            assert thread.is_alive()
            
            # Cleanup
            client.post(f"/api/v1/streams/stop?stream_id={stream_id}")
            thread.join(timeout=1.0)


def test_start_stream_no_loop():
    # If the app isn't started properly (no context manager), there is no loop.
    # EventLoopManager shouldn't have a loop unless it was set by something else,
    # but we can force it to None for this test just in case.
    event_loop_manager.set_loop(None)
    
    # Do not use `with TestClient` here, so no lifespan is triggered
    client = TestClient(app)
    
    req_data = {
        "source_type": "video",
        "source": "dummy.mp4",
        "intersection_id": "test_intersection"
    }
    response = client.post("/api/v1/streams/start", json=req_data)
    
    # Expecting failure due to missing event loop
    assert response.status_code == 400
    
    resp_json = response.json()
    assert "detail" in resp_json
    assert resp_json["detail"]["message"] == "Failed to start stream"
    assert "No running asyncio event loop found" in resp_json["detail"]["error"]
