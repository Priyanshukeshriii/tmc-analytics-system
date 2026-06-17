"""
test_pipeline.py — Integration tests for the full TMC pipeline and stream manager.
"""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch
import numpy as np

from processing.pipeline import TMCPipeline
from processing.stream_manager import StreamManager


class TestPipelineIntegration(unittest.TestCase):
    """
    Tests the interaction between the logic modules inside TMCPipeline
    and verifies that the stream manager successfully starts/stops threads.
    """

    @patch("processing.pipeline.IntersectionManager")
    @patch("processing.pipeline.Detector")
    @patch("processing.pipeline.ByteTrackManager")
    def test_pipeline_process_frame_empty(self, mock_tracker_cls, mock_detector_cls, mock_im_cls):
        """Pipeline should handle empty frames (no detections) gracefully."""
        # Setup mocks
        mock_im = mock_im_cls.return_value
        mock_layout = MagicMock()
        mock_layout.entry_zone = [[0, 0], [100, 0], [100, 100], [0, 100]]
        mock_layout.straight_exit_zone = []
        mock_layout.left_exit_zone = []
        mock_layout.right_exit_zone = []
        mock_im.get_intersection.return_value = mock_layout
        
        mock_detector = mock_detector_cls.return_value
        mock_det_result = MagicMock()
        mock_det_result.detections = []
        mock_detector.detect.return_value = mock_det_result
        
        # Instantiate
        pipeline = TMCPipeline("test_junction")
        
        # Process a black frame
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        annotated, events = pipeline.process_frame(frame)
        
        # Assertions
        self.assertEqual(len(events), 0)
        self.assertEqual(annotated.shape, (480, 640, 3))
        mock_detector.detect.assert_called_once()

    @patch("processing.stream_manager.asyncio.get_running_loop")
    @patch("processing.stream_manager.threading.Thread")
    @patch("processing.stream_manager.VideoProcessor")
    def test_stream_manager_lifecycle(self, mock_vp_cls, mock_thread_cls, mock_get_loop):
        """Verify the stream manager correctly spawns and stops tracking threads."""
        manager = StreamManager()
        
        # Test start
        success = manager.start_stream("stream_01", "test.mp4", "test_junction")
        self.assertTrue(success)
        self.assertIn("stream_01", manager.active_streams)
        mock_thread_cls.return_value.start.assert_called_once()
        
        # Test start duplicate
        success2 = manager.start_stream("stream_01", "test.mp4", "test_junction")
        self.assertFalse(success2)
        
        # Test get_status
        status = manager.get_status()
        self.assertIn("stream_01", status)
        
        # Test stop
        success_stop = manager.stop_stream("stream_01")
        self.assertTrue(success_stop)
        self.assertNotIn("stream_01", manager.active_streams)
        mock_vp_cls.return_value.stop.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
