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

    # Reference resolution that the intersection JSON configs are authored for
    REF_WIDTH = 640
    REF_HEIGHT = 480

    def __init__(
        self,
        intersection_id: str,
        stream_id: str | None = None,
        frame_width: int = 1920,
        frame_height: int = 1080,
    ):
        self.intersection_id = intersection_id
        # stream_id is the video_id used as camera_id for DB events
        self.stream_id = stream_id or intersection_id
        self.frame_width = frame_width
        self.frame_height = frame_height
        
        # Pre-compute scale factors (config coords → actual video coords)
        self._scale_x = frame_width / self.REF_WIDTH
        self._scale_y = frame_height / self.REF_HEIGHT
        logger.info(
            "Pipeline scale factors: %.2fx × %.2fy  (%dx%d → %dx%d)",
            self._scale_x, self._scale_y,
            self.REF_WIDTH, self.REF_HEIGHT,
            frame_width, frame_height,
        )
        
        # 1. Initialize configurations & models
        self.detector = Detector(DetectorConfig(confidence_threshold=0.4))
        self.tracker = Tracker(TrackerConfig())
        
        # 2. Load intersection layout
        self.layout_manager = IntersectionManager()

        # load configs first
        self.layout_manager.load_all()

        # retrieve config
        self.layout = self.layout_manager.get(intersection_id)
        if not self.layout:
            raise ValueError(f"Intersection {intersection_id} not found.")

        # 3. Scale all zone polygons from reference resolution to actual video resolution
        # Entry zone (activation gate)
        self.layout.entry_zone = self._scale_polygon(self.layout.entry_zone)
        
        # Directional zones (N/S/E/W) — new model
        self.layout.north_zone = self._scale_polygon(self.layout.north_zone)
        self.layout.south_zone = self._scale_polygon(self.layout.south_zone)
        self.layout.east_zone = self._scale_polygon(self.layout.east_zone)
        self.layout.west_zone = self._scale_polygon(self.layout.west_zone)
        
        # Legacy zones (backward compat)
        self.layout.left_exit_zone = self._scale_polygon(self.layout.left_exit_zone)
        self.layout.right_exit_zone = self._scale_polygon(self.layout.right_exit_zone)
        self.layout.straight_exit_zone = self._scale_polygon(self.layout.straight_exit_zone)

        # Update the manager's cached config so zone queries see scaled coords
        self.layout_manager._intersections[intersection_id] = self.layout
            
        # 4. Initialize logic modules with SCALED polygons
        self.entry_filter = EntryFilter(self.layout.entry_zone)
        
        self.direction_classifier = DirectionClassifier(
            self.layout_manager,
            self.intersection_id,
            frame_width=frame_width,
            frame_height=frame_height,
        )

        self.vehicle_mapper = VehicleMapper()
        
        # 5. Supervision Annotators
        self.box_annotator = sv.BoxAnnotator(thickness=2)
        self.label_annotator = sv.LabelAnnotator(text_scale=0.5, text_thickness=1)
        self.trace_annotator = sv.TraceAnnotator(thickness=2, trace_length=30)
        
        # Cache zone polygons for drawing
        self.entry_polygon = self.polygon_to_numpy(self.layout.entry_zone)
        
        # Directional zone polygons for annotation
        self.directional_polygons = {
            "North": self.polygon_to_numpy(self.layout.north_zone),
            "South": self.polygon_to_numpy(self.layout.south_zone),
            "East": self.polygon_to_numpy(self.layout.east_zone),
            "West": self.polygon_to_numpy(self.layout.west_zone),
        }

    def _scale_polygon(self, poly) -> Any:
        """
        Scale a Polygon object's coordinates from the reference resolution
        (REF_WIDTH × REF_HEIGHT) to the actual video frame dimensions.
        Returns None if the input polygon is None.
        """
        if poly is None:
            return None

        from config.intersection_manager import Polygon as ZonePolygon
        scaled_points = poly.points.copy()
        scaled_points[:, 0] = scaled_points[:, 0] * self._scale_x
        scaled_points[:, 1] = scaled_points[:, 1] * self._scale_y
        logger.info(
            "Scaled polygon: %s → %s",
            poly.points.tolist(),
            scaled_points.tolist(),
        )
        return ZonePolygon(points=scaled_points)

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
        
        # 4. Classify Movements (Entry/Exit Direction Model)
        class_summary = self.direction_classifier.classify(
            filtered_result,
            frame=None,
            annotate=False
        )
        # DEBUG LOGS
        logger.warning("=" * 60)
        logger.warning(f"ACTIVE OBJECTS: {len(filtered_result.active)}")
        logger.warning(f"NEW MOVEMENTS: {len(class_summary.new_movements)}")
                
        # 5. Map Vehicle Groups and create events
        for mov in class_summary.new_movements:

            logger.warning(
                f"MOVEMENT DETECTED -> "
                f"track_id={mov.track_id}, "
                f"entry={mov.entry_direction}, "
                f"exit={mov.exit_direction}, "
                f"movement={mov.bound_direction} {mov.movement}"
            )

            raw_label = self.detector.config.class_label_map.get(
                mov.class_id,
                "unknown"
            )

            vehicle_group = self.vehicle_mapper.get_group(raw_label)

            event = {
                "track_id": mov.track_id,
                "movement": mov.movement,
                "entry_direction": mov.entry_direction,
                "exit_direction": mov.exit_direction,
                "bound_direction": mov.bound_direction,
                "direction": mov.bound_direction,
                "vehicle_group": vehicle_group,
                "raw_label": raw_label,  # Bug #2: Pass raw YOLO label for accurate classification
                "camera_id": self.stream_id,
                "speed": mov.speed,
                "frame_number": class_summary.frame_id,  # Bug #5: Frame position for timeline
            }

            logger.warning(f"EVENT CREATED: {event}")

            completed_events.append(event)

        logger.warning(
            f"EVENTS RETURNED TO VIDEO PROCESSOR: {len(completed_events)}"
        )
        logger.warning("=" * 60)
                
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
            
        # 6. Annotate
        annotated_frame = self._annotate(frame.copy(), active_dets)
        
        return annotated_frame, completed_events

    def _annotate(self, frame: np.ndarray, detections: sv.Detections) -> np.ndarray:
        """Draws tracking boxes, traces, and ROI polygons."""
        # Draw entry zone
        if self.entry_polygon is not None and len(self.entry_polygon) > 0:
            cv2.polylines(frame, [self.entry_polygon], isClosed=True, color=(0, 255, 255), thickness=2)
            cv2.putText(frame, "Entry", tuple(self.entry_polygon[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        
        # Draw directional zones (N/S/E/W)
        zone_colors = {
            "North": (255, 200, 0),     # Cyan-ish
            "South": (0, 200, 255),     # Orange-ish
            "East": (255, 0, 255),      # Magenta
            "West": (0, 255, 255),      # Yellow
        }
        for direction, poly in self.directional_polygons.items():
            if poly is not None and len(poly) > 0:
                color = zone_colors[direction]
                cv2.polylines(frame, [poly], isClosed=True, color=color, thickness=2)
                cx, cy = int(poly[:, 0].mean()), int(poly[:, 1].mean())
                cv2.putText(frame, f"{direction}", (cx - 20, cy), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

        if len(detections) > 0:
            labels = []
            for i in range(len(detections)):
                tracker_id = detections.tracker_id[i]
                class_id = detections.class_id[i]
                raw_label = self.detector.config.class_label_map.get(int(class_id), "unknown")
                
                # Show movement if classified
                decision = self.direction_classifier.get_decision(tracker_id)
                if decision:
                    labels.append(f"#{tracker_id} {decision.bound_direction} {decision.movement}")
                else:
                    labels.append(f"#{tracker_id} {raw_label}")
                
            frame = self.trace_annotator.annotate(scene=frame, detections=detections)
            frame = self.box_annotator.annotate(scene=frame, detections=detections)
            frame = self.label_annotator.annotate(scene=frame, detections=detections, labels=labels)
            
        return frame
