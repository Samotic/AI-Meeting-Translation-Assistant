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


class SourceRef(BaseModel):
    """A transcript part that supports an extracted item or an answer."""

    segment_id: str
    sequence_number: int
    start_ms: int


class Decision(BaseModel):
    description: str
    decided_by: str | None = None  # only when the transcript names who decided
    sources: list[SourceRef]


class Note(BaseModel):
    """A topic, suggestion (proposed, not agreed) or follow-up."""

    description: str
    sources: list[SourceRef]


ActionStatus = Literal["not_specified", "planned", "in_progress", "done", "blocked"]


class ActionItem(BaseModel):
    task: str
    assignee: str | None = None   # null: no one is named in the transcript
    deadline: str | None = None   # null: no deadline is stated
    status: ActionStatus = "not_specified"
    sources: list[SourceRef]


class ImportantDate(BaseModel):
    date: str
    description: str
    sources: list[SourceRef]


class OpenQuestion(BaseModel):
    question: str
    sources: list[SourceRef]


class MeetingInsights(BaseModel):
    """Structured facts extracted from the transcript. Every item cites the
    transcript parts it comes from; names and dates not found there are null."""

    topics: list[Note] = Field(default_factory=list)
    decisions: list[Decision] = Field(default_factory=list)
    suggestions: list[Note] = Field(default_factory=list)
    action_items: list[ActionItem] = Field(default_factory=list)
    important_dates: list[ImportantDate] = Field(default_factory=list)
    follow_ups: list[Note] = Field(default_factory=list)
    open_questions: list[OpenQuestion] = Field(default_factory=list)
    #: Items the model wrote that the checks removed (no valid source or unsupported text).
    removed: int = 0
    #: Names or dates the checks set to null because the cited lines do not contain them.
    cleared: int = 0
    provider: str | None = None
    model: str | None = None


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
    insights: MeetingInsights | None = None
    #: Why insights are missing although the summary exists (e.g. AI_RATE_LIMITED).
    insights_error: str | None = None
    #: Language of the text fields. Summaries are written in English; other
    #: languages are machine translations of it (GET .../summary?language=tr).
    language: str = "en"
    translated_by: str | None = None


class AskTurn(BaseModel):
    question: str = Field(max_length=500)
    answer: str = Field(default="", max_length=2000)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    #: Earlier questions in this conversation (follow-ups). Same meeting only.
    history: list[AskTurn] = Field(default_factory=list, max_length=4)


class Citation(SourceRef):
    text: str
    translation: str = ""


class AskAnswer(BaseModel):
    question: str
    found: bool
    #: None when the transcript does not answer the question.
    answer: str | None
    citations: list[Citation] = Field(default_factory=list)
    #: True: the answer's words occur in the cited parts. False: some do not.
    #: None: not checkable (e.g. Persian text, which the word check does not cover).
    grounded: bool | None = None
    #: Lines given to the model: all of the transcript, or the parts retrieved for this question.
    scope: Literal["full", "retrieved"] = "full"
    provider: str
    model: str
