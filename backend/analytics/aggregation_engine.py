"""
aggregation_engine.py — Core SQL aggregations for TMC analytics.
"""

from __future__ import annotations

from typing import Any
from datetime import datetime

from sqlalchemy import func, desc, extract
from sqlalchemy.orm import Session

from database.models import MovementEvent


class AggregationEngine:
    """
    Executes high-performance SQL aggregations on the MovementEvent table
    using PostgreSQL-compatible date truncation and grouping.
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
        """
        # Note: date_trunc is PostgreSQL specific. SQLite doesn't have it natively.
        # But since the system is strictly built for Postgres (as per requirements),
        # we can safely use func.date_trunc.
        trunc_col = func.date_trunc(interval, MovementEvent.timestamp).label('period')
        
        query = self.db.query(
            trunc_col,
            func.count(MovementEvent.id).label('total_count')
        )
        
        if camera_id:
            query = query.filter(MovementEvent.camera_id == camera_id)
            
        results = query.group_by('period').order_by('period').all()
        
        return [
            {
                "period": r.period.isoformat() if hasattr(r.period, 'isoformat') else r.period,
                "count": r.total_count
            }
            for r in results
        ]

    def get_peak_hour(self, camera_id: str | None = None) -> dict[str, Any] | None:
        """
        Calculates the peak hour (the hour of the day with the highest traffic).
        """
        # Extract the hour from the timestamp (0-23)
        hour_col = extract('hour', MovementEvent.timestamp).label('hour_of_day')
        
        query = self.db.query(
            hour_col,
            func.count(MovementEvent.id).label('total_count')
        )
        
        if camera_id:
            query = query.filter(MovementEvent.camera_id == camera_id)
            
        result = query.group_by('hour_of_day').order_by(desc('total_count')).first()
        
        if result:
            return {
                "hour": int(result.hour_of_day),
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
        (e.g., 'movement' or 'vehicle_group').
        """
        col = getattr(MovementEvent, dimension)
        
        query = self.db.query(col, func.count(MovementEvent.id))
        
        if camera_id:
            query = query.filter(MovementEvent.camera_id == camera_id)
            
        results = query.group_by(col).all()
        
        return {r[0]: r[1] for r in results if r[0] is not None}
