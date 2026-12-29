"""Pytest fixtures using savepoint-isolated sessions against Neon dev PostgreSQL."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import engine, get_db
from app.main import create_app


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """Provide a PostgreSQL session wrapped in a rolled-back outer transaction."""
    assert engine is not None, "DATABASE_URL must be configured for tests."
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client(db_session: Session, tmp_path: Path) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the isolated DB session and temp uploads."""
    app = create_app()
    base_settings = get_settings()
    test_settings = Settings(
        DATABASE_URL=base_settings.DATABASE_URL,
        UPLOAD_DIR=tmp_path / "uploads",
    )

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    with TestClient(app) as test_client:
        yield test_client
