# Architecture Design Document - Store Intelligence System

This document outlines the architecture, data flows, and design decisions for the Store Intelligence API and Live Dashboard built for **Apex Retail**.

---

## 1. Architectural Overview

The system is designed as a decoupled, real-time analytics pipeline consisting of four major stages:

```
[ CCTV Clips ] 
     │
     ▼
[ pipeline/detect.py ] ──(Centroid Tracking & Re-ID)──► [ pipeline/emit.py ]
                                                              │ (REST Ingestion)
                                                              ▼
                                                     [ app/main.py ]
                                                              │ (SQLite WAL DB)
                                                              ▼
                                                   [ dashboard/App.jsx ]
```

1. **Detection Layer (`/pipeline`)**:
   - **YOLOv8** processes CCTV feeds, downscaled to 640x360 and skipping 15 frames per step for fast CPU performance. Bounding boxes are filtered for the `person` class (COCO index 0).
   - **CentroidTracker** manages frame-to-frame association within a single camera.
   - **CrossCameraReID** resolves camera overlap zones and coordinates spatiotemporal correlation: if a track ends on the Entry camera, its visitor session token (`visitor_id`) is cached. If a new track begins nearby on the Zone camera within 15 seconds, the token is reused, eliminating double-counts.

2. **Ingestion & DB Engine (`/app`)**:
   - **FastAPI** handles high-throughput ingest.
   - **SQLite** operates in **Write-Ahead Logging (WAL)** mode. WAL mode enables concurrent reads while writes are ongoing, avoiding SQLite lock limitations and ensuring fast sub-second dashboard updates.
   - Ingestion payload validates batches of up to 500 events. If any event is malformed, it stores valid events and flags index-specific failures, returning an HTTP 207 Multi-Status.

3. **Analytics Engine**:
   - Computes unique visitors, conversion rate, queue depths, zone heatmaps, and operational anomalies on-the-fly.
   - **POS Transaction Correlation**: Joined on a 5-minute time window. Any visitor in the billing queue within the 5 minutes before a POS purchase timestamp counts as a converted customer.

4. **Web Dashboard (`/dashboard`)**:
   - Built on React/Vite.
   - Polling triggers requests to API analytics endpoints every 3 seconds, visualizing metrics, conversion funnels, and alert notifications.

---

## 2. AI-Assisted Decisions

During design, LLMs shaped several key architectural implementations:

### Decision 1: Spatiotemporal Cross-Camera Re-ID vs. Neural Re-ID (OSNet)
* **What AI Suggested**: Use a pre-trained OSNet model from PyTorch `torchreid` to extract feature embeddings from person crops, storing them in a vector registry to match tracks across cameras.
* **My Rationale & Override**: I overrode the AI's suggestion. Running deep-learning feature extraction on hundreds of crops frame-by-frame on a local Mac CPU is extremely resource-intensive and would cause massive lag. Instead, I implemented a rule-based spatiotemporal link in `CrossCameraReID`. By utilizing boundary coordinates and entry-exit time offsets, we matched sessions with 0% deep-learning overhead.

### Decision 2: Ingest Invalidation Middleware vs. Global Exception Handling
* **What AI Suggested**: Implement database session connection checks inside every route handler function.
* **My Rationale & Override**: I overrode this in favor of a centralized ASGI middleware handler in `app/main.py`. This catches `OperationalError` or `DBAPIError` globally and translates them into a clean 503 response. It decouples error-handling logic from business logic.

### Decision 3: SQLite WAL Mode for High-Concurrence Writes
* **What AI Suggested**: Set up PostgreSQL to handle concurrent dashboard reads while the pipeline is emitting hundreds of events.
* **My Rationale & Override**: I modified the database connection setup to enable SQLite's WAL mode. This keeps the stack lightweight and simple (requires no DB service configurations) while providing single-writer, multi-reader concurrency.
