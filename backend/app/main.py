"""FastAPI application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import api_router
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.seed import seed_demo_suppliers


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    """In production, bring the database up to date before serving requests.

    The free hosting plan has no release step, so new code would otherwise meet an old schema.
    """
    if get_settings().ENVIRONMENT == "production" and SessionLocal is not None:
        backend_dir = Path(__file__).resolve().parents[1]
        config = Config()
        config.set_main_option("script_location", str(backend_dir / "alembic"))
        command.upgrade(config, "head")
        with SessionLocal() as db:
            seed_demo_suppliers(db)
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()

    application = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        debug=settings.DEBUG,
        lifespan=_lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_router)
    return application


app = create_app()
