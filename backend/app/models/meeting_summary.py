"""SQLAlchemy ORM model for the AI summary generated after a meeting ends."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, enum_type, utc_now
from app.models.enums import SummaryStatus

if TYPE_CHECKING:
    from app.models.meeting_session import MeetingSession


class MeetingSummary(Base):
    """One summary per meeting. Sections are stored as JSON text so the API can
    return them without re-parsing; ``summary_markdown`` keeps the full text."""

    __tablename__ = "meeting_summaries"
    __table_args__ = (
        CheckConstraint(
            "(status = 'failed' AND error_code IS NOT NULL AND error_code <> '') "
            "OR (status <> 'failed' AND error_code IS NULL)",
            name="failed_summary_requires_error_code",
        ),
    )

    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("meeting_sessions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    status: Mapped[SummaryStatus] = mapped_column(
        enum_type(SummaryStatus, name="summary_status"),
        nullable=False,
        default=SummaryStatus.PENDING,
        server_default=SummaryStatus.PENDING.value,
    )
    summary_markdown: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    overview: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    key_points_json: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    decisions_json: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    action_items_json: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    open_questions_json: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True, default=None)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    #: Structured insights (decisions, action items, ...) as JSON, with transcript sources.
    insights_json: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    #: Why insights are missing although the summary was saved (e.g. AI_RATE_LIMITED).
    insights_error: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=func.now()
    )

    session: Mapped[MeetingSession] = relationship(back_populates="summary")
