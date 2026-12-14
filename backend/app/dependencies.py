from fastapi import Header, Request
from app.security.tokens import SESSION_TOKEN_HEADER

def sessions(request: Request): return request.app.state.sessions
def pipeline(request: Request): return request.app.state.pipeline
def storage(request: Request): return request.app.state.storage
def summaries(request: Request): return request.app.state.summaries
def intelligence(request: Request): return request.app.state.intelligence

def authorized(session_id: str, request: Request, token: str | None = Header(default=None, alias=SESSION_TOKEN_HEADER)) -> str:
    """Every /api/sessions/{id} route: the browser must hold the meeting's token."""
    request.app.state.sessions.authorize(session_id, token)
    return session_id
