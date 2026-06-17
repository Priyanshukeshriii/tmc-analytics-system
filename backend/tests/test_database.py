"""
test_database.py — Unit tests for the high-throughput event storage layer.
"""

from __future__ import annotations

import unittest
from datetime import datetime
from unittest.mock import MagicMock

from sqlalchemy.dialects.postgresql import insert

from database.models import MovementEvent
from database.repositories import EventRepository


class TestEventRepository(unittest.TestCase):
    """
    Tests the repository methods without requiring a live Postgres instance
    by mocking the SQLAlchemy Session and inspecting the generated statements.
    """

    def setUp(self):
        self.mock_session = MagicMock()
        self.mock_result = MagicMock()
        self.mock_session.execute.return_value = self.mock_result
        self.repo = EventRepository(self.mock_session)

    def test_batch_insert_empty_list(self):
        """Should immediately return 0 and not hit the database."""
        inserted = self.repo.batch_insert_events([])
        self.assertEqual(inserted, 0)
        self.mock_session.execute.assert_not_called()

    def test_batch_insert_valid_events(self):
        """Should construct an ON CONFLICT DO NOTHING insert statement."""
        self.mock_result.rowcount = 2
        
        events = [
            {
                "track_id": 1,
                "movement": "left",
                "vehicle_group": "Car Class",
                "camera_id": "cam_01",
            },
            {
                "track_id": 2,
                "movement": "straight",
                "vehicle_group": "Truck Class",
                "camera_id": "cam_01",
            }
        ]

        inserted = self.repo.batch_insert_events(events)
        
        self.assertEqual(inserted, 2)
        self.mock_session.execute.assert_called_once()
        self.mock_session.commit.assert_called_once()
        
        # Verify the statement passed to execute was an insert with on_conflict_do_nothing
        # Getting the actual compiled statement in a test requires inspecting the AST, 
        # but we can at least assert execute was called with a statement.
        stmt = self.mock_session.execute.call_args[0][0]
        self.assertTrue(hasattr(stmt, "on_conflict_do_nothing"))

    def test_get_event_count(self):
        """Should build correct queries for counting events."""
        mock_query = self.mock_session.query.return_value
        mock_query.count.return_value = 42

        count = self.repo.get_event_count()
        self.assertEqual(count, 42)
        self.mock_session.query.assert_called_once_with(MovementEvent)
        
    def test_get_event_count_with_camera_filter(self):
        """Should apply camera filter if provided."""
        mock_query = self.mock_session.query.return_value
        mock_filter = mock_query.filter.return_value
        mock_filter.count.return_value = 15
        
        count = self.repo.get_event_count(camera_id="cam_01")
        self.assertEqual(count, 15)
        mock_query.filter.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
