"""
diagnose_classifier.py — Run a quick diagnostic on a video to see exactly
why DirectionClassifier produces zero movements.

Usage:
    cd backend
    python diagnose_classifier.py <path_to_video>
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cv2
import logging

logging.basicConfig(level=logging.WARNING, format="%(name)s | %(message)s")
logger = logging.getLogger("DIAG")

from processing.pipeline import TMCPipeline
from config.intersection_manager import point_in_polygon

def diagnose(video_path: str):
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"ERROR: Cannot open video: {video_path}")
        return

    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    print(f"Video: {w}x{h} @ {fps:.1f}fps, {total} frames")

    # Initialize pipeline
    pipeline = TMCPipeline("sample_intersection", stream_id="diag_test", frame_width=w, frame_height=h)

    # Print scaled zone coordinates
    layout = pipeline.layout
    print("\n=== SCALED ZONE COORDINATES (at {}x{}) ===".format(w, h))
    for zone_name in ["entry_zone", "north_zone", "south_zone", "east_zone", "west_zone"]:
        poly = getattr(layout, zone_name, None)
        if poly is not None:
            pts = poly.points.tolist()
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            print(f"  {zone_name}: x=[{min(xs):.0f}-{max(xs):.0f}], y=[{min(ys):.0f}-{max(ys):.0f}]")
        else:
            print(f"  {zone_name}: NOT DEFINED")

    # Process frames and collect diagnostic data
    frame_count = 0
    max_frames = min(total, 500)
    
    movements_found = []
    all_centroids_x = []
    all_centroids_y = []

    print(f"\nProcessing {max_frames} frames...")
    
    while frame_count < max_frames:
        ret, frame = cap.read()
        if not ret:
            break
        
        # Run full pipeline (detection + tracking + entry filter + classifier)
        annotated, events = pipeline.process_frame(frame)
        
        if events:
            movements_found.extend(events)
            for e in events:
                print(f"  Frame {frame_count}: MOVEMENT -> track={e['track_id']} "
                      f"{e.get('entry_direction','?')}->{e.get('exit_direction','?')} "
                      f"= {e.get('bound_direction','?')} {e.get('movement','?')}")
        
        frame_count += 1
        if frame_count % 100 == 0:
            classifier = pipeline.direction_classifier
            entries = len(classifier._entry_directions)
            decisions = len(classifier._decisions)
            print(f"  ... processed {frame_count}/{max_frames} frames "
                  f"(entries={entries}, decisions={decisions}, events_so_far={len(movements_found)})")

    cap.release()

    # Final stats from classifier
    classifier = pipeline.direction_classifier

    # Print diagnostic summary
    print("\n" + "=" * 70)
    print("DIAGNOSTIC SUMMARY")
    print("=" * 70)
    print(f"Frames processed: {frame_count}")
    print(f"Entry directions detected: {len(classifier._entry_directions)}")
    print(f"Decisions made (exit detected): {len(classifier._decisions)}")
    print(f"Total movement events: {len(movements_found)}")
    
    if movements_found:
        print(f"\n>>> SUCCESS: {len(movements_found)} movements detected!")
        # Summarize by movement type
        from collections import Counter
        movement_types = Counter()
        for e in movements_found:
            label = f"{e.get('bound_direction', '?')} {e.get('movement', '?')}"
            movement_types[label] += 1
        print("\nMovement breakdown:")
        for label, count in movement_types.most_common():
            print(f"  {label}: {count}")
    else:
        print(f"\n>>> DIAGNOSIS: ZERO movements produced!")
        print(">>> The classifier still cannot detect exits.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        upload_dir = "data/uploads"
        if os.path.exists(upload_dir):
            videos = [f for f in os.listdir(upload_dir) if f.endswith(('.mp4', '.avi', '.mov'))]
            if videos:
                video_path = os.path.join(upload_dir, videos[0])
                print(f"Auto-detected video: {video_path}")
                diagnose(video_path)
            else:
                print("No videos found in data/uploads/. Pass a video path as argument.")
        else:
            print("Usage: python diagnose_classifier.py <path_to_video>")
    else:
        diagnose(sys.argv[1])
