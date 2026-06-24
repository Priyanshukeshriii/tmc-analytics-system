"""
E2E test for 6-bug fix verification.
Tests: duplicates, vehicle classification, speed, timeline, direction mapping.
"""
import urllib.request
import json
import time
import subprocess
import sys
import os

# Ensure we can import database modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

API_BASE = "http://localhost:8000/api/v1"
VIDEO_PATH = r"d:\SCATS Data collection\tmc-system\backend\data\uploads\vid_31e45431.mp4"

def main():
    # Step 1: Upload video
    print("=" * 60)
    print("STEP 1: Upload video")
    print("=" * 60)

    import http.client
    import mimetypes
    import uuid

    boundary = uuid.uuid4().hex
    filename = os.path.basename(VIDEO_PATH)
    content_type = mimetypes.guess_type(filename)[0] or "video/mp4"

    with open(VIDEO_PATH, "rb") as f:
        file_data = f.read()

    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode() + file_data + f"\r\n--{boundary}--\r\n".encode()

    req = urllib.request.Request(
        f"{API_BASE}/videos/upload",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    resp = urllib.request.urlopen(req)
    meta = json.loads(resp.read())
    video_id = meta["video_id"]
    print(f"  Video ID: {video_id}")
    print(f"  Frames: {meta.get('total_frames')}")
    print(f"  FPS: {meta.get('fps')}")
    print(f"  Duration: {meta.get('duration')}")

    # Step 2: Start analysis
    print("\n" + "=" * 60)
    print("STEP 2: Start analysis")
    print("=" * 60)
    req = urllib.request.Request(f"{API_BASE}/videos/{video_id}/start", method="POST")
    resp = urllib.request.urlopen(req)
    print(f"  Response: {json.loads(resp.read())}")

    # Step 3: Wait for completion
    print("\n" + "=" * 60)
    print("STEP 3: Waiting for processing")
    print("=" * 60)
    for i in range(120):
        time.sleep(2)
        r = urllib.request.urlopen(f"{API_BASE}/videos/{video_id}/progress")
        prog = json.loads(r.read())
        status = prog.get("status")
        frames = prog.get("frames_processed", 0)
        total = prog.get("total_frames", 0)
        fps = prog.get("fps", 0)
        print(f"  [{i*2:3d}s] {status}: {frames}/{total} ({fps} FPS)")
        if status in ("completed", "failed"):
            break

    if status == "failed":
        print("  PROCESSING FAILED!")
        return

    # Step 4: Get analytics
    print("\n" + "=" * 60)
    print("STEP 4: Analytics Results")
    print("=" * 60)
    r = urllib.request.urlopen(f"{API_BASE}/videos/{video_id}/analytics")
    data = json.loads(r.read())

    print(f"  Vehicle counts: {data['vehicle_counts']}")
    print(f"  Direction analysis:")
    for d in data["direction_analysis"]:
        if d["count"] > 0:
            print(f"    {d['direction']}: {d['count']} ({d['percentage']}%)")

    ma = data.get("movement_analysis", [])
    non_zero = [m for m in ma if m.get("count", 0) > 0]
    print(f"  Movement analysis (non-zero):")
    for m in non_zero:
        print(f"    {m['movement']}: {m['count']} ({m['percentage']}%)")

    print(f"  Speed: {data['speed_analysis']}")
    print(f"  Timeline entries: {len(data['timeline'])}")
    if data["timeline"]:
        print(f"  Timeline range: {data['timeline'][0]['time']} - {data['timeline'][-1]['time']}")

    # Step 5: Database verification
    print("\n" + "=" * 60)
    print("STEP 5: Database Verification")
    print("=" * 60)

    from database.database import SessionLocal
    from sqlalchemy import text

    db = SessionLocal()

    # Bug #1: Duplicate check
    distinct = db.execute(
        text(f"SELECT COUNT(DISTINCT track_id) FROM movement_events WHERE camera_id = :vid"),
        {"vid": video_id}
    ).scalar()
    total_rows = db.execute(
        text(f"SELECT COUNT(*) FROM movement_events WHERE camera_id = :vid"),
        {"vid": video_id}
    ).scalar()
    dupes = total_rows - distinct
    print(f"  Bug #1 - Duplicates:")
    print(f"    Distinct track_ids: {distinct}")
    print(f"    Total rows: {total_rows}")
    pass_fail = "PASS" if dupes == 0 else "FAIL"
    print(f"    Duplicates: {dupes} [{pass_fail}]")

    # Bug #2: Vehicle types (no random auto_rickshaw)
    rows = db.execute(
        text("SELECT vehicle_group, COUNT(*) as cnt FROM movement_events WHERE camera_id = :vid GROUP BY vehicle_group ORDER BY cnt DESC"),
        {"vid": video_id}
    ).fetchall()
    print(f"\n  Bug #2 - Vehicle Types (no random assignment):")
    has_random = False
    for r in rows:
        print(f"    {r[0]}: {r[1]}")
        if r[0] == "auto_rickshaw":
            has_random = True
    pass_fail = "FAIL" if has_random else "PASS (none)"
    print(f"    Random auto_rickshaw present: [{pass_fail}]")

    # Bug #4: Speed filter (no stopped vehicles)
    speed_stats = db.execute(
        text("SELECT MIN(speed), ROUND(AVG(speed)::numeric, 1), MAX(speed) FROM movement_events WHERE camera_id = :vid"),
        {"vid": video_id}
    ).fetchone()
    print(f"\n  Bug #4 & #6 - Speed:")
    print(f"    Min: {speed_stats[0]} km/h")
    print(f"    Avg: {speed_stats[1]} km/h")
    print(f"    Max: {speed_stats[2]} km/h")

    below_2 = db.execute(
        text("SELECT COUNT(*) FROM movement_events WHERE camera_id = :vid AND speed < 2"),
        {"vid": video_id}
    ).scalar()
    pass_fail = "PASS" if below_2 == 0 else "FAIL"
    print(f"    Events with speed < 2 km/h (stopped): {below_2} [{pass_fail}]")

    above_75 = db.execute(
        text("SELECT COUNT(*) FROM movement_events WHERE camera_id = :vid AND speed > 75"),
        {"vid": video_id}
    ).scalar()
    print(f"    Events with speed > 75 km/h (old max): {above_75}")

    # Bug #5: Frame numbers present
    with_frames = db.execute(
        text("SELECT COUNT(*) FROM movement_events WHERE camera_id = :vid AND frame_number IS NOT NULL"),
        {"vid": video_id}
    ).scalar()
    pass_fail = "PASS" if with_frames == total_rows else "FAIL"
    print(f"\n  Bug #5 - Frame numbers:")
    print(f"    Events with frame_number: {with_frames}/{total_rows} [{pass_fail}]")

    db.close()

    print("\n" + "=" * 60)
    print("ALL CHECKS COMPLETE")
    print("=" * 60)

if __name__ == "__main__":
    main()
