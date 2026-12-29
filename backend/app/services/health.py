"""Health check service."""

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.schemas.health import DatabaseHealthResponse, HealthResponse


def get_health_status(settings: Settings) -> HealthResponse:
    """Build the service health response from application settings."""
    return HealthResponse(
        status="ok",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
    )


def check_database_health(db: Session) -> DatabaseHealthResponse:
    """Verify database connectivity with a lightweight SELECT 1 query."""
    try:
        result = db.execute(text("SELECT 1")).scalar_one()
        if result != 1:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database health check failed.",
            )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection unavailable.",
        ) from exc

    return DatabaseHealthResponse(status="ok", database="connected")
