"""
diagnose_zones.py — Quick zone geometry test (no GPU/YOLO needed).
Tests if vehicle centroids from a video actually fall inside the zones.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cv2
import numpy as np
from config.intersection_manager import IntersectionManager, point_in_polygon

def main():
    # Load intersection config
    mgr = IntersectionManager()
    mgr.load_all()
    layout = mgr.get("sample_intersection")

    # Compute scaled zones for 1920x1080
    SCALE_X = 1920 / 640
    SCALE_Y = 1080 / 480

    zones = {}
    for name in ["entry_zone", "north_zone", "south_zone", "east_zone", "west_zone"]:
        poly = getattr(layout, name, None)
        if poly is None:
            print(f"{name}: NOT DEFINED")
            continue
        pts = poly.points.copy()
        scaled = pts.copy()
        scaled[:, 0] *= SCALE_X
        scaled[:, 1] *= SCALE_Y
        xs = scaled[:, 0]
        ys = scaled[:, 1]
        print(f"{name} (ref):    x=[{pts[:,0].min():.0f}-{pts[:,0].max():.0f}], y=[{pts[:,1].min():.0f}-{pts[:,1].max():.0f}]")
        print(f"{name} (scaled): x=[{xs.min():.0f}-{xs.max():.0f}], y=[{ys.min():.0f}-{ys.max():.0f}]")
        zones[name] = scaled

    # Test some representative points at 1920x1080
    print("\n=== POINT-IN-ZONE TESTS (1920x1080) ===")
    test_points = [
        ("center of frame",    960, 540),
        ("top edge (north)",   960, 50),
        ("bottom edge (south)", 960, 1050),
        ("left edge (west)",   50,  540),
        ("right edge (east)",  1870, 540),
        ("top-center y=200",   960, 200),
        ("bottom y=900",       960, 900),
        ("bottom y=950",       960, 950),
    ]

    for label, x, y in test_points:
        results = []
        for name in ["north_zone", "south_zone", "east_zone", "west_zone"]:
            if name in zones:
                from config.intersection_manager import Polygon as ZP
                poly = ZP(points=zones[name])
                if point_in_polygon(poly, (x, y)):
                    results.append(name.replace("_zone", "").upper())
        zone_str = ", ".join(results) if results else "NONE"
        print(f"  ({x:5d}, {y:4d}) [{label:25s}] -> {zone_str}")

    # If video exists, sample actual centroids
    upload_dir = "data/uploads"
    if os.path.exists(upload_dir):
        videos = [f for f in os.listdir(upload_dir) if f.endswith(('.mp4', '.avi', '.mov'))]
        if videos:
            video_path = os.path.join(upload_dir, videos[0])
            print(f"\n=== SAMPLING VEHICLE CENTROIDS FROM: {video_path} ===")
            
            cap = cv2.VideoCapture(video_path)
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            print(f"Video resolution: {w}x{h}")
            
            # Just read first 3 frames and print detected vehicle bounding boxes
            # using a simple background subtractor
            cap.release()
            print("(Full centroid analysis requires YOLO - use diagnose_classifier.py)")


if __name__ == "__main__":
    main()
