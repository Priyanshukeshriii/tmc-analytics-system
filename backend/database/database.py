"""
database.py — SQLAlchemy connection and session management for the TMC pipeline.
"""

import os
import logging
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

logger = logging.getLogger(__name__)

# Use environment variable or fallback to default docker-compose config
DATABASE_URL = os.environ.get(
    "DATABASE_URL", 
    "postgresql://postgres:password@localhost:5432/tmc_db"
)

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
    else:
        raise ValueError("Not a postgres connection string")
except Exception as e:
    logger.warning(f"Failed to connect to PostgreSQL ({e}). Falling back to SQLite local database.")
    DATABASE_URL = "sqlite:///./tmc_local.db"
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False}
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    """FastAPI dependency for database sessions."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
