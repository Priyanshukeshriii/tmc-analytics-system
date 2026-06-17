/**
 * Dashboard.tsx — Main dashboard page for the TMC system.
 *
 * Shows:
 *  - Connection health status
 *  - Summary cards (vehicle counts by category)
 *  - A file upload area for running one-shot detection
 *  - The annotated frame result
 *
 * This is the initial skeleton; real-time streaming will be added later.
 */

import { useState, useEffect } from "react";
import { getHealth, detectFrame } from "../services/api";
import type { DetectionResponse, Detection } from "../types/detection";
import "./Dashboard.css";

/* ------------------------------------------------------------------ */
/* Colour mapping for vehicle labels                                   */
/* ------------------------------------------------------------------ */
const VEHICLE_COLORS: Record<string, string> = {
  car: "#00c8ff",
  motorcycle: "#00ff80",
  bus: "#ff6400",
  truck: "#b400ff",
};

export default function Dashboard() {
  const [health, setHealth] = useState<string>("checking…");
  const [detectionResult, setDetectionResult] = useState<DetectionResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  /* ---- Health check on mount ---------------------------------------- */
  useEffect(() => {
    getHealth()
      .then((res) => setHealth(res.status))
      .catch(() => setHealth("unreachable"));
  }, []);

  /* ---- File upload handler ------------------------------------------ */
  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setLoading(true);
    setError(null);
    try {
      const result = await detectFrame(file, true);
      setDetectionResult(result);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Detection failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="dashboard">
      {/* Header */}
      <header className="dashboard-header">
        <h1>
          <span className="header-icon">🚦</span>
          TMC Dashboard
        </h1>
        <span className={`health-badge ${health === "ok" ? "online" : "offline"}`}>
          {health === "ok" ? "● Online" : "● Offline"}
        </span>
      </header>

      {/* Summary cards */}
      <section className="summary-cards">
        <SummaryCard
          label="Total Detections"
          value={detectionResult?.total_detections ?? "—"}
          accent="#00c8ff"
        />
        <SummaryCard
          label="Inference Time"
          value={detectionResult ? `${detectionResult.inference_time_ms} ms` : "—"}
          accent="#ff6400"
        />
        <SummaryCard
          label="Frame ID"
          value={detectionResult?.frame_id ?? "—"}
          accent="#b400ff"
        />
      </section>

      {/* Upload area */}
      <section className="upload-section">
        <label className="upload-area" htmlFor="frame-upload">
          <input
            id="frame-upload"
            type="file"
            accept="image/jpeg,image/png"
            onChange={handleFileUpload}
            disabled={loading}
          />
          <div className="upload-label">
            {loading ? "Running detection…" : "Upload a frame (JPEG / PNG)"}
          </div>
        </label>
        {error && <p className="error-text">{error}</p>}
      </section>

      {/* Results */}
      {detectionResult && (
        <section className="results-section">
          {/* Annotated frame */}
          {detectionResult.annotated_frame_b64 && (
            <div className="annotated-frame-wrapper">
              <h2>Annotated Frame</h2>
              <img
                src={`data:image/png;base64,${detectionResult.annotated_frame_b64}`}
                alt="Annotated detection frame"
                className="annotated-frame"
              />
            </div>
          )}

          {/* Detection table */}
          <div className="detection-table-wrapper">
            <h2>Detections ({detectionResult.total_detections})</h2>
            <table className="detection-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Label</th>
                  <th>Confidence</th>
                  <th>BBox (x1, y1, x2, y2)</th>
                  <th>Size (w × h)</th>
                </tr>
              </thead>
              <tbody>
                {detectionResult.detections.map((d: Detection, i: number) => (
                  <tr key={i}>
                    <td>{i + 1}</td>
                    <td>
                      <span
                        className="label-chip"
                        style={{ backgroundColor: VEHICLE_COLORS[d.label] ?? "#888" }}
                      >
                        {d.label}
                      </span>
                    </td>
                    <td>{(d.confidence * 100).toFixed(1)}%</td>
                    <td className="mono">
                      ({d.bbox.x1}, {d.bbox.y1}, {d.bbox.x2}, {d.bbox.y2})
                    </td>
                    <td className="mono">
                      {d.bbox.width} × {d.bbox.height}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Small helper component: summary card                                */
/* ------------------------------------------------------------------ */

function SummaryCard({
  label,
  value,
  accent,
}: {
  label: string;
  value: string | number;
  accent: string;
}) {
  return (
    <div className="summary-card" style={{ borderTopColor: accent }}>
      <span className="card-value">{value}</span>
      <span className="card-label">{label}</span>
    </div>
  );
}
