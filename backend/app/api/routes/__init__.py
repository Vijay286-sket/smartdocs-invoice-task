"""API route modules."""

from fastapi import APIRouter

from app.api.routes.health import router as health_router
from app.api.routes.invoices import router as invoices_router
from app.core.config import get_settings

settings = get_settings()

api_router = APIRouter()
api_router.include_router(health_router, tags=["health"])
api_router.include_router(invoices_router, prefix=settings.API_PREFIX)
