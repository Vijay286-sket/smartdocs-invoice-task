"""Application configuration loaded from environment variables."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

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
    CORS_ORIGINS: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        """Accept either a JSON array string or comma-separated origin URLs."""
        if isinstance(value, list):
            return [str(v).strip().rstrip("/") for v in value if str(v).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, list):
                        return [str(v).strip().rstrip("/") for v in parsed if str(v).strip()]
                except json.JSONDecodeError:
                    pass
            return [
                part.strip().strip('"').strip("'").rstrip("/")
                for part in raw.strip("[]").split(",")
                if part.strip().strip('"').strip("'")
            ]
        return ["http://localhost:5173", "http://127.0.0.1:5173"]

    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024  # 10 MB
    OCR_ENABLED: bool = True
    OCR_MAX_PAGES: int = 20
    OCR_DPI: int = 200
    OCR_TIMEOUT_SECONDS: float = 30.0
    OCR_MIN_CONFIDENCE: float = 0.95
    MIN_NATIVE_TEXT_CHARS: int = 30

    # Key for hashing bank details. Changing it means supplier fingerprints must be re-seeded.
    BANK_FINGERPRINT_KEY: str = "demo-only-change-me"

    # Optional LLM second reader (any OpenAI-compatible endpoint). Off unless all three are set.
    LLM_BASE_URL: str | None = None
    LLM_API_KEY: str | None = None
    LLM_MODEL: str | None = None
    LLM_TIMEOUT_SECONDS: float = 20.0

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
