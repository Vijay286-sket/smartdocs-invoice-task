"""Pydantic schemas for health check endpoints."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Standard health check payload."""

    status: str
    service: str
    version: str
    environment: str


class DatabaseHealthResponse(BaseModel):
    """Database connectivity health check payload."""

    status: str
    database: str
