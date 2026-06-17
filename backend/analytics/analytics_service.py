"""
analytics_service.py — Business logic for TMC metrics and reporting.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from analytics.aggregation_engine import AggregationEngine


class AnalyticsService:
    """
    Coordinates data retrieval for the analytics API endpoints.
    Combines basic time series counts with distribution and peak summaries.
    """

    def __init__(self, db: Session):
        self.engine = AggregationEngine(db)

    def get_hourly_analytics(self, camera_id: str | None = None) -> dict[str, Any]:
        """Returns hourly counts alongside overall distributions and peak hour."""
        return self._build_analytics_payload("hour", camera_id)

    def get_daily_analytics(self, camera_id: str | None = None) -> dict[str, Any]:
        """Returns daily counts alongside overall distributions and peak hour."""
        return self._build_analytics_payload("day", camera_id)

    def get_monthly_analytics(self, camera_id: str | None = None) -> dict[str, Any]:
        """Returns monthly counts alongside overall distributions and peak hour."""
        return self._build_analytics_payload("month", camera_id)

    def _build_analytics_payload(self, interval: str, camera_id: str | None) -> dict[str, Any]:
        """Helper to construct the uniform response structure for the APIs."""
        timeseries = self.engine.get_time_series_counts(interval, camera_id)
        
        # We always return the global summary statistics so dashboards
        # don't need to make 5 different requests to populate their views.
        peak = self.engine.get_peak_hour(camera_id)
        vehicles = self.engine.get_distribution("vehicle_group", camera_id)
        directions = self.engine.get_distribution("movement", camera_id)

        return {
            "interval": interval,
            "timeseries": timeseries,
            "summary": {
                "peak_hour": peak,
                "vehicle_classes": vehicles,
                "directions": directions
            }
        }
