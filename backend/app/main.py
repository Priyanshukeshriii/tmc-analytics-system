from contextlib import asynccontextmanager
import asyncio
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.event_loop_manager import event_loop_manager

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Capture the main asyncio loop during startup
    try:
        loop = asyncio.get_running_loop()
        event_loop_manager.set_loop(loop)
    except RuntimeError as e:
        print(f"Failed to capture event loop: {e}")
    yield

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan
)

# Set all CORS enabled origins
if settings.BACKEND_CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[str(origin) for origin in settings.BACKEND_CORS_ORIGINS],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

from app.api.api import api_router
app.include_router(api_router, prefix=settings.API_V1_STR)

@app.get("/health", tags=["healthcheck"])
def health_check():
    return {"status": "ok", "message": "TMC System is running"}
