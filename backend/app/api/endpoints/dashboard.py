"""
dashboard.py — FastAPI endpoints and WebSocket for the live dashboard.
"""

from typing import Any

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy import func
from sqlalchemy.orm import Session

from database.database import get_db
from database.models import MovementEvent

router = APIRouter()


class ConnectionManager:
    """Manages active WebSocket connections for live broadcasting."""
    def __init__(self) -> None:
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, data: dict[str, Any]) -> None:
        """Send JSON data to all connected clients."""
        for connection in self.active_connections:
            try:
                await connection.send_json(data)
            except Exception:
                pass


# Global manager instance
manager = ConnectionManager()


@router.get("/health")
def get_health() -> dict[str, str]:
    """Dashboard-specific health check."""
    return {"status": "ok"}


@router.get("/live-counts")
def get_live_counts(camera_id: str | None = None, db: Session = Depends(get_db)) -> dict[str, dict[str, int]]:
    """
    Returns aggregated counts grouped by movement and vehicle group.
    
    Example Output:
    {
        "left": {
            "two_wheeler": 20,
            "car_class": 10,
            "truck_class": 2
        },
        "straight": { ... }
    }
    """
    query = db.query(
        MovementEvent.movement, 
        MovementEvent.vehicle_group, 
        func.count(MovementEvent.id)
    )
    if camera_id:
        query = query.filter(MovementEvent.camera_id == camera_id)
        
    results = query.group_by(MovementEvent.movement, MovementEvent.vehicle_group).all()

    counts: dict[str, dict[str, int]] = {}
    for movement, group, count in results:
        mov_lower = movement.lower()
        if mov_lower not in counts:
            counts[mov_lower] = {}
            
        # Map "Car Class" -> "car_class"
        group_key = group.lower().replace(" ", "_")
        counts[mov_lower][group_key] = count
        
    return counts


@router.get("/vehicles")
def get_vehicles(camera_id: str | None = None, db: Session = Depends(get_db)) -> dict[str, int]:
    """
    Returns total vehicle counts aggregated by vehicle group.
    """
    query = db.query(MovementEvent.vehicle_group, func.count(MovementEvent.id))
    if camera_id:
        query = query.filter(MovementEvent.camera_id == camera_id)
        
    results = query.group_by(MovementEvent.vehicle_group).all()
    
    return {group.lower().replace(" ", "_"): count for group, count in results}


@router.get("/events")
def get_events(camera_id: str | None = None, limit: int = 100, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    """
    Returns the most recent movement events.
    """
    query = db.query(MovementEvent)
    if camera_id:
        query = query.filter(MovementEvent.camera_id == camera_id)
        
    events = query.order_by(MovementEvent.timestamp.desc()).limit(limit).all()
    
    return [
        {
            "id": e.id,
            "track_id": e.track_id,
            "timestamp": e.timestamp.isoformat() if e.timestamp else None,
            "movement": e.movement,
            "vehicle_group": e.vehicle_group,
            "camera_id": e.camera_id
        }
        for e in events
    ]


@router.websocket("/ws/live")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """
    WebSocket endpoint for real-time dashboard updates.
    """
    await manager.connect(websocket)
    try:
        while True:
            # Keep connection alive and await any incoming commands
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(websocket)
