# PROMPT: Write a pytest test file testing CentroidTracker updates and CrossCameraReID matching logic for a store intelligence computer vision tracking pipeline.
# CHANGES MADE: Adjusted centroid shapes to np.ndarray coordinate values, imported tracker classes, and verified matching spatiotemporal output explicitly.

import pytest
import numpy as np
from datetime import datetime, timedelta
from pipeline.tracker import CentroidTracker, CrossCameraReID

def test_centroid_tracker_registration():
    tracker = CentroidTracker()
    
    # 1. Update with empty detections
    bboxes = tracker.update([])
    assert len(bboxes) == 0

    # 2. Register first object
    rects = [[10, 10, 50, 50]]  # center at (30, 30)
    bboxes = tracker.update(rects)
    assert len(bboxes) == 1
    assert 0 in bboxes
    assert bboxes[0] == [10, 10, 50, 50]

    # 3. Object moves slightly
    rects_moved = [[12, 12, 52, 52]]  # center at (32, 32)
    bboxes = tracker.update(rects_moved)
    assert len(bboxes) == 1
    assert 0 in bboxes
    assert bboxes[0] == [12, 12, 52, 52]

    # 4. Object disappears
    for _ in range(35):
        bboxes = tracker.update([])
    # max_disappeared = 30, so it should deregister
    assert len(bboxes) == 0


def test_cross_camera_reid_link():
    reid = CrossCameraReID(match_time_window_sec=10.0)
    timestamp = datetime(2026, 3, 8, 12, 0, 0)
    
    # Camera 1 object exits
    exit_centroid = np.array([500, 540])
    reid.camera_to_visitor.setdefault("CAM_ENTRY_01", {})
    reid.camera_to_visitor["CAM_ENTRY_01"][1] = "VIS_123456"
    reid.record_exit("CAM_ENTRY_01", 1, exit_centroid, timestamp)
    
    # Camera 2 object enters nearby (spatiotemporal match) 3 seconds later
    entry_time = timestamp + timedelta(seconds=3)
    entry_centroid = np.array([510, 550])
    
    # Attempt Re-ID on CAM_ZONE_01 for track 10
    visitor_id = reid.get_visitor_id("CAM_ZONE_01", 10, entry_centroid, entry_time, [500, 540, 520, 560])
    
    # Should reuse Camera 1 visitor ID
    assert visitor_id == "VIS_123456"

    # Camera 2 object enters way later (outside window) -> gets new ID
    stale_time = timestamp + timedelta(seconds=30)
    stale_visitor_id = reid.get_visitor_id("CAM_ZONE_01", 20, entry_centroid, stale_time, [500, 540, 520, 560])
    assert stale_visitor_id != "VIS_123456"
    assert stale_visitor_id.startswith("VIS_")


def test_event_emitter_append_no_truncate(tmp_path):
    from pipeline.detect import EventEmitter
    output_file = str(tmp_path / "emitted_events.jsonl")
    
    # 1. First run: Emit 1 event
    emitter1 = EventEmitter(output_file)
    emitter1.emit({"event_type": "ENTRY", "visitor_id": "VIS_01", "camera_id": "cam1"})
    
    # Verify file has 1 line
    with open(output_file, "r") as f:
        lines = f.readlines()
    assert len(lines) == 1
    
    # 2. Second run (like next camera): Emit another event
    emitter2 = EventEmitter(output_file)
    emitter2.emit({"event_type": "ZONE_ENTER", "visitor_id": "VIS_01", "camera_id": "cam2"})
    
    # Verify file now has 2 lines (sequential runs append instead of truncate)
    with open(output_file, "r") as f:
        lines = f.readlines()
    assert len(lines) == 2
