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
    "postgresql://tmc_user:tmc_password@localhost:5432/tmc_db"
)

# Use connection pooling appropriate for high-throughput inserts
# pool_size and max_overflow allow concurrent batch inserts from multiple streams
engine = create_engine(
    DATABASE_URL,
    pool_size=20,
    max_overflow=10,
    pool_pre_ping=True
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
