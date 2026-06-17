/**
 * api.ts — Centralised API client for the TMC backend.
 *
 * Uses the browser Fetch API (no extra deps) and reads the base URL
 * from the Vite-injected environment variable VITE_API_BASE_URL.
 */

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

/**
 * Generic fetch wrapper with error handling.
 */
async function request<T>(
  path: string,
  options?: RequestInit
): Promise<T> {
  const url = `${API_BASE}${path}`;
  const response = await fetch(url, options);

  if (!response.ok) {
    const errorBody = await response.text();
    throw new Error(
      `API error ${response.status} ${response.statusText}: ${errorBody}`
    );
  }

  return response.json() as Promise<T>;
}

/* ------------------------------------------------------------------ */
/* Health                                                              */
/* ------------------------------------------------------------------ */

export async function getHealth(): Promise<{ status: string; message: string }> {
  return request("/health");
}

/* ------------------------------------------------------------------ */
/* Detection (CV)                                                      */
/* ------------------------------------------------------------------ */

import type { DetectionResponse, VehicleRecord } from "../types/detection";

/**
 * Upload an image frame and run YOLOv11 vehicle detection.
 *
 * @param file    - JPEG/PNG File or Blob
 * @param annotate - if true, the response includes a base-64 annotated frame
 */
export async function detectFrame(
  file: File | Blob,
  annotate = false
): Promise<DetectionResponse> {
  const form = new FormData();
  form.append("file", file);

  return request<DetectionResponse>(
    `/api/v1/cv/detect?annotate=${annotate}`,
    { method: "POST", body: form }
  );
}

/* ------------------------------------------------------------------ */
/* Vehicle Detection Records (CRUD)                                    */
/* ------------------------------------------------------------------ */

export async function getDetections(
  skip = 0,
  limit = 100
): Promise<VehicleRecord[]> {
  return request(`/api/v1/detections/?skip=${skip}&limit=${limit}`);
}
