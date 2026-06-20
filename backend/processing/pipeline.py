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
from tracker.tracker import Tracker
from tracker.bytetrack_manager import TrackerConfig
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
        self.tracker = Tracker(TrackerConfig())
        
        # 2. Load intersection layout
        self.layout_manager = IntersectionManager()

        # load configs first
        self.layout_manager.load_all()

        # retrieve config
        self.layout = self.layout_manager.get(intersection_id)
        if not self.layout:
            raise ValueError(f"Intersection {intersection_id} not found.")
            
        # 3. Initialize logic modules
        self.entry_filter = EntryFilter(self.layout.entry_zone)
        
        self.direction_classifier = DirectionClassifier(
        self.layout_manager,
        self.intersection_id
)

        self.vehicle_mapper = VehicleMapper()
        
        # 4. Supervision Annotators
        self.box_annotator = sv.BoxAnnotator(thickness=2)
        self.label_annotator = sv.LabelAnnotator(text_scale=0.5, text_thickness=1)
        self.trace_annotator = sv.TraceAnnotator(thickness=2, trace_length=30)
        
        # Cache zone polygons for drawing
        self.entry_polygon = self.polygon_to_numpy(self.layout.entry_zone)
        self.exit_polygons = {
            "straight": self.polygon_to_numpy(self.layout.straight_exit_zone),
            "left": self.polygon_to_numpy(self.layout.left_exit_zone),
            "right": self.polygon_to_numpy(self.layout.right_exit_zone)
        }

    @staticmethod
    def polygon_to_numpy(poly: Any) -> np.ndarray | None:
        """
        Converts a Polygon object or list to a numpy array of int32 coordinates.
        """
        if poly is None:
            return None
            
        logger.info(f"Detected polygon type: {type(poly).__name__}")
        
        try:
            # 1. Custom Polygon wrapper (IntersectionManager)
            if hasattr(poly, 'points'):
                coords = np.array(poly.points, dtype=np.int32)
                logger.info(f"Loaded {len(coords)} vertices from custom Polygon.")
                return coords
                
            # 2. Shapely Polygon
            if hasattr(poly, 'exterior'):
                coords = np.array(poly.exterior.coords, dtype=np.int32)
                logger.info(f"Loaded {len(coords)} vertices from Shapely Polygon.")
                return coords
                
            # 3. Legacy list-of-points or existing array
            coords = np.array(poly, dtype=np.int32)
            logger.info(f"Loaded {len(coords)} vertices from list/array.")
            return coords
        except Exception as e:
            logger.error(f"Failed to convert polygon to numpy array: {e}")
            return None

    def process_frame(self, frame: np.ndarray) -> tuple[np.ndarray, list[dict[str, Any]]]:
        """
        Executes the entire TMC pipeline on a single frame.
        
        Returns:
            annotated_frame (np.ndarray): The drawn frame.
            completed_events (list[dict]): Events ready for DB insertion.
        """
        completed_events: list[dict[str, Any]] = []
        
        # 1. Detect
        det_result = self.detector.detect(frame, annotate=False)
        
        # 2. Track
        tracking_result = self.tracker.update(det_result, frame=None, annotate=False)
        
        # 3. Filter (Entry Zone)
        filtered_result = self.entry_filter.filter(tracking_result, frame=None, annotate=False)
        
        # 4. Classify Movements
        class_summary = self.direction_classifier.classify(filtered_result, frame=None, annotate=False)
        
        # 5. Map Vehicle Groups
        for mov in class_summary.new_movements:
            raw_label = self.detector.config.class_label_map.get(mov.class_id, "unknown")
            vehicle_group = self.vehicle_mapper.map_label(raw_label)
            
            event = {
                "track_id": mov.track_id,
                "movement": mov.movement,
                "vehicle_group": vehicle_group,
                "camera_id": self.intersection_id
            }
            completed_events.append(event)
                
        # Create a subset of detections for annotation (only active vehicles)
        active_objects = filtered_result.active
        if len(active_objects) > 0:
            xyxy = np.array([obj.bbox.to_list() for obj in active_objects], dtype=np.float32)
            confidence = np.array([obj.confidence for obj in active_objects], dtype=np.float32)
            class_ids = np.array([obj.class_id for obj in active_objects], dtype=int)
            tracker_ids = np.array([obj.track_id for obj in active_objects], dtype=int)
            
            active_dets = sv.Detections(
                xyxy=xyxy,
                confidence=confidence,
                class_id=class_ids,
                tracker_id=tracker_ids
            )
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
