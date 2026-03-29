from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables and .env file."""

    # Application Config
    APP_NAME: str = "ml-practice"
    APP_ENV: str = "local"
    APP_PORT: int = 8000

    # PostgreSQL Database
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/ml_practice"

    # Redis Config
    REDIS_URL: str = "redis://localhost:6379/0"

    # Pinecone Vector DB
    PINECONE_API_KEY: Optional[str] = None
    PINECONE_ENVIRONMENT: Optional[str] = None
    PINECONE_INDEX: Optional[str] = None

    # AWS / S3
    S3_BUCKET_NAME: Optional[str] = None

    # Logging Config
    LOG_LEVEL: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache()
def get_settings() -> Settings:
    """Return a cached singleton of the settings object."""
    return Settings()


settings = get_settings()
