"""SQLAlchemy ORM model for translation meeting sessions."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, enum_type, generate_uuid, utc_now
from app.models.enums import SessionStatus

if TYPE_CHECKING:
    from app.models.meeting_summary import MeetingSummary
    from app.models.transcript_segment import TranscriptSegment


class MeetingSession(Base):
    """Represents a live or finished meeting translation session (metadata only)."""

    __tablename__ = "meeting_sessions"
    __table_args__ = (
        Index("ix_meeting_sessions_status", "status"),
        Index("ix_meeting_sessions_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    source_language: Mapped[str] = mapped_column(String(16), nullable=False)
    target_language: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[SessionStatus] = mapped_column(
        enum_type(SessionStatus, name="session_status"),
        nullable=False,
        default=SessionStatus.CREATED,
        server_default=SessionStatus.CREATED.value,
    )
    token_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        default=None,
    )
    title: Mapped[str | None] = mapped_column(String(200), nullable=True, default=None)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)

    segments: Mapped[list[TranscriptSegment]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="TranscriptSegment.sequence_number",
    )
    summary: Mapped[MeetingSummary | None] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )
