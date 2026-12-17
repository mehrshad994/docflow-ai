"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Every value can be overridden via environment / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "DocFlow AI"
    environment: str = "development"
    debug: bool = False
    log_level: str = "INFO"

    # Database
    database_url: str = "postgresql+asyncpg://docflow:docflow@localhost:5432/docflow"

    # Security
    secret_key: str = "change-me-to-a-long-random-string"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 14
    jwt_algorithm: str = "HS256"

    # Storage
    storage_root: Path = Path("./storage")
    max_upload_mb: int = 20

    # AI
    ai_provider: str = "mock"
    ai_model: str = "gemini-3.5-flash-lite"
    ai_base_url: str = ""
    ai_timeout_seconds: float = 60.0
    ai_max_retries: int = 3
    openai_api_key: str = ""
    gemini_api_key: str = ""

    # OCR (optional Tesseract binary; empty = look on PATH)
    tesseract_cmd: str = ""

    # Worker / queue
    worker_poll_interval_seconds: float = 1.0
    job_max_attempts: int = 3

    # CORS
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @field_validator("storage_root", mode="before")
    @classmethod
    def _coerce_path(cls, value: object) -> Path:
        return Path(str(value))

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor so tests can patch the environment safely."""
    return Settings()


settings = get_settings()
