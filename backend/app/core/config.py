import os
from typing import List, Union
from pydantic import AnyHttpUrl, validator
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    API_V1_STR: str = "/api/v1"
    PROJECT_NAME: str = "Traffic Turning Movement Count (TMC)"
    
    # BACKEND_CORS_ORIGINS is a JSON-formatted list of origins
    # e.g: '["http://localhost", "http://localhost:4200", "http://localhost:3000"]'
    BACKEND_CORS_ORIGINS: List[AnyHttpUrl] = ["http://localhost:3000", "http://localhost:80"]

    POSTGRES_USER: str = os.getenv("POSTGRES_USER", "tmc_user")
    POSTGRES_PASSWORD: str = os.getenv("POSTGRES_PASSWORD", "tmc_password")
    POSTGRES_DB: str = os.getenv("POSTGRES_DB", "tmc_db")
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL", 
        f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@db:5432/{POSTGRES_DB}"
    )

    class Config:
        case_sensitive = True
        env_file = ".env"

settings = Settings()
