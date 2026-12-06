"""Shared pytest configuration and database fixtures."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

os.environ.setdefault("APP_ENV", "test")

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.database import create_db_engine, create_session_factory  # noqa: E402


@pytest.fixture()
def migrated_db_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """Create a fresh SQLite DB migrated to head via Alembic and return its URL."""
    db_file = tmp_path / "test_meeting_assistant.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = Config(str(ALEMBIC_INI))
    command.upgrade(cfg, "head")
    return db_url


@pytest.fixture()
def db_engine(migrated_db_url: str) -> Iterator[Engine]:
    """Provide a SQLAlchemy engine connected to a freshly migrated database."""
    engine = create_db_engine(migrated_db_url)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def db_session(db_engine: Engine) -> Iterator[Session]:
    """Provide an isolated ORM session backed by a migrated database."""
    session_factory = create_session_factory(db_engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
