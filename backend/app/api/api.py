from fastapi import APIRouter
from app.api.endpoints import detections, detection_run, intersections, dashboard, analytics, reports, streams, videos

api_router = APIRouter()
api_router.include_router(detections.router, prefix="/detections", tags=["detections"])
api_router.include_router(detection_run.router, prefix="/cv", tags=["computer-vision"])
api_router.include_router(intersections.router, prefix="/intersections", tags=["intersections"])
api_router.include_router(analytics.router, prefix="/analytics", tags=["analytics"])
api_router.include_router(reports.router, prefix="/reports", tags=["reports"])
api_router.include_router(streams.router, prefix="/streams", tags=["streams"])
api_router.include_router(videos.router, prefix="/videos", tags=["videos"])
api_router.include_router(dashboard.router, tags=["dashboard"])

