# Store Intelligence API & Dashboard

A production-ready real-time store tracking pipeline and visual analytics API designed for **Apex Retail**. This system converts raw CCTV feeds into actionable retail insights (visitor traffic, heatmaps, conversion rates, and anomalies).

---

## Quick Setup (5 Commands)

Start the local stack and execute the processing pipeline in exactly 5 steps:

```bash
# 1. Start the FastAPI API and React Web Dashboard containers
docker compose up --build -d

# 2. Setup the local Python virtual environment
python3 -m venv venv

# 3. Upgrade pip and install pipeline dependencies (including YOLOv8 and PyTorch)
venv/bin/pip install --upgrade pip && venv/bin/pip install -r requirements.txt

# 4. Run the detection pipeline on Store 1 CCTV footage in simulation mode (fast)
./pipeline/run.sh --store ST1076 --simulate --url http://localhost:8000/events/ingest

# 5. Run the test suite to verify statement coverage
PYTHONPATH=. venv/bin/pytest --cov=app tests/
```

Once running, access the services:
* **Interactive Live Web Dashboard**: [http://localhost:3000](http://localhost:3000)
* **REST API Documentation (Swagger UI)**: [http://localhost:8000/docs](http://localhost:8000/docs)
* **API Health Check Status**: [http://localhost:8000/health](http://localhost:8000/health)

---

## Telemetry Pipeline Architecture

The telemetry pipeline consists of:
1. **`pipeline/detect.py`**: Employs **YOLOv8 Nano** for fast CPU person detection. Outputs coordinate logs and handles boundary lines.
2. **`pipeline/tracker.py`**: Manages single-camera bounding box trajectories using centroid matching, and cross-camera spatiotemporal Re-ID to avoid visitor double-counting.
3. **`pipeline/emit.py`**: Group events in batches of 500 and transmits them to `/events/ingest` with partial-success tolerance.

To run the object detection pipeline on the **actual CCTV video clips** instead of simulated events, omit the `--simulate` flag:
```bash
./pipeline/run.sh --store ST1076 --url http://localhost:8000/events/ingest
```

---

## Analytics Endpoints

The API is production-aware and structured for resilient performance:
* `POST /events/ingest`: Batch ingestion, idempotent via unique UUID event keys.
* `GET /stores/{id}/metrics`: Real-time key metrics (excluding staff).
* `GET /stores/{id}/funnel`: Segment analysis (`Entry -> Zone Visit -> Billing Queue -> Purchase`) tracking drop-offs.
* `GET /stores/{id}/heatmap`: Normalized visit frequencies and dwell scores ready for grid visualization.
* `GET /stores/{id}/anomalies`: Active warning alerts (`BILLING_QUEUE_SPIKE`, `CONVERSION_DROP`, `DEAD_ZONE`).
