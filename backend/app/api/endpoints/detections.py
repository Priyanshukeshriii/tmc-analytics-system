from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from app.db.database import get_db
from app.models.detection import VehicleDetection
from app.schemas.detection import VehicleDetectionResponse, VehicleDetectionCreate

router = APIRouter()

@router.get("/", response_model=List[VehicleDetectionResponse])
def read_detections(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    """
    Retrieve turning movement counts / detections.
    """
    detections = db.query(VehicleDetection).offset(skip).limit(limit).all()
    return detections

@router.post("/", response_model=VehicleDetectionResponse)
def create_detection(detection: VehicleDetectionCreate, db: Session = Depends(get_db)):
    """
    Create a new vehicle detection record. 
    (To be used by the CV pipeline internally or via API)
    """
    db_detection = VehicleDetection(**detection.model_dump())
    db.add(db_detection)
    db.commit()
    db.refresh(db_detection)
    return db_detection
