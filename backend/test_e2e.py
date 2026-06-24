"""
Direct E2E test: Bypass upload, directly register a video and start processing.
This avoids the multipart upload issues with http.client.
"""
import sys
import os
import time
import json
import http.client

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Import the video_progress dict directly (same one the server uses)
# But since the server runs in a separate process, we use the API instead.

# Step 1: Use an existing video file - copy it with a known vid_ prefix
import shutil
source = "data/uploads/3293caa2-f6e7-4e71-8c0a-5830e5793907.mp4"
video_id = "vid_e2etest1"
dest = f"data/uploads/{video_id}.mp4"

if not os.path.exists(dest):
    shutil.copy2(source, dest)
    print(f"Copied {source} -> {dest}")
else:
    print(f"Video already exists: {dest}")

# Step 2: Register via a quick POST to upload with a tiny file,
# then replace it. Actually, let's just use requests if available,
# or use subprocess curl.

# Let's try using subprocess to call curl for the upload
import subprocess

print(f"\nUploading via curl...")
result = subprocess.run([
    "curl", "-s", "-X", "POST",
    "http://localhost:8001/api/v1/videos/upload",
    "-F", f"file=@{source};filename=test_video.mp4",
], capture_output=True, text=True, timeout=30)

print(f"curl stdout: {result.stdout[:500]}")
if result.returncode != 0:
    print(f"curl stderr: {result.stderr[:500]}")
    # Fallback: try with requests
    try:
        import requests
        print("\nTrying with requests library...")
        with open(source, "rb") as f:
            resp = requests.post(
                "http://localhost:8001/api/v1/videos/upload",
                files={"file": ("test_video.mp4", f, "video/mp4")}
            )
        print(f"Status: {resp.status_code}")
        print(f"Response: {resp.json()}")
        data = resp.json()
        video_id = data.get("video_id", video_id)
    except ImportError:
        print("requests not available, using fallback approach")
        # Direct registration approach
        sys.exit(1)
else:
    try:
        data = json.loads(result.stdout)
        video_id = data.get("video_id", video_id)
        print(f"Upload successful! video_id={video_id}")
    except json.JSONDecodeError:
        print(f"Failed to parse response: {result.stdout}")
        sys.exit(1)

# Step 3: Start analysis
time.sleep(1)
print(f"\nStarting analysis for {video_id}...")
conn = http.client.HTTPConnection("localhost", 8001, timeout=10)
conn.request("POST", f"/api/v1/videos/{video_id}/start")
resp = conn.getresponse()
print(f"Start status: {resp.status}")
body = resp.read().decode()
print(f"Start response: {body}")
conn.close()

if resp.status != 200:
    print("Failed to start analysis!")
    sys.exit(1)

# Step 4: Poll progress
print("\nPolling progress (every 5s, max 15 min)...")
for i in range(180):
    time.sleep(5)
    try:
        conn = http.client.HTTPConnection("localhost", 8001, timeout=5)
        conn.request("GET", f"/api/v1/videos/{video_id}/progress")
        resp = conn.getresponse()
        progress = json.loads(resp.read().decode())
        conn.close()
    except Exception as e:
        print(f"  [{i+1}] Error: {e}")
        continue

    total = progress.get("total_frames", 0) or 1
    done = progress.get("frames_processed", 0) or 0
    pct = round(100 * done / total, 1)
    s = progress.get("status", "?")
    fps = progress.get("fps", 0)

    if i % 6 == 0 or s in ("completed", "failed"):  # Print every 30s
        print(f"  [{i+1}] {s} | {done}/{total} ({pct}%) | {fps} FPS")

    if s == "completed":
        print("\n*** PROCESSING COMPLETED! ***")
        break
    elif s == "failed":
        print(f"\n*** PROCESSING FAILED: {progress.get('error')} ***")
        break

# Step 5: Check DB
time.sleep(2)
print("\n" + "=" * 60)
print("DATABASE RESULTS")
print("=" * 60)

from database.database import SessionLocal
from sqlalchemy import text

db = SessionLocal()
count = db.execute(text(f"SELECT COUNT(*) FROM movement_events WHERE camera_id = :vid"),
                   {"vid": video_id}).scalar()
print(f"Events for {video_id}: {count}")

if count and count > 0:
    rows = db.execute(text(
        "SELECT bound_direction, movement, COUNT(*) as cnt "
        "FROM movement_events WHERE camera_id = :vid "
        "GROUP BY bound_direction, movement ORDER BY cnt DESC"
    ), {"vid": video_id}).fetchall()
    print("\nMovement breakdown:")
    for row in rows:
        print(f"  {row[0]} {row[1]}: {row[2]}")

    vtypes = db.execute(text(
        "SELECT vehicle_group, COUNT(*) as cnt "
        "FROM movement_events WHERE camera_id = :vid "
        "GROUP BY vehicle_group ORDER BY cnt DESC"
    ), {"vid": video_id}).fetchall()
    print("\nVehicle types:")
    for row in vtypes:
        print(f"  {row[0]}: {row[1]}")
else:
    print("*** NO EVENTS IN DATABASE ***")

total_all = db.execute(text("SELECT COUNT(*) FROM movement_events")).scalar()
print(f"\nTotal events (all cameras): {total_all}")
db.close()

# Step 6: Check analytics API
print("\n" + "=" * 60)
print("ANALYTICS API")
print("=" * 60)
try:
    conn = http.client.HTTPConnection("localhost", 8001, timeout=5)
    conn.request("GET", f"/api/v1/videos/{video_id}/analytics")
    resp = conn.getresponse()
    analytics = json.loads(resp.read().decode())
    conn.close()

    vc = analytics.get("vehicle_counts", {})
    print(f"Total vehicles: {vc.get('total', 0)}")
    print(f"  Cars: {vc.get('car', 0)}")
    print(f"  Bikes: {vc.get('bike', 0)}")
    print(f"  Trucks: {vc.get('truck', 0)}")
    print(f"  Buses: {vc.get('bus', 0)}")

    ma = analytics.get("movement_analysis", [])
    if ma:
        print(f"\nMovement analysis ({len(ma)} entries):")
        for m in ma[:10]:
            print(f"  {m}")

    da = analytics.get("direction_analysis", {})
    if da:
        print(f"\nDirection analysis:")
        for k, v in da.items():
            print(f"  {k}: {v}")
except Exception as e:
    print(f"Analytics error: {e}")

print("\n=== E2E TEST COMPLETE ===")
