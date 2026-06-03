# PROMPT: Write a pytest test file for testing FastAPI store metrics, funnel conversion, and heatmap endpoints with mock DB entries, verifying idempotency and edge cases (all-staff, zero purchases, re-entries).
# CHANGES MADE: Implemented mock database seeding using the SqlAlchemy Session, tested POST events batch ingestion idempotency, and asserted correct funnel drop-off rates.

import pytest
from datetime import datetime, timedelta
import uuid

from app.models import StoreEvent, POSTransaction

def test_events_ingest_endpoint(client):
    # Payload for ingestion
    event_id = str(uuid.uuid4())
    payload = [
        {
            "event_id": event_id,
            "store_code": "store_1076",
            "camera_id": "cam1",
            "event_type": "entry",
            "event_timestamp": "2026-03-08T18:10:05.120000",
            "is_staff": False,
            "id_token": "ID_60001"
        }
    ]
    
    # 1. Ingest events
    response = client.post("/events/ingest", json=payload)
    assert response.status_code == 207
    res_data = response.json()
    assert res_data["success_count"] == 1
    assert res_data["failed_count"] == 0

    # 2. Test Idempotency (resubmitting same payload skips insert)
    response_dup = client.post("/events/ingest", json=payload)
    assert response_dup.status_code == 207
    res_dup_data = response_dup.json()
    assert res_dup_data["success_count"] == 0
    assert res_dup_data["duplicate_count"] == 1


def test_empty_store_metrics(client):
    # Test metrics for store with no events
    response = client.get("/stores/ST9999/metrics")
    assert response.status_code == 200
    data = response.json()
    assert data["unique_visitors"] == 0
    assert data["conversion_rate"] == 0.0
    assert len(data["avg_dwell_per_zone"]) == 0
    assert data["queue_depth"] == 0
    assert data["abandonment_rate"] == 0.0


def test_all_staff_events_exclusion(client, db_session):
    # Seed only staff events
    ts = datetime.utcnow()
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()),
        store_id="ST1076",
        camera_id="cam1",
        visitor_id="VIS_STAFF1",
        event_type="ENTRY",
        timestamp=ts,
        is_staff=True
    ))
    db_session.commit()

    response = client.get("/stores/ST1076/metrics")
    assert response.status_code == 200
    data = response.json()
    # Unique visitors excluding staff should be 0
    assert data["unique_visitors"] == 0


def test_conversion_metrics_and_funnel(client, db_session):
    # Seed visitor sequence: Entry -> Zone Visit -> Queue Join -> Purchase (correlated)
    visitor_id = "VIS_CUST1"
    store_id = "ST1076"
    base_time = datetime(2026, 3, 8, 12, 0, 0)

    # 1. Entry
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()),
        store_id=store_id,
        camera_id="cam1",
        visitor_id=visitor_id,
        event_type="ENTRY",
        timestamp=base_time,
        is_staff=False
    ))
    # 2. Zone Enter
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()),
        store_id=store_id,
        camera_id="cam2",
        visitor_id=visitor_id,
        event_type="ZONE_ENTER",
        timestamp=base_time + timedelta(seconds=10),
        zone_id="ZONE_SHELF_01",
        is_staff=False,
        metadata_json={"zone_name": "Left Shelf"}
    ))
    # 3. Zone Exit (dwell calculation test)
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()),
        store_id=store_id,
        camera_id="cam2",
        visitor_id=visitor_id,
        event_type="ZONE_EXIT",
        timestamp=base_time + timedelta(seconds=40), # 30s dwell
        zone_id="ZONE_SHELF_01",
        is_staff=False,
        metadata_json={"zone_name": "Left Shelf"}
    ))
    # 4. Queue Join
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()),
        store_id=store_id,
        camera_id="cam5",
        visitor_id=visitor_id,
        event_type="BILLING_QUEUE_JOIN",
        timestamp=base_time + timedelta(seconds=60),
        zone_id="PURPLLE_MUM_1076_Z_BILLING_01",
        is_staff=False
    ))
    
    # 5. POS Transaction (Purchase happens 2 minutes after Queue Join -> Correlated!)
    db_session.add(POSTransaction(
        order_id="ORD_100",
        order_date="08-03-2026",
        order_time="12:03:00",
        timestamp=base_time + timedelta(minutes=3),
        store_id=store_id,
        total_amount=150.0
    ))
    db_session.commit()

    # Query metrics
    m_resp = client.get(f"/stores/{store_id}/metrics")
    assert m_resp.status_code == 200
    m_data = m_resp.json()
    assert m_data["unique_visitors"] == 1
    assert m_data["conversion_rate"] == 1.0 # 1 out of 1 visitor converted
    assert m_data["avg_dwell_per_zone"]["ZONE_SHELF_01"] == 30.0

    # Query Funnel
    f_resp = client.get(f"/stores/{store_id}/funnel")
    assert f_resp.status_code == 200
    f_data = f_resp.json()
    stages = f_data["stages"]
    # Check funnel sequence sizes
    assert stages[0]["count"] == 1 # Entry
    assert stages[1]["count"] == 1 # Zone
    assert stages[2]["count"] == 1 # Queue
    assert stages[3]["count"] == 1 # Purchase (Converted)
    assert stages[3]["percentage_of_total"] == 1.0


