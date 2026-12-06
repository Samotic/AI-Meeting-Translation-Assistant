"""FastAPI dependency providers for database sessions and repositories."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.repositories import SegmentRepository, SessionRepository

DbSession = Annotated[Session, Depends(get_db)]


def get_session_repository(db: DbSession) -> SessionRepository:
    """Provide a SessionRepository bound to the request's database session."""
    return SessionRepository(db)


def get_segment_repository(db: DbSession) -> SegmentRepository:
    """Provide a SegmentRepository bound to the request's database session."""
    return SegmentRepository(db)
