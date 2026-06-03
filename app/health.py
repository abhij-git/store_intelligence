from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import datetime
from typing import Dict, Any
import logging

from .models import StoreEvent

logger = logging.getLogger("store_intelligence.health")

def get_system_health(db: Session) -> Dict[str, Any]:
    """
    Computes system health.
    - Check database connectivity
    - Finds last event timestamp per store
    - Flags STALE_FEED warning if the time lag is greater than 10 minutes (600 seconds)
    """
    health_status = "OK"
    warnings = []
    store_feeds = {}
    # 1. Database Connectivity Check
    from sqlalchemy import text
    try:
        db.execute(text("SELECT 1")).scalar()
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return {
            "status": "UNHEALTHY",
            "database": "DISCONNECTED",
            "error": str(e)
        }

    # 2. Get last event timestamp per store
    try:
        store_lasts = db.query(
            StoreEvent.store_id,
            func.max(StoreEvent.timestamp)
        ).group_by(StoreEvent.store_id).all()

        now = datetime.utcnow() # Current system clock to measure real-time feed freshness

        for store_id, last_ts in store_lasts:
            if not last_ts:
                continue
                
            # Calculate lag in seconds
            lag_seconds = (now - last_ts).total_seconds()
            is_stale = lag_seconds > 600 # 10 minutes threshold
            
            store_feeds[store_id] = {
                "last_event_timestamp": last_ts.isoformat() + "Z",
                "lag_seconds": round(lag_seconds, 1),
                "status": "STALE" if is_stale else "ACTIVE"
            }
            
            if is_stale:
                warnings.append({
                    "type": "STALE_FEED",
                    "store_id": store_id,
                    "message": f"Feed lag of {round(lag_seconds / 60, 1)} minutes detected on store {store_id}. Exceeds 10-minute threshold."
                })
                health_status = "DEGRADED"

    except Exception as e:
        logger.error(f"Error querying last event timestamps: {e}")
        warnings.append({
            "type": "QUERY_ERROR",
            "message": f"Failed to check store feed status: {str(e)}"
        })
        health_status = "DEGRADED"

    return {
        "status": health_status,
        "database": "CONNECTED",
        "store_feeds": store_feeds,
        "warnings": warnings,
        "checked_at": now.isoformat() + "Z"
    }
