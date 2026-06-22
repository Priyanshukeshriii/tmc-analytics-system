"""
models.py — SQLAlchemy ORM models for event persistence.
"""

from sqlalchemy import Column, Integer, String, DateTime, Index, UniqueConstraint, Float
from sqlalchemy.sql import func
from database.database import Base

class MovementEvent(Base):
    """
    Records completed vehicle movements through an intersection.
    Designed for high volume and efficient querying.
    """
    __tablename__ = "movement_events"

    id = Column(Integer, primary_key=True, index=True)
    track_id = Column(Integer, nullable=False)
    timestamp = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    movement = Column(String(50), nullable=False)
    vehicle_group = Column(String(50), nullable=False)
    camera_id = Column(String(100), nullable=False)
    speed = Column(Float, nullable=True)
    direction = Column(String(50), nullable=True)

    __table_args__ = (
        # 1. Prevent duplicates: A given track ID on a given camera can only have one movement event.
        # This unique constraint allows ON CONFLICT DO NOTHING during batch inserts.
        UniqueConstraint('camera_id', 'track_id', name='uq_camera_track'),
        
        # 2. Support millions of records: Indexes for common analytical queries
        # - Querying by time range
        Index('ix_movement_events_timestamp', 'timestamp'),
        # - Querying by camera and time
        Index('ix_movement_events_camera_timestamp', 'camera_id', 'timestamp'),
        # - Aggregating by movement type and vehicle group
        Index('ix_movement_events_group_movement', 'vehicle_group', 'movement'),
    )
