"""
repositories.py — Data access layer for high-throughput event storage.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert

from database.models import MovementEvent

logger = logging.getLogger(__name__)


class EventRepository:
    """
    Handles persistence of MovementEvents.
    Optimised for bulk inserts and preventing duplicate records.
    """

    def __init__(self, db: Session):
        self.db = db

    def batch_insert_events(self, events: list[dict[str, Any]]) -> int:
        """
        Batch insert movement events using PostgreSQL ON CONFLICT DO NOTHING.
        This gracefully ignores records where (camera_id, track_id) already exists.

        Expected dict keys:
        - track_id: int
        - movement: str
        - vehicle_group: str
        - camera_id: str
        - timestamp: datetime (optional, defaults to now if omitted)

        Returns
        -------
        int
            Number of rows successfully inserted.
        """
        if not events:
            return 0

        # Use PostgreSQL-specific insert to get on_conflict_do_nothing
        stmt = insert(MovementEvent).values(events)
        
        # Prevent duplicates based on the unique constraint
        stmt = stmt.on_conflict_do_nothing(
            constraint='uq_camera_track'
        )

        result = self.db.execute(stmt)
        self.db.commit()
        
        inserted = result.rowcount
        logger.debug("Batch inserted %d/%d events", inserted, len(events))
        return inserted

    def get_event_count(self, camera_id: str | None = None) -> int:
        """
        Return the total number of movement events, optionally filtered
        by camera_id.
        """
        query = self.db.query(MovementEvent)
        if camera_id:
            query = query.filter(MovementEvent.camera_id == camera_id)
        return query.count()
