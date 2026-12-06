"""API schemas of the canonical session API (app.main).

One vocabulary for the browser and the server:

    session status   active | finished
    segment status   completed | empty (silence, error_code NO_SPEECH) | failed (error_code set)
    summary status   pending | completed | failed (error_code set)

The database (T06 models) stores segment "completed" as "success" and a
new session as "created"; app/services/storage/db_store.py maps between them.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class CreateSession(BaseModel):
    source_language: str
    target_language: str
    title: str | None = Field(default=None, max_length=200)


class MeetingSession(BaseModel):
    session_id: str
    created_at: datetime
    started_at: datetime | None = None
    ended_at: datetime | None = None
    source_language: str
    target_language: str
    status: Literal["active", "finished"]
    title: str | None = None
    duration_ms: int | None = None
    summary_status: Literal["pending", "completed", "failed"] | None = None


class CreatedSession(MeetingSession):
    """Returned once, by POST /api/sessions. The token is stored only as a hash."""

    session_token: str


class SessionCredential(BaseModel):
    session_id: str = Field(max_length=64)
    session_token: str = Field(max_length=256)


class SessionLookup(BaseModel):
    """POST /api/sessions/lookup: the meetings this browser holds tokens for."""

    sessions: list[SessionCredential] = Field(default_factory=list, max_length=500)


class TranscriptSegment(BaseModel):
    segment_id: str
    session_id: str
    sequence_number: int
    start_ms: int
    end_ms: int
    source_language: str
    target_language: str
    original_text: str
    translated_text: str
    status: Literal["completed", "empty", "failed"] = "completed"
    error_code: str | None = None
    created_at: datetime
    provider: str
    asr_provider: str | None = None
    mt_provider: str | None = None


class KeyPoint(BaseModel):
    title: str
    points: list[str] = Field(default_factory=list)


class MeetingSummary(BaseModel):
    session_id: str
    status: Literal["pending", "completed", "failed"]
    overview: str | None = None
    key_points: list[KeyPoint] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    action_items: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    markdown: str | None = None
    provider: str | None = None
    model: str | None = None
    #: False for the labelled mock summarizer (BACKEND_MODE=mock / tests).
    ai_generated: bool = True
    error_code: str | None = None
    message: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
