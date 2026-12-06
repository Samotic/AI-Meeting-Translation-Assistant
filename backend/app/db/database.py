"""SQLAlchemy 2.x engine, session factory, and FastAPI dependency helpers."""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.config import get_database_url

_SQLITE_MEMORY_URLS = frozenset({"sqlite://", "sqlite:///:memory:"})


def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    """Ensure SQLite enforces standard SQL FOREIGN KEY / ON DELETE CASCADE rules."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a configured SQLAlchemy 2.x engine for the given or configured URL."""
    url = (database_url or "").strip() or get_database_url()

    if url in _SQLITE_MEMORY_URLS:
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    else:
        engine = create_engine(url, pool_pre_ping=True)

    # SQLite disables foreign key enforcement by default per connection; enable it
    # at the connection layer so models and migrations stay completely dialect-neutral.
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a session factory bound to the supplied SQLAlchemy engine."""
    return sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


@lru_cache(maxsize=1)
def _get_default_engine() -> Engine:
    """Lazily initialize the default SQLAlchemy engine on first use."""
    return create_db_engine()


@lru_cache(maxsize=1)
def _get_default_session_factory() -> sessionmaker[Session]:
    """Lazily initialize the default session factory on first use."""
    return create_session_factory(_get_default_engine())


def reset_default_engine() -> None:
    """Dispose the cached default engine and clear session factory caches."""
    if _get_default_engine.cache_info().currsize > 0:
        _get_default_engine().dispose()
    _get_default_session_factory.cache_clear()
    _get_default_engine.cache_clear()


def get_db() -> Iterator[Session]:
    """Yield a scoped database session, rolling back on unhandled errors."""
    session_factory = _get_default_session_factory()
    db = session_factory()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
