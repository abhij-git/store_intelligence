from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
import logging

from .models import StoreEvent, POSTransaction

logger = logging.getLogger("store_intelligence.metrics")

ZONE_NAME_MAP = {
    "PURPLLE_MUM_1076_Z01": "Fragrance & Nail Unit",
    "PURPLLE_MUM_1076_Z02": "Makeup Unit",
    "PURPLLE_MUM_1076_Z03": "L'Oréal Section",
    "PURPLLE_MUM_1076_Z_BILLING_01": "Cash Counter Queue"
}

def get_visitor_session_map(db: Session, store_id: str) -> Dict[str, str]:
    """
    Groups camera-specific tracking IDs (VIS_xxxxxx) into unified customer sessions
    using chronological matching heuristics across entry, zone, and billing cameras.
    """
    sid = store_id.strip().upper()
    if sid.startswith("STORE_"):
        sid = sid.replace("STORE_", "ST")

    # Get all events for this store sorted by timestamp
    events = db.query(StoreEvent).filter(
        StoreEvent.store_id == sid
    ).order_by(StoreEvent.timestamp).all()

    visitor_starts = {}
    for event in events:
        v_id = event.visitor_id
        if not v_id:
            continue
        if v_id not in visitor_starts:
            visitor_starts[v_id] = (event.timestamp, event.event_type)

    entry_visitors = []
    zone_visitors = []
    billing_visitors = []

    for v_id, (ts, etype) in visitor_starts.items():
        if etype == "ENTRY":
            entry_visitors.append((ts, v_id))
        elif etype in ("ZONE_ENTER", "ZONE_EXIT", "ZONE_DWELL"):
            zone_visitors.append((ts, v_id))
        else:
            billing_visitors.append((ts, v_id))

    entry_visitors.sort()
    zone_visitors.sort()
    billing_visitors.sort()

    visitor_map = {}
    sessions = []

    # Initialize sessions with entry visitors
    for idx, (ts, v_id) in enumerate(entry_visitors):
        session_id = f"SESS_{idx:04d}"
        sessions.append({
            "session_id": session_id,
            "entry_ts": ts,
            "zone_ts": None,
            "billing_ts": None,
            "visitor_ids": {v_id}
        })
        visitor_map[v_id] = session_id

    # Correlate zone visitors
    for ts, v_id in zone_visitors:
        best_sess = None
        min_diff = float("inf")
        for sess in sessions:
            if sess["zone_ts"] is None and sess["entry_ts"] <= ts:
                diff = (ts - sess["entry_ts"]).total_seconds()
                if diff < min_diff and diff <= 600:  # 10 minute matching window
                    min_diff = diff
                    best_sess = sess
        if best_sess:
            best_sess["zone_ts"] = ts
            best_sess["visitor_ids"].add(v_id)
            visitor_map[v_id] = best_sess["session_id"]
        else:
            session_id = f"SESS_V_{len(visitor_map):04d}"
            sessions.append({
                "session_id": session_id,
                "entry_ts": ts,
                "zone_ts": ts,
                "billing_ts": None,
                "visitor_ids": {v_id}
            })
            visitor_map[v_id] = session_id

    # Correlate billing visitors
    for ts, v_id in billing_visitors:
        best_sess = None
        min_diff = float("inf")
        for sess in sessions:
            if sess["billing_ts"] is None and sess["entry_ts"] <= ts:
                diff = (ts - sess["entry_ts"]).total_seconds()
                if diff < min_diff and diff <= 600:  # 10 minute matching window
                    min_diff = diff
                    best_sess = sess
        if best_sess:
            best_sess["billing_ts"] = ts
            best_sess["visitor_ids"].add(v_id)
            visitor_map[v_id] = best_sess["session_id"]
        else:
            session_id = f"SESS_V_{len(visitor_map):04d}"
            sessions.append({
                "session_id": session_id,
                "entry_ts": ts,
                "zone_ts": None,
                "billing_ts": ts,
                "visitor_ids": {v_id}
            })
            visitor_map[v_id] = session_id

    return visitor_map

