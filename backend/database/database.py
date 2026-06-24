"""
database.py — SQLAlchemy connection and session management for the TMC pipeline.

Supports PostgreSQL (production) with automatic fallback to SQLite (local dev).
"""

import os
import logging
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base

logger = logging.getLogger(__name__)

# Use environment variable or fallback to default docker-compose config
DATABASE_URL = os.environ.get(
    "DATABASE_URL", 
    "postgresql://postgres:password@localhost:5432/tmc_db"
)

_using_sqlite = False

try:
    if DATABASE_URL.startswith("postgresql"):
        engine = create_engine(
            DATABASE_URL,
            pool_size=20,
            max_overflow=10,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 3}
        )
        # Test the connection to ensure Postgres is running and accessible
        with engine.connect() as conn:
            pass
        logger.info("Connected to PostgreSQL successfully.")
        print("[OK] Database: PostgreSQL")
    else:
        raise ValueError("Not a postgres connection string")
except Exception as e:
    logger.warning(f"Failed to connect to PostgreSQL ({e}). Falling back to SQLite local database.")
    print(f"[WARN] PostgreSQL unavailable ({e}). Using SQLite fallback.")
    DATABASE_URL = "sqlite:///./tmc_local.db"
    _using_sqlite = True
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False}
    )
    print("[OK] Database: SQLite (tmc_local.db)")

    # Enable WAL mode for better concurrent access on SQLite
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    """FastAPI dependency for database sessions."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def is_sqlite() -> bool:
    """Check if the database is SQLite."""
    return _using_sqlite
