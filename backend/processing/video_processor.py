"""
video_processor.py — Dedicated background worker for a single video stream.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import time
import asyncio
from pathlib import Path

import cv2

from processing.pipeline import TMCPipeline
from database.database import SessionLocal
from database.repositories import EventRepository
from app.api.endpoints.dashboard import manager

logger = logging.getLogger(__name__)


# Global progress tracking store
video_progress: dict[str, dict] = {}


# Minimum speed (km/h) for a vehicle to be counted as "moving"
MIN_SPEED_THRESHOLD = 2.0


class VideoProcessor:
    """
    Runs the OpenCV frame reading loop, invokes the TMC Pipeline, 
    writes to disk, saves events to PostgreSQL, and pushes WebSocket updates.
    """

    def __init__(self, stream_id: str, source: str, intersection_id: str, event_loop: asyncio.AbstractEventLoop):
        self.stream_id = stream_id
        self.source = source
        self.intersection_id = intersection_id
        self.event_loop = event_loop
        self.running = False

        # Bug #1 fix: In-memory set of track IDs already persisted for this video
        self._processed_track_ids: set[int] = set()
        
        # Ensures output directory exists
        self.output_dir = Path("data/outputs")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        # Final browser-compatible output path
        self.output_path = self.output_dir / f"{stream_id}.mp4"
        # Temporary raw output (mp4v codec, not browser-playable)
        self._raw_output_path = self.output_dir / f"{stream_id}_raw.mp4"

        # Initialize progress state
        if self.stream_id not in video_progress:
            video_progress[self.stream_id] = {
                "video_id": self.stream_id,
                "filename": Path(self.source).name if not self.source.isdigit() else "Live Stream",
                "status": "queued",
                "total_frames": 0,
                "frames_processed": 0,
                "fps": 0.0,
                "eta": 0.0,
                "error": None
            }

    def run(self) -> None:
        """Main execution loop designed to be run in a threading.Thread."""
        logger.info("VIDEO STARTED")
        logger.info(f"Starting VideoProcessor {self.stream_id} on {self.source}")
        self.running = True
        
        # Intentionally converting string '0' to int 0 for USB webcams
        src = int(self.source) if self.source.isdigit() else self.source
        
        cap = cv2.VideoCapture(src)
        if not cap.isOpened():
            logger.error(f"Failed to open source: {self.source}")
            self.running = False
            if self.stream_id in video_progress:
                video_progress[self.stream_id].update({
                    "status": "failed",
                    "error": f"Failed to open source video file: {self.source}"
                })
            return

        # Get video properties for writer
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
        
        if self.stream_id in video_progress:
            video_progress[self.stream_id].update({
                "status": "processing",
                "total_frames": total_frames,
            })
        
        # Write to temporary raw file using mp4v (always works with OpenCV)
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        out = cv2.VideoWriter(str(self._raw_output_path), fourcc, fps, (width, height))
        
        pipeline = TMCPipeline(
            self.intersection_id,
            stream_id=self.stream_id,
            frame_width=width,
            frame_height=height,
        )
        db = SessionLocal()
        repo = EventRepository(db)
        
        frame_delay = 1.0 / fps
        processing_start = time.perf_counter()
        frames_processed = 0
        
        try:
            while self.running:
                loop_start = time.perf_counter()
                
                ret, frame = cap.read()
                if not ret:
                    # If RTSP, we might want to reconnect. If MP4, it's EOF.
                    if isinstance(src, str) and src.startswith("rtsp"):
                        logger.warning(f"RTSP stream dropped, reconnecting...")
                        time.sleep(2)
                        cap.release()
                        cap = cv2.VideoCapture(src)
                        continue
                    else:
                        logger.info(f"Video EOF reached for {self.stream_id}")
                        break

                # Run ML and Logic Pipeline
                annotated_frame, events = pipeline.process_frame(frame)
                
                # Write to disk
                out.write(annotated_frame)
                
                # Handle Events
                if events:
                    enriched_events = []
                    for e in events:
                        track_id = e.get("track_id")

                        # Bug #1: Skip duplicate track IDs
                        if track_id in self._processed_track_ids:
                            logger.debug("DEDUP SKIP: track_id=%s already processed", track_id)
                            continue

                        # Bug #6: Use pipeline-calculated speed, default 0.0 (no random)
                        speed = e.get("speed")
                        if speed is None:
                            speed = 0.0

                        # Bug #4: Skip stopped/near-stationary vehicles
                        if speed < MIN_SPEED_THRESHOLD:
                            logger.debug(
                                "SPEED FILTER: track_id=%s speed=%.1f < %.1f, skipping",
                                track_id, speed, MIN_SPEED_THRESHOLD,
                            )
                            continue
                        
                        # Direction fields come from the SCATS classifier
                        # (entry_direction, exit_direction, bound_direction, movement)
                        # These are already set by the pipeline — just ensure they exist
                        if "bound_direction" not in e or e["bound_direction"] is None:
                            e["bound_direction"] = e.get("direction", "Unknown")
                        if "entry_direction" not in e or e["entry_direction"] is None:
                            e["entry_direction"] = "Unknown"
                        if "exit_direction" not in e or e["exit_direction"] is None:
                            e["exit_direction"] = "Unknown"
                        
                        # Ensure direction matches bound_direction for backward compat
                        e["direction"] = e["bound_direction"]
                        
                        # NEW: Filter by analysis mode and target direction
                        progress_info = video_progress.get(self.stream_id, {})
                        analysis_mode = progress_info.get("analysis_mode", "all")
                        target_direction = progress_info.get("target_direction")
                        
                        if analysis_mode == "single" and target_direction:
                            if e["bound_direction"].lower() != target_direction.lower():
                                logger.debug(
                                    "DIRECTION FILTER: track_id=%s bound_direction=%s != target_direction=%s, skipping",
                                    track_id, e["bound_direction"], target_direction
                                )
                                continue
                        
                        # Bug #2: Use YOLO raw label directly instead of random assignment.
                        # The pipeline already provides the raw YOLO label in 'raw_label'.
                        # Map it to the dashboard-expected vehicle_group names.
                        raw_label = e.get("raw_label", "car")
                        LABEL_TO_GROUP = {
                            "car": "car",
                            "motorcycle": "bike",
                            "bus": "bus",
                            "truck": "truck",
                        }
                        type_group = LABEL_TO_GROUP.get(raw_label, "car")

                        e["speed"] = speed
                        e["vehicle_group"] = type_group
                        enriched_events.append(e)

                        # Bug #1: Mark track_id as processed
                        self._processed_track_ids.add(track_id)

                    # 1. DB Persistence
                    if enriched_events:
                        try:
                            inserted = repo.batch_insert_events(enriched_events)
                            logger.info("DB INSERT: %d/%d events persisted", inserted, len(enriched_events))
                        except Exception as db_err:
                            logger.error("DB INSERT FAILED: %s", db_err, exc_info=True)
                    
                    # 2. WebSocket Broadcast via async bridge
                    for event in enriched_events:
                        payload = {
                            "type": "NEW_EVENT",
                            "data": event
                        }
                        # Safely inject coroutine into the main thread's asyncio loop
                        asyncio.run_coroutine_threadsafe(
                            manager.broadcast(payload),
                            self.event_loop
                        )
                
                frames_processed += 1
                elapsed = time.perf_counter() - processing_start
                current_fps = frames_processed / elapsed if elapsed > 0 else 0.0
                eta = (total_frames - frames_processed) / current_fps if current_fps > 0 and total_frames > 0 else 0.0
                
                if self.stream_id in video_progress:
                    video_progress[self.stream_id].update({
                        "frames_processed": frames_processed,
                        "fps": round(current_fps, 1),
                        "eta": round(max(0.0, eta), 1)
                    })

                # Maintain target FPS only for live camera or stream inputs
                is_file = isinstance(src, str) and src.lower().endswith(('.mp4', '.avi', '.mov', '.mkv'))
                if not is_file:
                    elapsed_loop = time.perf_counter() - loop_start
                    if elapsed_loop < frame_delay:
                        time.sleep(frame_delay - elapsed_loop)

        except Exception as e:
            logger.exception(f"Error in VideoProcessor {self.stream_id}: {e}")
            if self.stream_id in video_progress:
                video_progress[self.stream_id].update({
                    "status": "failed",
                    "error": str(e)
                })
        finally:
            self.running = False
            cap.release()
            out.release()

            # Transcode raw mp4v → browser-compatible H.264
            self._transcode_to_h264()

            db.close()

            if self.stream_id in video_progress:
                # Only set completed if not already failed
                if video_progress[self.stream_id].get("status") != "failed":
                    video_progress[self.stream_id].update({
                        "status": "completed",
                        "frames_processed": frames_processed,
                        "fps": 0.0,
                        "eta": 0.0
                    })

            logger.info(f"VideoProcessor {self.stream_id} cleanly shut down.")

    def _transcode_to_h264(self) -> None:
        """
        Transcode the raw mp4v output to browser-compatible H.264.

        Uses ffmpeg subprocess with:
        - libx264 codec (universally supported in browsers)
        - yuv420p pixel format (required for Chrome/Safari compatibility)
        - faststart moov atom (enables instant web playback without full download)
        - -preset fast (good speed/quality tradeoff)
        - -crf 23 (default quality, visually lossless for surveillance)

        Falls back gracefully if ffmpeg is not installed — renames the raw
        file as-is (won't play in browser, but file is preserved).
        """
        raw_path = self._raw_output_path
        final_path = self.output_path

        if not raw_path.exists():
            logger.warning("Raw output file not found, skipping transcode: %s", raw_path)
            return

        # Check if ffmpeg is available
        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin is None:
            logger.warning(
                "ffmpeg not found on PATH — falling back to raw mp4v file. "
                "Processed video will NOT be playable in browsers. "
                "Install ffmpeg to fix: https://ffmpeg.org/download.html"
            )
            # Rename raw file as the final output (best-effort)
            try:
                if final_path.exists():
                    final_path.unlink()
                raw_path.rename(final_path)
            except OSError as e:
                logger.error("Failed to rename raw file: %s", e)
            return

        logger.info("Transcoding to H.264: %s → %s", raw_path, final_path)
        t_start = time.perf_counter()

        try:
            cmd = [
                ffmpeg_bin,
                "-y",                      # Overwrite output without asking
                "-i", str(raw_path),       # Input: raw mp4v file
                "-vcodec", "libx264",      # H.264 codec
                "-preset", "fast",         # Encoding speed preset
                "-crf", "23",              # Quality (lower = better, 23 is default)
                "-pix_fmt", "yuv420p",     # Pixel format for browser compatibility
                "-movflags", "+faststart", # Move moov atom for web streaming
                "-an",                     # No audio track (surveillance video)
                str(final_path),
            ]

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,  # 5-minute timeout for long videos
            )

            if result.returncode != 0:
                logger.error(
                    "ffmpeg transcode failed (exit %d): %s",
                    result.returncode,
                    result.stderr[-500:] if result.stderr else "",
                )
                # Fallback: use raw file
                if not final_path.exists():
                    try:
                        raw_path.rename(final_path)
                    except OSError:
                        pass
                return

            elapsed = time.perf_counter() - t_start
            logger.info("H.264 transcode completed in %.1fs: %s", elapsed, final_path)

            # Clean up raw file
            try:
                raw_path.unlink()
            except OSError:
                pass

        except subprocess.TimeoutExpired:
            logger.error("ffmpeg transcode timed out after 300s")
            if not final_path.exists():
                try:
                    raw_path.rename(final_path)
                except OSError:
                    pass
        except Exception as e:
            logger.exception("Unexpected error during transcode: %s", e)
            if not final_path.exists():
                try:
                    raw_path.rename(final_path)
                except OSError:
                    pass

    def stop(self) -> None:
        """Signals the processing loop to terminate."""
        self.running = False
