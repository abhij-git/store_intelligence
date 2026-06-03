# PROMPT: Write a pytest test file for testing anomalies detection and health status checks in a FastAPI store intelligence app, verifying queue spike alerts and stale feed lags.
# CHANGES MADE: Created mock events for queue spike anomalies, asserted health check output values, and tested database drop 503 HTTP errors.

import pytest
from datetime import datetime, timedelta
import uuid

from app.models import StoreEvent
from app.database import get_db

def test_health_endpoint_healthy(client, db_session):
    # Seed one event to establish a recent timestamp (so it's not empty)
    ts = datetime.utcnow() # Use current time to avoid STALE_FEED warning
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()),
        store_id="ST1076",
        camera_id="cam1",
        visitor_id="VIS_CUST1",
        event_type="ENTRY",
        timestamp=ts,
        is_staff=False
    ))
    db_session.commit()

    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "OK"
    assert data["database"] == "CONNECTED"
    assert "ST1076" in data["store_feeds"]
    assert len(data["warnings"]) == 0


def test_health_endpoint_stale_feed(client, db_session):
    # Seed an event that is 30 minutes old -> triggers STALE_FEED warning!
    stale_ts = datetime.utcnow() - timedelta(minutes=30)
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()),
        store_id="ST1076",
        camera_id="cam1",
        visitor_id="VIS_CUST1",
        event_type="ENTRY",
        timestamp=stale_ts,
        is_staff=False
    ))
    db_session.commit()

    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "DEGRADED"
    assert len(data["warnings"]) == 1
    assert data["warnings"][0]["type"] == "STALE_FEED"
    assert data["warnings"][0]["store_id"] == "ST1076"


def test_queue_spike_anomaly(client, db_session):
    store_id = "ST1076"
    base_time = datetime(2026, 3, 8, 12, 0, 0)

    # Seed 6 unique visitors joining the billing queue within the active window (triggers WARN anomaly)
    for i in range(6):
        db_session.add(StoreEvent(
            event_id=str(uuid.uuid4()),
            store_id=store_id,
            camera_id="cam5",
            visitor_id=f"VIS_Q_{i}",
            event_type="BILLING_QUEUE_JOIN",
            timestamp=base_time,
            is_staff=False
        ))
    db_session.commit()

    response = client.get(f"/stores/{store_id}/anomalies")
    assert response.status_code == 200
    data = response.json()
    
    # We should have at least one queue spike anomaly
    queue_spikes = [a for a in data if a["type"] == "BILLING_QUEUE_SPIKE"]
    assert len(queue_spikes) >= 1
    assert queue_spikes[0]["severity"] == "WARN"
    assert "suggested_action" in queue_spikes[0]


def test_database_graceful_degradation(client):
    # Override get_db to simulate a database connection error (OperationalError)
    from sqlalchemy.exc import OperationalError
    
    def override_get_db_error():
        # Raise an operational error during DB session yield
        raise OperationalError("select 1", {}, "Connection refused")
        yield None

    # Apply override to FastAPI dependency
    from app.main import app
    app.dependency_overrides[get_db] = override_get_db_error

    try:
        response = client.get("/health")
        # Should return a structured 503 response
        assert response.status_code == 503
        data = response.json()
        assert data["error"] == "Service Unavailable"
        assert "Database is currently unavailable" in data["message"]
    finally:
        # Clear override
        app.dependency_overrides.clear()
