"""SQLAlchemy ORM model for ASR/MT transcript segments."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, enum_type, generate_uuid, utc_now
from app.models.enums import SegmentStatus

if TYPE_CHECKING:
    from app.models.meeting_session import MeetingSession


class TranscriptSegment(Base):
    """Represents an ordered speech/translation segment within a meeting session."""

    __tablename__ = "transcript_segments"
    __table_args__ = (
        UniqueConstraint(
            "session_id",
            "sequence_number",
            name="uq_transcript_segments_session_sequence",
        ),
        CheckConstraint("sequence_number >= 0", name="sequence_number_non_negative"),
        CheckConstraint("start_ms >= 0", name="start_ms_non_negative"),
        CheckConstraint("start_ms <= end_ms", name="start_ms_lte_end_ms"),
        CheckConstraint(
            "(status IN ('failed', 'empty') AND error_code IS NOT NULL AND error_code <> '') "
            "OR (status NOT IN ('failed', 'empty') AND error_code IS NULL)",
            name="failed_requires_error_code",
        ),
        Index("ix_transcript_segments_session_id", "session_id"),
        Index("ix_transcript_segments_session_status", "session_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("meeting_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    start_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    end_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    original_text: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    translated_text: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    status: Mapped[SegmentStatus] = mapped_column(
        enum_type(SegmentStatus, name="segment_status"),
        nullable=False,
        default=SegmentStatus.PENDING,
        server_default=SegmentStatus.PENDING.value,
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    asr_provider: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    mt_provider: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    session: Mapped[MeetingSession] = relationship(back_populates="segments")
