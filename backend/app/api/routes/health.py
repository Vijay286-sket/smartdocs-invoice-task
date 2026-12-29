"""Health check API routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.health import DatabaseHealthResponse, HealthResponse
from app.services.health import check_database_health, get_health_status

router = APIRouter()


@router.get("/", response_model=HealthResponse, summary="Root health check")
def root_health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return service health metadata at the root endpoint."""
    return get_health_status(settings)


@router.get("/health", response_model=HealthResponse, summary="Health check")
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return service health metadata at /health."""
    return get_health_status(settings)


@router.get(
    "/health/db",
    response_model=DatabaseHealthResponse,
    summary="Database health check",
)
def database_health_check(db: Session = Depends(get_db)) -> DatabaseHealthResponse:
    """Verify PostgreSQL connectivity via SELECT 1."""
    return check_database_health(db)