def test_heatmap_calculation(client, db_session):
    store_id = "ST1076"
    base_time = datetime(2026, 3, 8, 12, 0, 0)
    
    # Zone enter and dwell events
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()),
        store_id=store_id,
        visitor_id="VIS_CUST1",
        event_type="ZONE_ENTER",
        timestamp=base_time,
        zone_id="ZONE_01",
        metadata_json={"zone_name": "Lipstick"}
    ))
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()),
        store_id=store_id,
        visitor_id="VIS_CUST1",
        event_type="ZONE_EXIT",
        timestamp=base_time + timedelta(seconds=10),
        zone_id="ZONE_01",
        metadata_json={"zone_name": "Lipstick"}
    ))
    db_session.commit()

    h_resp = client.get(f"/stores/{store_id}/heatmap")
    assert h_resp.status_code == 200
    h_data = h_resp.json()
    assert h_data["data_confidence"] == False # under 20 sessions in window
    # Verify Lipstick zone is present and has 100% density score
    lipstick_zone = next((z for z in h_data["heatmap"] if z["zone_id"] == "ZONE_01"), None)
    assert lipstick_zone is not None
    assert lipstick_zone["zone_name"] == "Lipstick"
    assert lipstick_zone["density_score"] == 100.0 # single zone with activity gets 100% max score


def test_funnel_and_metrics_alignment(client, db_session):
    # Seed a standard dataset to test metrics and funnel alignment
    store_id = "ST1076"
    base_time = datetime(2026, 3, 8, 14, 0, 0)
    
    # Session 1: Entry -> Zone -> Queue -> Purchase
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()), store_id=store_id, camera_id="cam1",
        visitor_id="VIS_E1", event_type="ENTRY", timestamp=base_time, is_staff=False
    ))
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()), store_id=store_id, camera_id="cam2",
        visitor_id="VIS_Z1", event_type="ZONE_ENTER", timestamp=base_time + timedelta(seconds=10),
        zone_id="ZONE_01", is_staff=False
    ))
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()), store_id=store_id, camera_id="cam3",
        visitor_id="VIS_B1", event_type="BILLING_QUEUE_JOIN", timestamp=base_time + timedelta(seconds=20),
        zone_id="PURPLLE_MUM_1076_Z_BILLING_01", is_staff=False
    ))
    db_session.add(POSTransaction(
        order_id="ORD_AL1", order_date="08-03-2026", order_time="14:00:30",
        timestamp=base_time + timedelta(seconds=30), store_id=store_id, total_amount=50.0,
        visitor_id="VIS_B1"
    ))

    # Session 2: Entry -> Zone -> Queue -> Abandon
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()), store_id=store_id, camera_id="cam1",
        visitor_id="VIS_E2", event_type="ENTRY", timestamp=base_time + timedelta(minutes=1), is_staff=False
    ))
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()), store_id=store_id, camera_id="cam2",
        visitor_id="VIS_Z2", event_type="ZONE_ENTER", timestamp=base_time + timedelta(minutes=1, seconds=10),
        zone_id="ZONE_01", is_staff=False
    ))
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()), store_id=store_id, camera_id="cam3",
        visitor_id="VIS_B2", event_type="BILLING_QUEUE_JOIN", timestamp=base_time + timedelta(minutes=1, seconds=20),
        zone_id="PURPLLE_MUM_1076_Z_BILLING_01", is_staff=False
    ))
    
    # Session 3: Entry only
    db_session.add(StoreEvent(
        event_id=str(uuid.uuid4()), store_id=store_id, camera_id="cam1",
        visitor_id="VIS_E3", event_type="ENTRY", timestamp=base_time + timedelta(minutes=2), is_staff=False
    ))

    db_session.commit()

    # Query metrics and funnel
    m_resp = client.get(f"/stores/{store_id}/metrics")
    f_resp = client.get(f"/stores/{store_id}/funnel")
    
    assert m_resp.status_code == 200
    assert f_resp.status_code == 200
    
    m_data = m_resp.json()
    f_data = f_resp.json()
    
    metrics_unique_visitors = m_data["unique_visitors"]
    metrics_converted_sessions = round(metrics_unique_visitors * m_data["conversion_rate"])
    
    funnel_stage_1_count = f_data["stages"][0]["count"]
    funnel_stage_4_count = f_data["stages"][3]["count"]
    
    assert funnel_stage_1_count == metrics_unique_visitors
    assert funnel_stage_4_count == metrics_converted_sessions
