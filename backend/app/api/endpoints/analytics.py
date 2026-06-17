"""
analytics.py — FastAPI endpoints for historical TMC metrics.
"""

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from database.database import get_db
from analytics.analytics_service import AnalyticsService

router = APIRouter()


@router.get("/hourly")
def get_hourly_analytics(
    camera_id: str | None = None, 
    db: Session = Depends(get_db)
) -> dict[str, Any]:
    """
    Returns time series counts aggregated by hour, along with peak hour,
    vehicle class distribution, and direction distribution.
    """
    service = AnalyticsService(db)
    return service.get_hourly_analytics(camera_id)


@router.get("/daily")
def get_daily_analytics(
    camera_id: str | None = None, 
    db: Session = Depends(get_db)
) -> dict[str, Any]:
    """
    Returns time series counts aggregated by day, along with peak hour,
    vehicle class distribution, and direction distribution.
    """
    service = AnalyticsService(db)
    return service.get_daily_analytics(camera_id)


@router.get("/monthly")
def get_monthly_analytics(
    camera_id: str | None = None, 
    db: Session = Depends(get_db)
) -> dict[str, Any]:
    """
    Returns time series counts aggregated by month, along with peak hour,
    vehicle class distribution, and direction distribution.
    """
    service = AnalyticsService(db)
    return service.get_monthly_analytics(camera_id)
