"""
aggregation_engine.py — Core SQL aggregations for TMC analytics.

Compatible with both PostgreSQL and SQLite backends.
"""

from __future__ import annotations

from typing import Any
from datetime import datetime

from sqlalchemy import func, desc, extract, cast, String
from sqlalchemy.orm import Session

from database.models import MovementEvent


class AggregationEngine:
    """
    Executes SQL aggregations on the MovementEvent table.
    Uses database-agnostic SQLAlchemy functions for PostgreSQL and SQLite compatibility.
    """

    def __init__(self, db: Session):
        self.db = db

    def get_time_series_counts(
        self, 
        interval: str, 
        camera_id: str | None = None
    ) -> list[dict[str, Any]]:
        """
        Groups counts by a specific time interval ('hour', 'day', 'month').
        Uses database-agnostic functions that work on both PostgreSQL and SQLite.
        """
        dialect = self.db.bind.dialect.name if self.db.bind else "sqlite"

        if dialect == "postgresql":
            # PostgreSQL has native date_trunc
            trunc_col = func.date_trunc(interval, MovementEvent.timestamp).label('period')
        else:
            # SQLite: use strftime for date truncation
            format_map = {
                'hour': '%Y-%m-%d %H:00:00',
                'day': '%Y-%m-%d',
                'month': '%Y-%m',
            }
            fmt = format_map.get(interval, '%Y-%m-%d %H:00:00')
            trunc_col = func.strftime(fmt, MovementEvent.timestamp).label('period')
        
        query = self.db.query(
            trunc_col,
            func.count(MovementEvent.id).label('total_count')
        )
        
        if camera_id:
            query = query.filter(MovementEvent.camera_id == camera_id)
            
        results = query.group_by('period').order_by('period').all()
        
        return [
            {
                "period": r.period.isoformat() if hasattr(r.period, 'isoformat') else str(r.period),
                "count": r.total_count
            }
            for r in results
        ]

    def get_peak_hour(self, camera_id: str | None = None) -> dict[str, Any] | None:
        """
        Calculates the peak hour (the hour of the day with the highest traffic).
        """
        dialect = self.db.bind.dialect.name if self.db.bind else "sqlite"

        if dialect == "postgresql":
            hour_col = extract('hour', MovementEvent.timestamp).label('hour_of_day')
        else:
            # SQLite: use strftime to extract hour
            hour_col = cast(
                func.strftime('%H', MovementEvent.timestamp), 
                String
            ).label('hour_of_day')
        
        query = self.db.query(
            hour_col,
            func.count(MovementEvent.id).label('total_count')
        )
        
        if camera_id:
            query = query.filter(MovementEvent.camera_id == camera_id)
            
        result = query.group_by('hour_of_day').order_by(desc('total_count')).first()
        
        if result:
            return {
                "hour": int(result.hour_of_day) if result.hour_of_day is not None else 0,
                "count": result.total_count
            }
        return None

    def get_distribution(
        self, 
        dimension: str, 
        camera_id: str | None = None
    ) -> dict[str, int]:
        """
        Calculates the distribution of counts for a given dimension
        (e.g., 'movement', 'vehicle_group', 'bound_direction',
        'entry_direction', 'exit_direction').
        """
        col = getattr(MovementEvent, dimension, None)
        if col is None:
            return {}
        
        query = self.db.query(col, func.count(MovementEvent.id))
        
        if camera_id:
            query = query.filter(MovementEvent.camera_id == camera_id)
            
        results = query.group_by(col).all()
        
        return {r[0]: r[1] for r in results if r[0] is not None}

    def get_scats_movement_distribution(
        self,
        camera_id: str | None = None,
    ) -> dict[str, int]:
        """
        Returns the full SCATS-style movement distribution.
        Groups by bound_direction + movement (e.g., "Southbound Left": 5).
        
        This is the primary TMC analytics query.
        """
        query = self.db.query(
            MovementEvent.bound_direction,
            MovementEvent.movement,
            func.count(MovementEvent.id).label("count"),
        )

        if camera_id:
            query = query.filter(MovementEvent.camera_id == camera_id)

        results = (
            query
            .filter(MovementEvent.bound_direction.isnot(None))
            .group_by(MovementEvent.bound_direction, MovementEvent.movement)
            .all()
        )

        return {
            f"{r.bound_direction} {r.movement}": r.count
            for r in results
        }
