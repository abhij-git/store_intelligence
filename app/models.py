from sqlalchemy import Column, String, Integer, Float, Boolean, DateTime, JSON
from datetime import datetime
from typing import Optional, Dict, Any
from pydantic import BaseModel, model_validator, Field
import uuid

from .database import Base

# ==========================================
# SQLAlchemy DB Models
# ==========================================

class StoreEvent(Base):
    __tablename__ = "store_events"

    event_id = Column(String, primary_key=True, index=True)  # UUID-v4, ensures idempotency
    store_id = Column(String, index=True, nullable=False)
    camera_id = Column(String, nullable=True)
    visitor_id = Column(String, index=True, nullable=False)  # Maps to visitor_id / id_token / track_id
    event_type = Column(String, index=True, nullable=False)  # ENTRY, EXIT, ZONE_ENTER, etc.
    timestamp = Column(DateTime, index=True, nullable=False)
    zone_id = Column(String, index=True, nullable=True)
    dwell_ms = Column(Integer, nullable=True, default=0)
    is_staff = Column(Boolean, nullable=False, default=False)
    confidence = Column(Float, nullable=True, default=1.0)
    metadata_json = Column(JSON, nullable=True)  # Store additional metadata (queue_depth, age, gender, etc.)

class POSTransaction(Base):
    __tablename__ = "pos_transactions"

    order_id = Column(String, primary_key=True, index=True)
    order_date = Column(String, nullable=False)
    order_time = Column(String, nullable=False)
    timestamp = Column(DateTime, index=True, nullable=False)  # Parsed combined datetime
    store_id = Column(String, index=True, nullable=False)
    product_id = Column(String, nullable=True)
    brand_name = Column(String, nullable=True)
    total_amount = Column(Float, nullable=False)
    visitor_id = Column(String, index=True, nullable=True)  # Optional visitor session correlation (optimisation for live telemetry)


# ==========================================
# Pydantic Schemas
# ==========================================

class StoreEventSchema(BaseModel):
    event_id: Optional[str] = None
    store_id: Optional[str] = None
    camera_id: Optional[str] = None
    visitor_id: Optional[str] = None
    event_type: str
    timestamp: Optional[datetime] = None
    zone_id: Optional[str] = None
    dwell_ms: Optional[int] = 0
    is_staff: Optional[bool] = False
    confidence: Optional[float] = 1.0
    metadata: Optional[Dict[str, Any]] = None

    @model_validator(mode="before")
    @classmethod
    def normalize_fields(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
            
        # Copy to avoid mutating original dictionary in-place unexpectedly
        normalized = data.copy()

        # 1. Normalize store_id
        if "store_code" in normalized and not normalized.get("store_id"):
            normalized["store_id"] = normalized["store_code"]
        # Standardize store names like "store_1076" -> "ST1076" if needed, but keeping original for safety.
        # Let's clean store strings (e.g., store_1076 vs ST1076)
        if normalized.get("store_id"):
            sid = normalized["store_id"].strip().upper()
            if sid.startswith("STORE_"):
                sid = sid.replace("STORE_", "ST")
            normalized["store_id"] = sid

        # 2. Normalize visitor_id (can be id_token or track_id)
        if "id_token" in normalized and not normalized.get("visitor_id"):
            normalized["visitor_id"] = str(normalized["id_token"])
        elif "track_id" in normalized and not normalized.get("visitor_id"):
            normalized["visitor_id"] = f"VIS_{normalized['track_id']}"

        # 3. Normalize timestamp (can be event_timestamp, event_time, queue_join_ts, or queue_exit_ts)
        if "event_timestamp" in normalized and not normalized.get("timestamp"):
            normalized["timestamp"] = normalized["event_timestamp"]
        elif "event_time" in normalized and not normalized.get("timestamp"):
            normalized["timestamp"] = normalized["event_time"]
        elif "queue_join_ts" in normalized and not normalized.get("timestamp"):
            normalized["timestamp"] = normalized["queue_join_ts"]
        elif "queue_exit_ts" in normalized and not normalized.get("timestamp"):
            normalized["timestamp"] = normalized["queue_exit_ts"]
            
        # 4. Generate event_id if missing
        if not normalized.get("event_id"):
            normalized["event_id"] = str(uuid.uuid4())

        # 5. Normalize event_type to UPPERCASE and standardize values
        etype = normalized.get("event_type", "").upper()
        if etype == "ENTRY":
            normalized["event_type"] = "ENTRY"
        elif etype == "EXIT":
            normalized["event_type"] = "EXIT"
        elif etype in ("ZONE_ENTERED", "ZONE_ENTER"):
            normalized["event_type"] = "ZONE_ENTER"
        elif etype in ("ZONE_EXITED", "ZONE_EXIT"):
            normalized["event_type"] = "ZONE_EXIT"
        elif etype == "ZONE_DWELL":
            normalized["event_type"] = "ZONE_DWELL"
        elif etype in ("QUEUE_JOIN", "BILLING_QUEUE_JOIN"):
            normalized["event_type"] = "BILLING_QUEUE_JOIN"
        elif etype in ("QUEUE_ABANDONED", "BILLING_QUEUE_ABANDON"):
            normalized["event_type"] = "BILLING_QUEUE_ABANDON"
        elif etype in ("QUEUE_COMPLETED", "BILLING_QUEUE_COMPLETE"):
            # A queue completed means they joined and left. We can treat this as BILLING_QUEUE_JOIN in event stream!
            # Or record it so we can calculate queue depth.
            normalized["event_type"] = "BILLING_QUEUE_JOIN"
        elif etype == "REENTRY":
            normalized["event_type"] = "REENTRY"
            
        # 6. Build metadata from extra fields
        meta = normalized.get("metadata") or {}
        
        # Normalize zone name based on floor plan
        z_id = normalized.get("zone_id")
        if z_id:
            zone_map = {
                "PURPLLE_MUM_1076_Z01": "Fragrance & Nail Unit",
                "PURPLLE_MUM_1076_Z02": "Makeup Unit",
                "PURPLLE_MUM_1076_Z03": "L'Oréal Section",
                "PURPLLE_MUM_1076_Z_BILLING_01": "Cash Counter Queue"
            }
            if z_id in zone_map:
                meta["zone_name"] = zone_map[z_id]

        # Incorporate fields not in standard schema into metadata
        standard_fields = {
            "event_id", "store_id", "camera_id", "visitor_id", "event_type",
            "timestamp", "zone_id", "dwell_ms", "is_staff", "confidence", "metadata"
        }
        for k, v in normalized.items():
            if k not in standard_fields:
                meta[k] = v
        normalized["metadata"] = meta

        return normalized
