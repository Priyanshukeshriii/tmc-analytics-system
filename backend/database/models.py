"""
models.py — SQLAlchemy ORM models for event persistence.
"""

from datetime import datetime, timezone

from sqlalchemy import Column, Integer, String, DateTime, Index, UniqueConstraint, Float
from sqlalchemy.sql import func
from database.database import Base

class MovementEvent(Base):
    """
    Records completed vehicle movements through an intersection.
    Designed for high volume and efficient querying.
    
    Uses SCATS-style entry/exit direction model:
    - entry_direction: which road the vehicle entered from (N/S/E/W)
    - exit_direction: which road the vehicle departed to (N/S/E/W)  
    - bound_direction: approach descriptor (Northbound/Southbound/etc.)
    - movement: turn type (Left/Right/Straight/U-Turn)
    """
    __tablename__ = "movement_events"

    id = Column(Integer, primary_key=True, index=True)
    track_id = Column(Integer, nullable=False)
    timestamp = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), server_default=func.now())
    movement = Column(String(50), nullable=False)
    vehicle_group = Column(String(50), nullable=False)
    camera_id = Column(String(100), nullable=False)
    speed = Column(Float, nullable=True)
    direction = Column(String(50), nullable=True)
    # SCATS-style directional fields
    entry_direction = Column(String(20), nullable=True)
    exit_direction = Column(String(20), nullable=True)
    bound_direction = Column(String(20), nullable=True)
    # Bug #5: Frame number for video-time-based timeline
    frame_number = Column(Integer, nullable=True)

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
        # - Aggregating by bound direction (SCATS queries)
        Index('ix_movement_events_bound_direction', 'bound_direction', 'movement'),
    )
