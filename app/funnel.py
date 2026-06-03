from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_
from datetime import datetime, timedelta
from typing import Dict, Any, List, Set, Optional
import logging

from .models import StoreEvent, POSTransaction

logger = logging.getLogger("store_intelligence.funnel")

def get_store_funnel(db: Session, store_id: str, start_time: Optional[datetime] = None, end_time: Optional[datetime] = None) -> Dict[str, Any]:
    """
    Computes the conversion funnel for a store:
    Entry -> Zone Visit -> Billing Queue -> Purchase
    Counts and drop-off percentages are computed on a per-session (visitor_id) basis.
    """
    sid = store_id.strip().upper()
    if sid.startswith("STORE_"):
        sid = sid.replace("STORE_", "ST")

    # Default to min/max date bounds if not provided
    if not start_time or not end_time:
        min_ev = db.query(func.min(StoreEvent.timestamp)).filter(StoreEvent.store_id == sid).scalar()
        max_ev = db.query(func.max(StoreEvent.timestamp)).filter(StoreEvent.store_id == sid).scalar()
        min_pos = db.query(func.min(POSTransaction.timestamp)).filter(POSTransaction.store_id == sid).scalar()
        max_pos = db.query(func.max(POSTransaction.timestamp)).filter(POSTransaction.store_id == sid).scalar()
        
        starts = [t for t in [min_ev, min_pos] if t]
        ends = [t for t in [max_ev, max_pos] if t]
        
        start_time = min(starts) - timedelta(seconds=1) if starts else datetime.min
        end_time = max(ends) + timedelta(seconds=1) if ends else datetime.max

    # Reconstruct unified visitor sessions
    from .metrics import get_visitor_session_map
    visitor_map = get_visitor_session_map(db, sid)

    # Load events and transactions in current time window
    events = db.query(StoreEvent).filter(
        and_(
            StoreEvent.store_id == sid,
            StoreEvent.is_staff == False,
            StoreEvent.timestamp >= start_time,
            StoreEvent.timestamp <= end_time
        )
    ).all()

    pos_transactions = db.query(POSTransaction).filter(
        and_(
            POSTransaction.store_id == sid,
            POSTransaction.timestamp >= start_time,
            POSTransaction.timestamp <= end_time
        )
    ).all()

    # Map database records to unified session IDs
    mapped_events = []
    for e in events:
        session_id = visitor_map.get(e.visitor_id, e.visitor_id)
        mapped_events.append((session_id, e))

    mapped_txns = []
    for t in pos_transactions:
        session_id = visitor_map.get(t.visitor_id, t.visitor_id) if t.visitor_id else None
        mapped_txns.append((session_id, t))

    # 1. Entry Segment (all entry sessions)
    entry_sessions = {s_id for s_id, e in mapped_events if e.event_type == "ENTRY"}
    if len(entry_sessions) == 0 and len(mapped_events) > 0:
        entry_sessions = {s_id for s_id, e in mapped_events}
    all_visitors = entry_sessions

    # 2. Zone Visit Segment (visitors who visited any shelf/display zone)
    zone_sessions = {
        s_id for s_id, e in mapped_events
        if e.event_type in ("ZONE_ENTER", "ZONE_DWELL")
        and e.zone_id is not None
        and "BILLING" not in e.zone_id.upper()
    }
    zone_visitors = zone_sessions.intersection(all_visitors)

    # 3. Billing Queue Segment (visitors who joined the billing queue)
    billing_sessions = {
        s_id for s_id, e in mapped_events 
        if e.event_type == "BILLING_QUEUE_JOIN" or (e.zone_id and "BILLING" in e.zone_id.upper())
    }
    billing_visitors = billing_sessions.intersection(zone_visitors)
    
    session_billing_times = {}
    for s_id, e in mapped_events:
        if e.event_type == "BILLING_QUEUE_JOIN" or (e.zone_id and "BILLING" in e.zone_id.upper()):
            session_billing_times.setdefault(s_id, []).append(e.timestamp)

    # 4. Purchase Segment (billing queue visitors who had a POS transaction within 5 minutes)
    purchase_visitors = set()
    for s_id, t in mapped_txns:
        txn_ts = t.timestamp
        window_start = txn_ts - timedelta(minutes=5)
        
        if s_id and s_id in billing_visitors:
            purchase_visitors.add(s_id)
        else:
            for active_sid in billing_visitors:
                billing_times = session_billing_times.get(active_sid, [])
                for b_ts in billing_times:
                    if window_start <= b_ts <= txn_ts:
                        purchase_visitors.add(active_sid)
                        break

    # Calculations
    count_entry = len(all_visitors)
    count_zone = len(zone_visitors)
    count_billing = len(billing_visitors)
    count_purchase = len(purchase_visitors)

    # Progress Rates
    rate_zone = round(count_zone / count_entry, 4) if count_entry > 0 else 0.0
    rate_billing = round(count_billing / count_zone, 4) if count_zone > 0 else 0.0
    rate_purchase = round(count_purchase / count_billing, 4) if count_billing > 0 else 0.0

    # Drop-off Rates
    drop_zone = round(1.0 - rate_zone, 4)
    drop_billing = round(1.0 - rate_billing, 4)
    drop_purchase = round(1.0 - rate_purchase, 4)

    return {
        "store_id": store_id,
        "stages": [
            {
                "stage": "1. Entry",
                "count": count_entry,
                "percentage_of_total": 1.0,
                "progress_rate_from_previous": 1.0,
                "drop_off_rate_from_previous": 0.0
            },
            {
                "stage": "2. Zone Visit",
                "count": count_zone,
                "percentage_of_total": round(count_zone / count_entry, 4) if count_entry > 0 else 0.0,
                "progress_rate_from_previous": rate_zone,
                "drop_off_rate_from_previous": drop_zone
            },
            {
                "stage": "3. Billing Queue",
                "count": count_billing,
                "percentage_of_total": round(count_billing / count_entry, 4) if count_entry > 0 else 0.0,
                "progress_rate_from_previous": rate_billing,
                "drop_off_rate_from_previous": drop_billing
            },
            {
                "stage": "4. Purchase",
                "count": count_purchase,
                "percentage_of_total": round(count_purchase / count_entry, 4) if count_entry > 0 else 0.0,
                "progress_rate_from_previous": rate_purchase,
                "drop_off_rate_from_previous": drop_purchase
            }
        ]
    }
