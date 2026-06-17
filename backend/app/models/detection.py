from sqlalchemy import Column, Integer, String, DateTime, Enum, ForeignKey
from sqlalchemy.sql import func
from app.db.database import Base
import enum

class MovementDirection(str, enum.Enum):
    LEFT = "left"
    RIGHT = "right"
    STRAIGHT = "straight"
    U_TURN = "u_turn"

class VehicleType(str, enum.Enum):
    CAR = "car"
    TRUCK = "truck"
    BUS = "bus"
    MOTORCYCLE = "motorcycle"
    BICYCLE = "bicycle"

class VehicleDetection(Base):
    __tablename__ = "vehicle_detections"

    id = Column(Integer, primary_key=True, index=True)
    tracking_id = Column(String, index=True)
    vehicle_type = Column(Enum(VehicleType))
    movement_direction = Column(Enum(MovementDirection))
    entry_zone = Column(String)
    exit_zone = Column(String)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())
