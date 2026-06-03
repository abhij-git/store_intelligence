from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_
from datetime import datetime, timedelta
from typing import Dict, Any, List
import logging

from .models import StoreEvent, POSTransaction
from .metrics import get_store_metrics

logger = logging.getLogger("store_intelligence.anomalies")

def detect_store_anomalies(db: Session, store_id: str) -> List[Dict[str, Any]]:
    """
    Scans for active store anomalies:
    - Queue Spike: billing queue depth above threshold
    - Conversion Drop: current conversion rate dropped significantly vs baseline / 7-day avg
    - Dead Zone: product zones with no entries in the last 30 minutes
    """
    sid = store_id.strip().upper()
    if sid.startswith("STORE_"):
        sid = sid.replace("STORE_", "ST")

    anomalies = []
    
    # Get the latest timestamp in the database to anchor our "now" time
    # We look at the max of both events and transactions to handle delayed POS entries.
    latest_event_ts = db.query(func.max(StoreEvent.timestamp)).filter(StoreEvent.store_id == sid).scalar()
    latest_txn_ts = db.query(func.max(POSTransaction.timestamp)).filter(POSTransaction.store_id == sid).scalar()
    
    starts = [t for t in [latest_event_ts, latest_txn_ts] if t]
    if not starts:
        # Empty DB, no anomalies can be calculated
        return []
    
    now = max(starts)
    
    # 1. Queue Spike Check
    # Calculate queue depth right now (last 15m of events)
    metrics = get_store_metrics(db, sid, now - timedelta(minutes=15), now)
    q_depth = metrics.get("queue_depth", 0)
    
    if q_depth >= 10:
        anomalies.append({
            "type": "BILLING_QUEUE_SPIKE",
            "severity": "CRITICAL",
            "message": f"Critical queue buildup: {q_depth} visitors currently waiting.",
            "suggested_action": "Immediately open backup checkout counters and deploy mobile POS terminals.",
            "timestamp": now.isoformat() + "Z"
        })
    elif q_depth >= 5:
        anomalies.append({
            "type": "BILLING_QUEUE_SPIKE",
            "severity": "WARN",
            "message": f"Queue buildup detected: {q_depth} visitors waiting.",
            "suggested_action": "Prepare billing staff to open a secondary checkout counter if queue grows further.",
            "timestamp": now.isoformat() + "Z"
        })

    # 2. Conversion Drop Check
    # Current conversion rate (last 1 hour)
    current_metrics = get_store_metrics(db, sid, now - timedelta(hours=1), now)
    current_conv = current_metrics.get("conversion_rate", 0.0)
    
    # Baseline conversion rate (historical 7-day average)
    # We aggregate historical conversion rate over all available historical data (excluding the last 1 hour)
    hist_start = now - timedelta(days=7)
    hist_end = now - timedelta(hours=1)
    
    historical_metrics = get_store_metrics(db, sid, hist_start, hist_end)
    historical_conv = historical_metrics.get("conversion_rate", 0.0)
    
    # Default baseline if historical data is too sparse (fewer than 20 sessions)
    unique_visitors_total = historical_metrics.get("unique_visitors", 0)
    if unique_visitors_total < 20:
        # Standard retail conversion rate baseline for beauty stores is around 15-20%
        historical_conv = 0.18
        
    if historical_conv > 0:
        drop_pct = (historical_conv - current_conv) / historical_conv
        if drop_pct >= 0.50:
            anomalies.append({
                "type": "CONVERSION_DROP",
                "severity": "CRITICAL",
                "message": f"Critical conversion rate drop: Current rate {round(current_conv*100, 2)}% is {round(drop_pct*100, 1)}% lower than 7-day average ({round(historical_conv*100, 2)}%).",
                "suggested_action": "Check POS API integration status. Perform immediate walk-through to audit billing queue friction and customer service bottlenecks.",
                "timestamp": now.isoformat() + "Z"
            })
        elif drop_pct >= 0.30:
            anomalies.append({
                "type": "CONVERSION_DROP",
                "severity": "WARN",
                "message": f"Conversion rate drop detected: Current rate {round(current_conv*100, 2)}% is {round(drop_pct*100, 1)}% lower than 7-day average.",
                "suggested_action": "Verify item price displays, monitor queue abandonment rates, and audit display stocking.",
                "timestamp": now.isoformat() + "Z"
            })

    # 3. Dead Zone Check (no entries in the last 30 minutes in key product zones)
    # Find all product zones that have historical visits in this store
    all_zones = db.query(func.distinct(StoreEvent.zone_id)).filter(
        and_(
            StoreEvent.store_id == sid,
            StoreEvent.zone_id != None,
            StoreEvent.event_type.in_(["ZONE_ENTER", "ZONE_DWELL"]),
            ~StoreEvent.zone_id.like("%BILLING%")
        )
    ).all()
    zone_ids = [z[0] for z in all_zones if z[0]]
    
    # Find which zones have entries in the last 30 minutes
    recent_entries = db.query(func.distinct(StoreEvent.zone_id)).filter(
        and_(
            StoreEvent.store_id == sid,
            StoreEvent.timestamp >= now - timedelta(minutes=30),
            StoreEvent.timestamp <= now,
            StoreEvent.event_type.in_(["ZONE_ENTER", "ZONE_DWELL"])
        )
    ).all()
    active_zone_ids = {r[0] for r in recent_entries if r[0]}
    
    for z_id in zone_ids:
        if z_id not in active_zone_ids:
            # Look up zone name from the database events
            z_name_row = db.query(StoreEvent.metadata_json).filter(
                and_(
                    StoreEvent.store_id == sid,
                    StoreEvent.zone_id == z_id
                )
            ).first()
            z_name = z_name_row[0].get("zone_name", z_id) if (z_name_row and z_name_row[0]) else z_id
            
            anomalies.append({
                "type": "DEAD_ZONE",
                "severity": "INFO",
                "message": f"Dead zone detected: '{z_name}' has received no customer visits in the last 30 minutes.",
                "suggested_action": "Verify camera feed visibility and check physical zone accessibility or stock levels.",
                "timestamp": now.isoformat() + "Z"
            })

    return anomalies
