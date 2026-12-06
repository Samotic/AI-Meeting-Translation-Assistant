"""FastAPI dependencies for application settings and session ownership checks."""

from __future__ import annotations

from fastapi import Depends, Header, Request

from app.core.config import Settings, get_settings
from app.db.dependencies import get_session_repository
from app.models import MeetingSession
from app.repositories import SessionRepository
from app.security import SESSION_TOKEN_HEADER, SessionForbiddenError, verify_session_token


def get_app_settings(request: Request) -> Settings:
    """Return active Settings bound to app.state or fall back to get_settings()."""
    state_settings = getattr(request.app.state, "settings", None)
    if isinstance(state_settings, Settings):
        return state_settings
    return get_settings()


def require_session_owner(
    session_id: str,
    x_session_token: str | None = Header(default=None, alias=SESSION_TOKEN_HEADER),
    session_repo: SessionRepository = Depends(get_session_repository),
) -> MeetingSession:
    """Verify X-Session-Token ownership for session-scoped API routes."""
    if not x_session_token or not x_session_token.strip():
        raise SessionForbiddenError()

    meeting = session_repo.get_session(session_id)
    if not verify_session_token(x_session_token, meeting.token_hash):
        raise SessionForbiddenError()

    return meeting
