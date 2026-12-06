"""Domain exceptions raised by the repository data-access layer."""

from __future__ import annotations

from app.models.enums import SessionStatus


class RepositoryError(Exception):
    """Base domain exception carrying HTTP-compatible status and error codes."""

    status_code: int = 500
    error_code: str = "REPOSITORY_ERROR"

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class SessionNotFoundError(RepositoryError):
    """Raised when a requested meeting session does not exist."""

    status_code = 404
    error_code = "SESSION_NOT_FOUND"

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        super().__init__(f"Meeting session not found: {session_id}")


class SegmentNotFoundError(RepositoryError):
    """Raised when a requested transcript segment does not exist."""

    status_code = 404
    error_code = "SEGMENT_NOT_FOUND"

    def __init__(self, segment_id: str) -> None:
        self.segment_id = segment_id
        super().__init__(f"Transcript segment not found: {segment_id}")


class SessionClosedError(RepositoryError):
    """Raised when attempting to mutate or add segments to a closed session."""

    status_code = 409
    error_code = "SESSION_CLOSED"

    def __init__(self, session_id: str, session_status: SessionStatus) -> None:
        self.session_id = session_id
        self.session_status = session_status
        super().__init__(
            f"Meeting session {session_id} is closed (status={session_status.value})."
        )


class SegmentValidationError(RepositoryError):
    """Raised when segment fields violate domain or database invariants."""

    status_code = 422
    error_code = "INVALID_SEGMENT_DATA"
