"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_DIR = Path(__file__).resolve().parents[3]
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_ROOT_ENV = _ROOT_DIR / ".env"
_ROOT_ENV_LOCAL = _ROOT_DIR / ".env.local"
_BACKEND_ENV = _BACKEND_DIR / ".env"
_BACKEND_ENV_LOCAL = _BACKEND_DIR / ".env.local"


class Settings(BaseSettings):
    """Runtime settings for the SmartDocs backend."""

    APP_NAME: str = "SmartDocs API"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    API_PREFIX: str = "/api/v1"
    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    UPLOAD_DIR: Path = _BACKEND_DIR / "uploads"
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024  # 10 MB
    OCR_ENABLED: bool = True
    OCR_MAX_PAGES: int = 20
    OCR_DPI: int = 200
    OCR_TIMEOUT_SECONDS: float = 30.0
    MIN_NATIVE_TEXT_CHARS: int = 30

    # Database connection string must be provided via environment or .env/.env.local
    DATABASE_URL: str | None = None

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: str | None) -> str | None:
        """Ensure PostgreSQL URLs use the synchronous psycopg3 SQLAlchemy dialect."""
        if not value or not isinstance(value, str):
            return value
        cleaned = value.strip()
        if cleaned.startswith("postgres://"):
            return "postgresql+psycopg://" + cleaned[len("postgres://") :]
        if cleaned.startswith("postgresql://"):
            return "postgresql+psycopg://" + cleaned[len("postgresql://") :]
        return cleaned

    model_config = SettingsConfigDict(
        env_file=(
            str(_ROOT_ENV),
            str(_ROOT_ENV_LOCAL),
            str(_BACKEND_ENV),
            str(_BACKEND_ENV_LOCAL),
        ),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
