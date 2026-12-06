"""Pydantic v2 request and response schemas for meeting sessions."""

from __future__ import annotations

from datetime import datetime

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from app.models.enums import SessionStatus


class SessionCreateRequest(BaseModel):
    """Request payload for creating a new translation meeting session."""

    source_language: str = Field(min_length=2, max_length=16)
    target_language: str = Field(min_length=2, max_length=16)

    @field_validator("source_language", "target_language", mode="before")
    @classmethod
    def _strip_language_code(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class SessionResponse(BaseModel):
    """API representation of a MeetingSession resource (never exposes token)."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    session_id: str = Field(validation_alias=AliasChoices("session_id", "id"))
    source_language: str
    target_language: str
    status: SessionStatus
    created_at: datetime
    ended_at: datetime | None = None


class SessionCreateResponse(SessionResponse):
    """Response returned once on POST /api/sessions including ownership token."""

    session_token: str
