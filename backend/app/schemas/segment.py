"""Pydantic v2 request and response schemas for segments and transcripts."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Self

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator

from app.models import MeetingSession, TranscriptSegment
from app.models.enums import SegmentStatus, SessionStatus


def _validate_status_and_error_code(
    status: SegmentStatus, error_code: str | None
) -> str | None:
    """Validate that failed segments require a non-empty error_code and others do not."""
    if status == SegmentStatus.FAILED:
        cleaned = (error_code or "").strip()
        if not cleaned:
            raise ValueError(
                "error_code must be non-empty when segment status is 'failed'."
            )
        return cleaned

    if error_code is not None:
        raise ValueError(
            "error_code must be None unless segment status is 'failed'."
        )
    return None


class SegmentCreateRequest(BaseModel):
    """Request payload for persisting a processed or pending transcript segment."""

    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    original_text: str | None = None
    translated_text: str | None = None
    status: SegmentStatus = SegmentStatus.PENDING
    error_code: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _validate_invariants(self) -> Self:
        if self.start_ms > self.end_ms:
            raise ValueError("start_ms must be <= end_ms.")
        self.error_code = _validate_status_and_error_code(
            self.status, self.error_code
        )
        return self


class SegmentStatusUpdateRequest(BaseModel):
    """Request payload for updating a transcript segment's status and text."""

    status: SegmentStatus
    original_text: str | None = None
    translated_text: str | None = None
    error_code: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _validate_invariants(self) -> Self:
        self.error_code = _validate_status_and_error_code(
            self.status, self.error_code
        )
        return self


class SegmentResponse(BaseModel):
    """API representation of a TranscriptSegment aligned with the API contract."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    segment_id: str = Field(validation_alias=AliasChoices("segment_id", "id"))
    session_id: str
    sequence_number: int
    start_ms: int
    end_ms: int
    source_language: str
    target_language: str
    original_text: str | None = None
    translated_text: str | None = None
    status: SegmentStatus
    error_code: str | None = None
    created_at: datetime

    @classmethod
    def from_model(
        cls,
        segment: TranscriptSegment,
        session: MeetingSession | None = None,
    ) -> Self:
        """Build a SegmentResponse from ORM models without coupling to ASR/MT."""
        owner = session or segment.session
        if owner is None:
            raise ValueError(
                "MeetingSession is required to populate source_language and target_language."
            )
        return cls(
            segment_id=segment.id,
            session_id=segment.session_id,
            sequence_number=segment.sequence_number,
            start_ms=segment.start_ms,
            end_ms=segment.end_ms,
            source_language=owner.source_language,
            target_language=owner.target_language,
            original_text=segment.original_text,
            translated_text=segment.translated_text,
            status=segment.status,
            error_code=segment.error_code,
            created_at=segment.created_at,
        )


class TranscriptResponse(BaseModel):
    """Ordered transcript response for GET /api/sessions/{id}/transcript."""

    session_id: str
    source_language: str
    target_language: str
    status: SessionStatus
    created_at: datetime
    ended_at: datetime | None = None
    segments: list[SegmentResponse] = Field(default_factory=list)

    @classmethod
    def from_models(
        cls,
        session: MeetingSession,
        segments: Sequence[TranscriptSegment],
    ) -> Self:
        """Build a TranscriptResponse from a session and its ordered segments."""
        return cls(
            session_id=session.id,
            source_language=session.source_language,
            target_language=session.target_language,
            status=session.status,
            created_at=session.created_at,
            ended_at=session.ended_at,
            segments=[
                SegmentResponse.from_model(segment, session=session)
                for segment in segments
            ],
        )
