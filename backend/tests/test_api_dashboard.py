"""
test_api_dashboard.py — Unit tests for the dashboard APIs and WebSocket.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from database.database import get_db
from database.models import MovementEvent


# Dummy dependency override
def override_get_db():
    class DummySession:
        def query(self, *args, **kwargs):
            return self
            
        def filter(self, *args, **kwargs):
            return self
            
        def group_by(self, *args, **kwargs):
            return self
            
        def order_by(self, *args, **kwargs):
            return self
            
        def limit(self, *args, **kwargs):
            return self

        def all(self):
            return []

    yield DummySession()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


def test_get_health():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_get_live_counts_empty():
    response = client.get("/api/v1/live-counts")
    assert response.status_code == 200
    assert response.json() == {}


def test_get_vehicles_empty():
    response = client.get("/api/v1/vehicles")
    assert response.status_code == 200
    assert response.json() == {}


def test_get_events_empty():
    response = client.get("/api/v1/events")
    assert response.status_code == 200
    assert response.json() == []


def test_websocket_ping_pong():
    with client.websocket_connect("/api/v1/ws/live") as websocket:
        websocket.send_text("ping")
        data = websocket.receive_text()
        assert data == "pong"
