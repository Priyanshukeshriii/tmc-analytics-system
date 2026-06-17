"""
pipeline.py — Core ML and logic orchestration for the TMC system.
"""

from __future__ import annotations

import logging
from typing import Any

import cv2
import numpy as np
import supervision as sv

from detector.detector import Detector
from detector.config import DetectorConfig
from tracker.bytetrack_manager import ByteTrackManager, TrackerConfig
from config.intersection_manager import IntersectionManager
from counter.entry_filter import EntryFilter
from counter.direction_classifier import DirectionClassifier
from classification.vehicle_mapper import VehicleMapper

logger = logging.getLogger(__name__)


class TMCPipeline:
    """
    Connects YOLO, ByteTrack, Entry Filter, Direction Classifier, 
    and Vehicle Mapper into a single cohesive frame processor.
    """

    def __init__(self, intersection_id: str):
        self.intersection_id = intersection_id
        
        # 1. Initialize configurations & models
        self.detector = Detector(DetectorConfig(confidence_threshold=0.3))
        self.tracker = ByteTrackManager(TrackerConfig())
        
        # 2. Load intersection layout
        self.layout_manager = IntersectionManager()
        self.layout = self.layout_manager.get_intersection(intersection_id)
        if not self.layout:
            raise ValueError(f"Intersection {intersection_id} not found.")
            
        # 3. Initialize logic modules
        self.entry_filter = EntryFilter(self.layout.entry_zone)
        
        exit_zones = {
            "straight": self.layout.straight_exit_zone,
            "left": self.layout.left_exit_zone,
            "right": self.layout.right_exit_zone
        }
        self.direction_classifier = DirectionClassifier(exit_zones)
        self.vehicle_mapper = VehicleMapper()
        
        # 4. Supervision Annotators
        self.box_annotator = sv.BoxAnnotator(thickness=2)
        self.label_annotator = sv.LabelAnnotator(text_scale=0.5, text_thickness=1)
        self.trace_annotator = sv.TraceAnnotator(thickness=2, trace_length=30)
        
        # Cache zone polygons for drawing
        self.entry_polygon = np.array(self.layout.entry_zone, dtype=np.int32) if self.layout.entry_zone else None
        self.exit_polygons = {
            "straight": np.array(self.layout.straight_exit_zone, dtype=np.int32) if self.layout.straight_exit_zone else None,
            "left": np.array(self.layout.left_exit_zone, dtype=np.int32) if self.layout.left_exit_zone else None,
            "right": np.array(self.layout.right_exit_zone, dtype=np.int32) if self.layout.right_exit_zone else None
        }

    def process_frame(self, frame: np.ndarray) -> tuple[np.ndarray, list[dict[str, Any]]]:
        """
        Executes the entire TMC pipeline on a single frame.
        
        Returns:
            annotated_frame (np.ndarray): The drawn frame.
            completed_events (list[dict]): Events ready for DB insertion.
        """
        completed_events: list[dict[str, Any]] = []
        
        # 1. Detect
        # We skip detector's native annotation in favour of supervision
        det_result = self.detector.detect(frame, annotate=False)
        
        if not det_result.detections:
            return self._annotate(frame.copy(), sv.Detections.empty()), []
            
        # Extract numpy arrays for supervision
        xyxy = np.array([d.bbox.to_list() for d in det_result.detections])
        confidence = np.array([d.confidence for d in det_result.detections])
        class_ids = np.array([d.class_id for d in det_result.detections])
        
        sv_dets = self.tracker.to_sv_detections(xyxy, confidence, class_ids)
        
        # 2. Track
        tracked_dets = self.tracker.update(sv_dets)
        
        if len(tracked_dets) == 0:
            return self._annotate(frame.copy(), tracked_dets), []

        # 3. Filter & Classify
        # Filter detections to only those with tracker_ids
        # Supervision Detections is an array-like object
        
        valid_indices = []
        
        for i, (xyxy_box, mask, conf, class_id, tracker_id, data) in enumerate(tracked_dets):
            if tracker_id is None:
                continue
                
            # Get bottom-center point of bounding box for logic
            x1, y1, x2, y2 = xyxy_box
            cx = int((x1 + x2) / 2)
            cy = int(y2)
            pt = (cx, cy)
            
            # 3a. Entry Filter
            self.entry_filter.update(tracker_id, pt)
            if not self.entry_filter.is_active(tracker_id):
                continue
                
            valid_indices.append(i)
                
            # 3b. Direction Classification
            movement = self.direction_classifier.update(tracker_id, pt)
            if movement:
                # 3c. Vehicle Mapping
                raw_label = self.detector.config.class_label_map.get(int(class_id), "unknown")
                vehicle_group = self.vehicle_mapper.map_label(raw_label)
                
                event = {
                    "track_id": int(tracker_id),
                    "movement": movement,
                    "vehicle_group": vehicle_group,
                    "camera_id": self.intersection_id
                }
                completed_events.append(event)
                
        # Create a subset of detections for annotation (only active vehicles)
        if valid_indices:
            active_dets = tracked_dets[valid_indices]
        else:
            active_dets = sv.Detections.empty()
            
        # 4. Annotate
        annotated_frame = self._annotate(frame.copy(), active_dets)
        
        return annotated_frame, completed_events

    def _annotate(self, frame: np.ndarray, detections: sv.Detections) -> np.ndarray:
        """Draws tracking boxes, traces, and ROI polygons."""
        # Draw ROIs
        if self.entry_polygon is not None and len(self.entry_polygon) > 0:
            cv2.polylines(frame, [self.entry_polygon], isClosed=True, color=(0, 255, 255), thickness=2)
            cv2.putText(frame, "Entry", tuple(self.entry_polygon[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
            
        colors = {"straight": (255, 0, 0), "left": (0, 0, 255), "right": (0, 255, 0)}
        for m, poly in self.exit_polygons.items():
            if poly is not None and len(poly) > 0:
                cv2.polylines(frame, [poly], isClosed=True, color=colors[m], thickness=2)
                cv2.putText(frame, f"Exit {m.title()}", tuple(poly[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.7, colors[m], 2)

        if len(detections) > 0:
            labels = []
            for i in range(len(detections)):
                tracker_id = detections.tracker_id[i]
                class_id = detections.class_id[i]
                raw_label = self.detector.config.class_label_map.get(int(class_id), "unknown")
                labels.append(f"#{tracker_id} {raw_label}")
                
            frame = self.trace_annotator.annotate(scene=frame, detections=detections)
            frame = self.box_annotator.annotate(scene=frame, detections=detections)
            frame = self.label_annotator.annotate(scene=frame, detections=detections, labels=labels)
            
        return frame
