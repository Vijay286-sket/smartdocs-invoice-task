"""Synchronous SQLAlchemy 2.0 engine and session management."""

from collections.abc import Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

engine: Engine | None = (
    create_engine(settings.DATABASE_URL, pool_pre_ping=True)
    if settings.DATABASE_URL
    else None
)

SessionLocal: sessionmaker[Session] | None = (
    sessionmaker(bind=engine, autocommit=False, autoflush=False, class_=Session)
    if engine is not None
    else None
)


def get_db() -> Generator[Session, None, None]:
    """Yield a synchronous database session for request-scoped dependencies."""
    if SessionLocal is None:
        raise RuntimeError(
            "DATABASE_URL is not configured. Set it in your environment or .env file."
        )

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
