export interface VideoMetadata {
  video_id: string;
  filename: string;
  total_frames: number;
  duration: number;
  fps: number;
  width: number;
  height: number;
  analysis_mode?: string;
  target_direction?: string | null;
}

export interface VideoProgress {
  video_id: string;
  filename: string;
  status: "uploaded" | "queued" | "processing" | "completed" | "failed";
  total_frames: number;
  frames_processed: number;
  fps: number;
  eta: number;
  error: string | null;
}

export interface VehicleCounts {
  total: number;
  car: number;
  bike: number;
  truck: number;
  bus: number;
  auto_rickshaw: number;
}

export interface DirectionData {
  direction: string;
  count: number;
  percentage: number;
}

export interface MovementData {
  movement: string;       // "Southbound Left", "Northbound Straight", etc.
  count: number;
  percentage: number;
}

export interface SpeedAnalysis {
  average_speed: number;
  max_speed: number;
  min_speed: number;
}

export interface TimelineDataPoint {
  time: string;
  count: number;
}

export interface HeatmapPoint {
  x: number;
  y: number;
  value: number;
}

export interface SummaryReport {
  total_vehicles: number;
  peak_traffic_time: string;
  average_speed: number;
  most_common_movement: string;
  congestion_level: string;
}

export interface VideoAnalytics {
  video_id: string;
  analysis_mode?: string;
  target_direction?: string | null;
  vehicle_counts: VehicleCounts;
  direction_analysis: DirectionData[];
  movement_analysis: MovementData[];
  speed_analysis: SpeedAnalysis;
  timeline: TimelineDataPoint[];
  heatmap: HeatmapPoint[];
  summary: SummaryReport;
}
