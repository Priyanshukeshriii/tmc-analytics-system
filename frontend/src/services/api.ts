import axios from 'axios';
import type { VideoMetadata, VideoProgress, VideoAnalytics } from '../types/dashboard';
import type { DetectionResponse, VehicleRecord } from '../types/detection';

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

// Central Axios instance
export const api = axios.create({
  baseURL: API_BASE,
  headers: {
    'Content-Type': 'application/json',
  },
});

/* ------------------------------------------------------------------ */
/* Video Upload & Analysis Endpoints                                  */
/* ------------------------------------------------------------------ */

export const uploadVideo = async (
  file: File,
  analysisMode: string = "all",
  targetDirection: string = "",
  onUploadProgress?: (progressEvent: any) => void
): Promise<VideoMetadata> => {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('analysis_mode', analysisMode);
  if (analysisMode === "single" && targetDirection) {
    formData.append('target_direction', targetDirection);
  }

  const response = await api.post<VideoMetadata>('/api/v1/videos/upload', formData, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
    onUploadProgress,
  });
  return response.data;
};

export const startAnalysis = async (videoId: string): Promise<{ message: string; video_id: string }> => {
  const response = await api.post(`/api/v1/videos/${videoId}/start`);
  return response.data;
};

export const getAnalysisProgress = async (videoId: string): Promise<VideoProgress> => {
  const response = await api.get<VideoProgress>(`/api/v1/videos/${videoId}/progress`);
  return response.data;
};

export const getVideoAnalytics = async (videoId: string): Promise<VideoAnalytics> => {
  const response = await api.get<VideoAnalytics>(`/api/v1/videos/${videoId}/analytics`);
  return response.data;
};

export const getProcessedVideoUrl = (videoId: string): string => {
  return `${API_BASE}/api/v1/streams/${videoId}/video`;
};

export const getOriginalVideoUrl = (videoId: string): string => {
  return `${API_BASE}/api/v1/streams/${videoId}/original`;
};

export const getExportUrl = (format: 'csv' | 'excel' | 'pdf', videoId?: string): string => {
  const query = videoId ? `?camera_id=${videoId}` : '';
  return `${API_BASE}/api/v1/reports/${format}${query}`;
};

/* ------------------------------------------------------------------ */
/* Backward Compatible Fetch Implementations                          */
/* ------------------------------------------------------------------ */

export async function getHealth(): Promise<{ status: string; message: string }> {
  const response = await api.get<{ status: string; message: string }>("/health");
  return response.data;
}

export async function detectFrame(
  file: File | Blob,
  annotate = false
): Promise<DetectionResponse> {
  const form = new FormData();
  form.append("file", file);

  const response = await api.post<DetectionResponse>(
    `/api/v1/cv/detect?annotate=${annotate}`,
    form,
    {
      headers: {
        'Content-Type': 'multipart/form-data',
      }
    }
  );
  return response.data;
}

export async function getDetections(
  skip = 0,
  limit = 100
): Promise<VehicleRecord[]> {
  const response = await api.get<VehicleRecord[]>(`/api/v1/detections/?skip=${skip}&limit=${limit}`);
  return response.data;
}
