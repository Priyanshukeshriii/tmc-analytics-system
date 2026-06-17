from pydantic import BaseModel, ConfigDict
from datetime import datetime
from app.models.detection import MovementDirection, VehicleType

class VehicleDetectionBase(BaseModel):
    tracking_id: str
    vehicle_type: VehicleType
    movement_direction: MovementDirection
    entry_zone: str
    exit_zone: str

class VehicleDetectionCreate(VehicleDetectionBase):
    pass

class VehicleDetectionResponse(VehicleDetectionBase):
    id: int
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)
