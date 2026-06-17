/**
 * TypeScript type definitions for the TMC detection API responses.
 */

export interface BBox {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  width: number;
  height: number;
  center_x: number;
  center_y: number;
}

export interface Detection {
  label: string;
  class_id: number;
  confidence: number;
  bbox: BBox;
}

export interface DetectionResponse {
  frame_id: number;
  inference_time_ms: number;
  total_detections: number;
  detections: Detection[];
  annotated_frame_b64: string | null;
}

/** Vehicle type categories matched to the backend enum */
export type VehicleType = "car" | "truck" | "bus" | "motorcycle";

/** Movement directions matched to the backend enum */
export type MovementDirection = "left" | "right" | "straight" | "u_turn";

export interface VehicleRecord {
  id: number;
  tracking_id: string;
  vehicle_type: VehicleType;
  movement_direction: MovementDirection;
  entry_zone: string;
  exit_zone: string;
  timestamp: string;
}

/** Aggregate counts used by the dashboard summary cards */
export interface CountSummary {
  total: number;
  byCategoryCount: Record<VehicleType, number>;
  byDirectionCount: Record<MovementDirection, number>;
}
