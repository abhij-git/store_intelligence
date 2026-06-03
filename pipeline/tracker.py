import numpy as np
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional

class CentroidTracker:
    def __init__(self, max_disappeared: int = 30, min_distance: float = 50.0):
        self.next_object_id = 0
        self.objects: Dict[int, np.ndarray] = {}  # object_id -> centroid (x, y)
        self.bboxes: Dict[int, List[int]] = {}    # object_id -> [x1, y1, x2, y2]
        self.disappeared: Dict[int, int] = {}     # object_id -> count of frames disappeared
        self.max_disappeared = max_disappeared
        self.min_distance = min_distance

    def register(self, centroid: np.ndarray, bbox: List[int]):
        self.objects[self.next_object_id] = centroid
        self.bboxes[self.next_object_id] = bbox
        self.disappeared[self.next_object_id] = 0
        self.next_object_id += 1

    def deregister(self, object_id: int):
        del self.objects[object_id]
        del self.bboxes[object_id]
        del self.disappeared[object_id]

    def update(self, rects: List[List[int]]) -> Dict[int, List[int]]:
        """
        Updates the tracker with newly detected bounding boxes.
        rects is a list of bounding boxes: [x1, y1, x2, y2]
        Returns a dict of object_id -> bbox
        """
        if len(rects) == 0:
            for object_id in list(self.disappeared.keys()):
                self.disappeared[object_id] += 1
                if self.disappeared[object_id] > self.max_disappeared:
                    self.deregister(object_id)
            return self.bboxes

        input_centroids = np.zeros((len(rects), 2), dtype="int")
        for i, (startX, startY, endX, endY) in enumerate(rects):
            cX = int((startX + endX) / 2.0)
            cY = int((startY + endY) / 2.0)
            input_centroids[i] = (cX, cY)

        if len(self.objects) == 0:
            for i in range(0, len(input_centroids)):
                self.register(input_centroids[i], rects[i])
        else:
            object_ids = list(self.objects.keys())
            object_centroids = list(self.objects.values())

            # Compute Euclidean distances between existing centroids and new input centroids
            D = np.linalg.norm(np.array(object_centroids)[:, np.newaxis] - input_centroids, axis=2)

            rows = D.min(axis=1).argsort()
            cols = D.argmin(axis=1)[rows]

            used_rows = set()
            used_cols = set()

            for (row, col) in zip(rows, cols):
                if row in used_rows or col in used_cols:
                    continue

                if D[row, col] > self.min_distance:
                    # Too far to be the same object, register as new
                    continue

                object_id = object_ids[row]
                self.objects[object_id] = input_centroids[col]
                self.bboxes[object_id] = rects[col]
                self.disappeared[object_id] = 0

                used_rows.add(row)
                used_cols.add(col)

            unused_rows = set(range(0, D.shape[0])).difference(used_rows)
            unused_cols = set(range(0, D.shape[1])).difference(used_cols)

            # Mark missing objects as disappeared
            for row in unused_rows:
                object_id = object_ids[row]
                self.disappeared[object_id] += 1
                if self.disappeared[object_id] > self.max_disappeared:
                    self.deregister(object_id)

            # Register new objects
            for col in unused_cols:
                self.register(input_centroids[col], rects[col])

        return self.bboxes


class CrossCameraReID:
    """
    Links track IDs across multiple cameras using spatiotemporal heuristics.
    If a visitor exits camera A near the boundary and enters camera B near the overlap zone
    within a short time window, they are assigned the same visitor session token.
    """
    def __init__(self, match_time_window_sec: float = 15.0):
        # Maps camera_id -> object_id -> visitor_id (str)
        self.camera_to_visitor: Dict[str, Dict[int, str]] = {}
        # Stores recent exits: (camera_id, exit_centroid, exit_time) -> visitor_id
        self.recent_exits: List[Tuple[str, np.ndarray, datetime, str]] = []
        self.match_time_window_sec = match_time_window_sec

    def get_visitor_id(self, camera_id: str, track_id: int, centroid: np.ndarray, timestamp: datetime, bbox: List[int]) -> str:
        camera_id = camera_id.strip().upper()
        self.camera_to_visitor.setdefault(camera_id, {})
        
        # If this track already has an assigned visitor ID on this camera, reuse it
        if track_id in self.camera_to_visitor[camera_id]:
            return self.camera_to_visitor[camera_id][track_id]

        # Check for matching exit from another camera (Re-ID match)
        matched_visitor_id = self._attempt_reid_match(camera_id, centroid, timestamp)
        
        if matched_visitor_id:
            self.camera_to_visitor[camera_id][track_id] = matched_visitor_id
            return matched_visitor_id

        # Generate a new unique visitor token if no match
        new_visitor_id = f"VIS_{uuid.uuid4().hex[:6]}"
        self.camera_to_visitor[camera_id][track_id] = new_visitor_id
        return new_visitor_id

    def record_exit(self, camera_id: str, track_id: int, centroid: np.ndarray, timestamp: datetime):
        """
        Record when a track ends (exits) on a camera, to match on subsequent entries on other cameras.
        """
        camera_id = camera_id.strip().upper()
        visitor_id = self.camera_to_visitor.get(camera_id, {}).get(track_id)
        if visitor_id:
            self.recent_exits.append((camera_id, centroid, timestamp, visitor_id))
            # Clean up old exits older than our matching window
            cutoff = timestamp - timedelta(seconds=self.match_time_window_sec * 2)
            self.recent_exits = [e for e in self.recent_exits if e[2] >= cutoff]

    def _attempt_reid_match(self, current_camera: str, entry_centroid: np.ndarray, entry_time: datetime) -> Optional[str]:
        # Filter for recent exits from OTHER cameras
        valid_exits = []
        for cam_id, exit_centroid, exit_time, visitor_id in self.recent_exits:
            if cam_id == current_camera:
                continue
                
            time_diff = (entry_time - exit_time).total_seconds()
            # If the entry time is within a reasonable window after the exit time
            if 0 <= time_diff <= self.match_time_window_sec:
                # We can add spatial constraints if overlap areas are known.
                # Since zones overlap, let's compute distance
                dist = np.linalg.norm(entry_centroid - exit_centroid)
                valid_exits.append((time_diff, dist, visitor_id))

        if not valid_exits:
            return None

        # Sort by distance and then time difference
        valid_exits.sort(key=lambda x: (x[1], x[0]))
        # Match if the closest exit is within spatial bounds (e.g. 200 pixels in frame overlap)
        if valid_exits[0][1] < 200.0:
            best_match_visitor = valid_exits[0][2]
            return best_match_visitor
            
        return None