def get_store_metrics(db: Session, store_id: str, start_time: Optional[datetime] = None, end_time: Optional[datetime] = None) -> Dict[str, Any]:
    sid = store_id.strip().upper()
    if sid.startswith("STORE_"):
        sid = sid.replace("STORE_", "ST")

    # Reconstruct unified visitor sessions
    visitor_map = get_visitor_session_map(db, sid)

    if not start_time or not end_time:
        min_ev = db.query(func.min(StoreEvent.timestamp)).filter(StoreEvent.store_id == sid).scalar()
        max_ev = db.query(func.max(StoreEvent.timestamp)).filter(StoreEvent.store_id == sid).scalar()
        min_pos = db.query(func.min(POSTransaction.timestamp)).filter(POSTransaction.store_id == sid).scalar()
        max_pos = db.query(func.max(POSTransaction.timestamp)).filter(POSTransaction.store_id == sid).scalar()
        
        starts = [t for t in [min_ev, min_pos] if t]
        ends = [t for t in [max_ev, max_pos] if t]
        
        start_time = min(starts) - timedelta(seconds=1) if starts else datetime.min
        end_time = max(ends) + timedelta(seconds=1) if ends else datetime.max

    # Load events and transactions in current time window
    events = db.query(StoreEvent).filter(
        and_(
            StoreEvent.store_id == sid,
            StoreEvent.is_staff == False,
            StoreEvent.timestamp >= start_time,
            StoreEvent.timestamp <= end_time
        )
    ).all()

    txns = db.query(POSTransaction).filter(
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
    for t in txns:
        session_id = visitor_map.get(t.visitor_id, t.visitor_id) if t.visitor_id else None
        mapped_txns.append((session_id, t))

    # 1. Unique Visitors (Sessions that have ENTRY events in this window)
    entry_sessions = {s_id for s_id, e in mapped_events if e.event_type == "ENTRY"}
    if len(entry_sessions) == 0 and len(mapped_events) > 0:
        entry_sessions = {s_id for s_id, e in mapped_events}
    unique_visitors = len(entry_sessions)

    # 2. Conversion Rate (Stage-by-stage session intersection)
    zone_sessions = {
        s_id for s_id, e in mapped_events
        if e.event_type in ("ZONE_ENTER", "ZONE_DWELL")
        and e.zone_id is not None
        and "BILLING" not in e.zone_id.upper()
    }
    zone_visited = zone_sessions.intersection(entry_sessions)

    billing_sessions = {
        s_id for s_id, e in mapped_events 
        if e.event_type == "BILLING_QUEUE_JOIN" or (e.zone_id and "BILLING" in e.zone_id.upper())
    }
    billing_queued = billing_sessions.intersection(zone_visited)
    
    session_billing_times = {}
    for s_id, e in mapped_events:
        if e.event_type == "BILLING_QUEUE_JOIN" or (e.zone_id and "BILLING" in e.zone_id.upper()):
            session_billing_times.setdefault(s_id, []).append(e.timestamp)

    converted_sessions = set()
    for s_id, t in mapped_txns:
        txn_ts = t.timestamp
        window_start = txn_ts - timedelta(minutes=5)
        
        if s_id and s_id in billing_queued:
            converted_sessions.add(s_id)
        else:
            for active_sid in billing_queued:
                billing_times = session_billing_times.get(active_sid, [])
                for b_ts in billing_times:
                    if window_start <= b_ts <= txn_ts:
                        converted_sessions.add(active_sid)
                        break

    conversion_rate = 0.0
    if unique_visitors > 0:
        conversion_rate = len(converted_sessions) / unique_visitors

    # 3. Avg Dwell Per Zone
    entry_tracker = {}
    dwells = {z_id: [] for z_id in ZONE_NAME_MAP}

    for s_id, e in mapped_events:
        z_id = e.zone_id
        if not z_id:
            continue
        key = (s_id, z_id)
        if e.event_type == "ZONE_ENTER":
            entry_tracker[key] = e.timestamp
        elif e.event_type == "ZONE_EXIT":
            if key in entry_tracker:
                entry_time = entry_tracker.pop(key)
                duration = (e.timestamp - entry_time).total_seconds()
                dwells.setdefault(z_id, []).append(duration)
        elif e.event_type == "ZONE_DWELL":
            dwell_sec = (e.dwell_ms or 0) / 1000.0
            if dwell_sec > 0:
                dwells.setdefault(z_id, []).append(dwell_sec)

    avg_dwell_per_zone = {}
    for z_id, duration_list in dwells.items():
        if duration_list:
            avg_dwell_per_zone[z_id] = round(sum(duration_list) / len(duration_list), 1)

    # 4. Queue Depth (active right now in last 15 minutes)
    recent_limit = end_time - timedelta(minutes=15)
    recent_billing = [
        (s_id, e) for s_id, e in mapped_events 
        if e.timestamp >= recent_limit and (e.event_type in ("BILLING_QUEUE_JOIN", "BILLING_QUEUE_ABANDON") or (e.metadata_json and ("queue_completed" in str(e.metadata_json) or "queue_abandoned" in str(e.metadata_json))))
    ]

    queue_status = {}
    for s_id, e in recent_billing:
        meta = e.metadata_json or {}
        raw_type = meta.get("event_type", "")
        if raw_type in ("queue_completed", "queue_abandoned"):
            queue_status[s_id] = False
        elif e.event_type == "BILLING_QUEUE_JOIN":
            queue_status[s_id] = True
        elif e.event_type == "BILLING_QUEUE_ABANDON":
            queue_status[s_id] = False

    queue_depth = sum(1 for in_q in queue_status.values() if in_q)

    # 5. Abandonment Rate
    queue_joins = len({
        s_id for s_id, e in mapped_events 
        if e.event_type in ("BILLING_QUEUE_JOIN", "BILLING_QUEUE_ABANDON", "BILLING_QUEUE_COMPLETE", "BILLING_QUEUE_ABANDONED")
    })
    
    queue_abandons = len({
        s_id for s_id, e in mapped_events
        if e.event_type == "BILLING_QUEUE_ABANDON" or (e.metadata_json and "abandoned" in str(e.metadata_json) and "true" in str(e.metadata_json).lower())
    })

    abandonment_rate = 0.0
    if queue_joins > 0:
        abandonment_rate = queue_abandons / queue_joins

    return {
        "store_id": store_id,
        "unique_visitors": unique_visitors,
        "conversion_rate": round(conversion_rate, 4),
        "avg_dwell_per_zone": avg_dwell_per_zone,
        "queue_depth": queue_depth,
        "abandonment_rate": round(abandonment_rate, 4)
    }

def get_store_heatmap(db: Session, store_id: str, start_time: Optional[datetime] = None, end_time: Optional[datetime] = None) -> Dict[str, Any]:
    sid = store_id.strip().upper()
    if sid.startswith("STORE_"):
        sid = sid.replace("STORE_", "ST")

    # Reconstruct unified sessions
    visitor_map = get_visitor_session_map(db, sid)

    if not start_time or not end_time:
        min_max = db.query(func.min(StoreEvent.timestamp), func.max(StoreEvent.timestamp)).filter(StoreEvent.store_id == sid).first()
        if min_max and min_max[0]:
            start_time = min_max[0] - timedelta(seconds=1)
            end_time = min_max[1] + timedelta(seconds=1)
        else:
            start_time = datetime.min
            end_time = datetime.max

    events = db.query(StoreEvent).filter(
        and_(
            StoreEvent.store_id == sid,
            StoreEvent.is_staff == False,
            StoreEvent.timestamp >= start_time,
            StoreEvent.timestamp <= end_time,
            StoreEvent.event_type.in_(["ZONE_ENTER", "ZONE_EXIT", "ZONE_DWELL", "BILLING_QUEUE_JOIN", "BILLING_QUEUE_ABANDON"]),
            StoreEvent.zone_id != None,
            ~StoreEvent.zone_id.like("%ENTRY%")
        )
    ).all()

    mapped_events = []
    for e in events:
        session_id = visitor_map.get(e.visitor_id, e.visitor_id)
        mapped_events.append((session_id, e))

    sessions_count = len({s_id for s_id, e in mapped_events})
    data_confidence = sessions_count >= 20

    store_zones = {
        "PURPLLE_MUM_1076_Z_SALM": "Salm",
        "PURPLLE_MUM_1076_Z_TFS": "TFS",
        "PURPLLE_MUM_1076_Z_MINIMALIS": "Minimalist",
        "PURPLLE_MUM_1076_Z_AQUALOGI": "Aqualogica",
        "PURPLLE_MUM_1076_Z_FOXTAL": "Foxtale",
        "PURPLLE_MUM_1076_Z_JC": "JC",
        "PURPLLE_MUM_1076_Z01": "Fragrance & Nail Unit",
        "PURPLLE_MUM_1076_Z02": "Makeup Unit",
        "PURPLLE_MUM_1076_Z_MARS_NYBAE": "Mars + Nybae",
        "PURPLLE_MUM_1076_Z_MENS": "Mens Section",
        "PURPLLE_MUM_1076_Z03": "L'Oréal Section",
        "PURPLLE_MUM_1076_Z_BEAUT": "Beaut Section",
        "PURPLLE_MUM_1076_Z_ACCES": "Accessories",
        "PURPLLE_MUM_1076_Z_FAC": "Faces Canada",
        "PURPLLE_MUM_1076_Z_BILLING_01": "Cash Counter Queue"
    } if sid == "ST1076" else {
        f"{sid}_Z_ENTRY": "Entry Area",
        f"{sid}_Z_ZONE1": "Product Shelves",
        f"{sid}_Z_BILLING": "Cash Counter Queue"
    }

    entry_tracker = {}
    dwells = {z_id: [] for z_id in store_zones}
    visit_counts = {z_id: 0 for z_id in store_zones}
    zone_names = store_zones.copy()

    for s_id, e in mapped_events:
        z_id = e.zone_id
        meta = e.metadata_json or {}
        z_name = ZONE_NAME_MAP.get(z_id) or meta.get("zone_name") or e.zone_id or z_id
        zone_names[z_id] = z_name

        key = (s_id, z_id)
        if e.event_type == "ZONE_ENTER":
            entry_tracker[key] = e.timestamp
            visit_counts[z_id] = visit_counts.get(z_id, 0) + 1
        elif e.event_type == "ZONE_EXIT":
            if key in entry_tracker:
                entry_time = entry_tracker.pop(key)
                duration = (e.timestamp - entry_time).total_seconds()
                dwells.setdefault(z_id, []).append(duration)
        elif e.event_type == "ZONE_DWELL":
            dwell_sec = (e.dwell_ms or 0) / 1000.0
            if dwell_sec > 0:
                dwells.setdefault(z_id, []).append(dwell_sec)
                if z_id not in visit_counts:
                    visit_counts[z_id] = 1
        elif e.event_type in ("BILLING_QUEUE_JOIN", "BILLING_QUEUE_ABANDON"):
            visit_counts[z_id] = visit_counts.get(z_id, 0) + 1
            wait_sec = meta.get("wait_seconds") or 30.0
            dwells.setdefault(z_id, []).append(float(wait_sec))

    raw_zones = []
    max_freq = 0
    max_dwell = 0.0

    for z_id, z_name in zone_names.items():
        freq = visit_counts.get(z_id, 0)
        duration_list = dwells.get(z_id, [])
        avg_dw = round(sum(duration_list) / len(duration_list), 1) if duration_list else 0.0
        
        raw_zones.append({
            "zone_id": z_id,
            "zone_name": z_name,
            "visit_frequency": freq,
            "avg_dwell_seconds": avg_dw
        })
        
        if freq > max_freq:
            max_freq = freq
        if avg_dw > max_dwell:
            max_dwell = avg_dw

    normalized_zones = []
    for rz in raw_zones:
        freq = rz["visit_frequency"]
        avg_dw = rz["avg_dwell_seconds"]
        
        norm_freq = round((freq / max_freq) * 100, 1) if max_freq > 0 else 0.0
        norm_dwell = round((avg_dw / max_dwell) * 100, 1) if max_dwell > 0.0 else 0.0
        combined_score = round((norm_freq + norm_dwell) / 2.0, 1)
        
        normalized_zones.append({
            "zone_id": rz["zone_id"],
            "zone_name": rz["zone_name"],
            "visit_frequency": freq,
            "avg_dwell_seconds": avg_dw,
            "normalized_frequency": norm_freq,
            "normalized_dwell": norm_dwell,
            "density_score": combined_score
        })

    return {
        "store_id": store_id,
        "data_confidence": data_confidence,
        "session_count": sessions_count,
        "heatmap": normalized_zones
    }
