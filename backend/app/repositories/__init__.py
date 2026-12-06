"""Repository classes, result types, and domain exceptions."""

from app.repositories.exceptions import (
    RepositoryError,
    SegmentNotFoundError,
    SegmentValidationError,
    SessionClosedError,
    SessionNotFoundError,
)
from app.repositories.segment_repository import SegmentRepository
from app.repositories.session_repository import PurgeResult, SessionRepository

__all__ = [
    "PurgeResult",
    "SessionRepository",
    "SegmentRepository",
    "RepositoryError",
    "SessionNotFoundError",
    "SegmentNotFoundError",
    "SessionClosedError",
    "SegmentValidationError",
]
