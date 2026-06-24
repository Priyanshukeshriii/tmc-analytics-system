"""Test the analytics API endpoint."""
import urllib.request
import json

try:
    r = urllib.request.urlopen("http://localhost:8000/api/v1/videos/vid_32bd1e8a/analytics", timeout=10)
    d = json.loads(r.read())
    print("=== ANALYTICS API RESPONSE ===")
    print(json.dumps(d, indent=2, default=str))
except Exception as e:
    print("Error:", e)

try:
    r2 = urllib.request.urlopen("http://localhost:8000/api/v1/vehicles?camera_id=vid_32bd1e8a", timeout=10)
    d2 = json.loads(r2.read())
    print("\n=== VEHICLES API RESPONSE ===")
    print(json.dumps(d2, indent=2))
except Exception as e:
    print("Vehicles endpoint error:", e)

try:
    r3 = urllib.request.urlopen("http://localhost:8000/api/v1/live-counts?camera_id=vid_32bd1e8a", timeout=10)
    d3 = json.loads(r3.read())
    print("\n=== LIVE COUNTS API RESPONSE ===")
    print(json.dumps(d3, indent=2))
except Exception as e:
    print("Live counts endpoint error:", e)

try:
    r4 = urllib.request.urlopen("http://localhost:8000/health", timeout=10)
    d4 = json.loads(r4.read())
    print("\n=== HEALTH CHECK ===")
    print(json.dumps(d4, indent=2))
except Exception as e:
    print("Health check error:", e)
