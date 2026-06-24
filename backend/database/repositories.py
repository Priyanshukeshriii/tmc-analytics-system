"""
repositories.py — Data access layer for high-throughput event storage.

Compatible with both PostgreSQL and SQLite backends.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session
from sqlalchemy import inspect

from database.models import MovementEvent

logger = logging.getLogger(__name__)


class EventRepository:
    """
    Handles persistence of MovementEvents.
    Uses database-agnostic ORM operations to support both PostgreSQL and SQLite.
    """

    def __init__(self, db: Session):
        self.db = db
        # Detect database dialect once
        self._dialect = db.bind.dialect.name if db.bind else "unknown"
        logger.info("EventRepository initialised | dialect=%s", self._dialect)

    def batch_insert_events(self, events: list[dict[str, Any]]) -> int:
        """
        Insert movement events into the database.

        Uses ORM-based insert for universal compatibility across
        PostgreSQL and SQLite. Handles duplicates gracefully by
        checking for existing (camera_id, track_id) pairs.

        Expected dict keys:
        - track_id: int
        - movement: str
        - vehicle_group: str
        - camera_id: str
        - speed: float (optional)
        - direction: str (optional)
        - entry_direction: str (optional)
        - exit_direction: str (optional)
        - bound_direction: str (optional)

        Returns
        -------
        int
            Number of rows successfully inserted.
        """
        if not events:
            return 0

        inserted_count = 0

        # Get the valid column names from the model to filter out extraneous keys
        valid_columns = {c.key for c in inspect(MovementEvent).mapper.column_attrs}

        for event_data in events:
            try:
                # Check for duplicate (camera_id, track_id)
                existing = (
                    self.db.query(MovementEvent)
                    .filter(
                        MovementEvent.camera_id == event_data.get("camera_id"),
                        MovementEvent.track_id == event_data.get("track_id"),
                    )
                    .first()
                )

                if existing:
                    logger.debug(
                        "DUPLICATE SKIPPED: track_id=%s camera_id=%s",
                        event_data.get("track_id"),
                        event_data.get("camera_id"),
                    )
                    continue

                # Filter event dict to only valid model columns
                filtered = {k: v for k, v in event_data.items() if k in valid_columns and k != "id"}

                # Create the ORM object
                event_obj = MovementEvent(**filtered)
                self.db.add(event_obj)
                inserted_count += 1

                logger.info(
                    "EVENT SAVED: track_id=%s, movement=%s, bound=%s, vehicle=%s, camera=%s",
                    event_data.get("track_id"),
                    event_data.get("movement"),
                    event_data.get("bound_direction"),
                    event_data.get("vehicle_group"),
                    event_data.get("camera_id"),
                )

            except Exception as e:
                logger.error(
                    "EVENT INSERT FAILED: track_id=%s error=%s",
                    event_data.get("track_id"),
                    e,
                )
                self.db.rollback()
                continue

        # Commit all successful inserts in one batch
        if inserted_count > 0:
            try:
                self.db.commit()
                logger.info(
                    "BATCH COMMITTED: %d/%d events inserted successfully",
                    inserted_count,
                    len(events),
                )
            except Exception as e:
                logger.error("BATCH COMMIT FAILED: %s", e)
                self.db.rollback()
                inserted_count = 0

        return inserted_count

    def get_event_count(self, camera_id: str | None = None) -> int:
        """
        Return the total number of movement events, optionally filtered
        by camera_id.
        """
        query = self.db.query(MovementEvent)
        if camera_id:
            query = query.filter(MovementEvent.camera_id == camera_id)
        return query.count()
