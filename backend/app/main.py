from contextlib import asynccontextmanager
import asyncio

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.event_loop_manager import event_loop_manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize database tables
    try:
        from database.database import Base, engine
        import database.models

        Base.metadata.create_all(bind=engine)
        print("[OK] Database tables initialized successfully.")
    except Exception as e:
        print(f"[ERROR] Database initialization failed: {e}")

    # Capture main asyncio loop
    try:
        loop = asyncio.get_running_loop()
        event_loop_manager.set_loop(loop)
        print("[OK] Event loop captured.")
    except RuntimeError as e:
        print(f"[ERROR] Failed to capture event loop: {e}")

    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan
)

# ==========================================================
# CORS CONFIGURATION
# ==========================================================
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

print("[OK] CORS Enabled for:")
print("   - http://localhost:5173")
print("   - http://127.0.0.1:5173")

# ==========================================================
# API ROUTES
# ==========================================================
from app.api.api import api_router

app.include_router(api_router, prefix=settings.API_V1_STR)


# ==========================================================
# HEALTH CHECK
# ==========================================================
@app.get("/health", tags=["healthcheck"])
def health_check():
    return {
        "status": "ok",
        "message": "TMC System is running"
    }