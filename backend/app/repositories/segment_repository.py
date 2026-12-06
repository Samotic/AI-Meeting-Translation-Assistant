"""Data-access repository for TranscriptSegment persistence and ordering."""

from __future__ import annotations

import logging
from typing import Any, cast

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    MeetingSession,
    SegmentStatus,
    SessionStatus,
    TranscriptSegment,
)
from app.repositories.exceptions import (
    SegmentNotFoundError,
    SegmentValidationError,
    SessionClosedError,
    SessionNotFoundError,
)

logger = logging.getLogger(__name__)

_UNSET: Any = object()


class SegmentRepository:
    """Encapsulates atomic segment insertion, ordering, and status updates."""

    def __init__(self, db: Session) -> None:
        self._db = db

    @staticmethod
    def _validate_status_error_invariant(
        status: SegmentStatus,
        error_code: str | None,
    ) -> str | None:
        """Enforce failed/empty <-> non-empty error_code invariant before DB flush."""
        if status in (SegmentStatus.FAILED, SegmentStatus.EMPTY):
            cleaned = (error_code or "").strip()
            if not cleaned:
                raise SegmentValidationError(
                    "error_code must be a non-empty string when segment status is 'failed' or 'empty'."
                )
            return cleaned

        if error_code is not None:
            raise SegmentValidationError(
                "error_code must be None unless segment status is 'failed' or 'empty'."
            )
        return None

    def _validate_segment_fields(
        self,
        *,
        start_ms: int,
        end_ms: int,
        status: SegmentStatus,
        error_code: str | None,
    ) -> str | None:
        """Validate segment timing bounds and status/error_code invariants."""
        if start_ms < 0 or end_ms < 0:
            raise SegmentValidationError("start_ms and end_ms must be >= 0.")
        if start_ms > end_ms:
            raise SegmentValidationError("start_ms must be <= end_ms.")
        return self._validate_status_error_invariant(status, error_code)

    def add_segment(
        self,
        session_id: str,
        *,
        start_ms: int,
        end_ms: int,
        original_text: str | None = None,
        translated_text: str | None = None,
        status: SegmentStatus = SegmentStatus.PENDING,
        error_code: str | None = None,
        _max_retries: int = 3,
    ) -> TranscriptSegment:
        """Atomically append a segment with the next sequence_number in one transaction."""
        normalized_error = self._validate_segment_fields(
            start_ms=start_ms,
            end_ms=end_ms,
            status=status,
            error_code=error_code,
        )

        try:
            meeting = self._db.scalar(
                select(MeetingSession)
                .where(MeetingSession.id == session_id)
                .with_for_update()
            )
            if meeting is None:
                raise SessionNotFoundError(session_id)
            if meeting.status in (SessionStatus.FINISHED, SessionStatus.DELETED):
                raise SessionClosedError(session_id, meeting.status)

            if meeting.status == SessionStatus.CREATED:
                meeting.status = SessionStatus.ACTIVE

            segment: TranscriptSegment | None = None
            for attempt in range(_max_retries):
                max_seq = self._db.scalar(
                    select(
                        func.coalesce(func.max(TranscriptSegment.sequence_number), 0)
                    ).where(TranscriptSegment.session_id == session_id)
                )
                next_seq = int(max_seq or 0) + 1

                candidate = TranscriptSegment(
                    session_id=session_id,
                    sequence_number=next_seq,
                    start_ms=start_ms,
                    end_ms=end_ms,
                    original_text=original_text,
                    translated_text=translated_text,
                    status=status,
                    error_code=normalized_error,
                )
                try:
                    with self._db.begin_nested():
                        self._db.add(candidate)
                        self._db.flush()
                    segment = candidate
                    break
                except IntegrityError as exc:
                    collision = self._db.scalar(
                        select(TranscriptSegment.id).where(
                            TranscriptSegment.session_id == session_id,
                            TranscriptSegment.sequence_number == next_seq,
                        )
                    )
                    if collision is not None and attempt < _max_retries - 1:
                        continue
                    if collision is None:
                        raise SegmentValidationError(
                            "Segment violates database integrity constraints."
                        ) from exc
                    raise

            assert segment is not None
            self._db.commit()
            self._db.refresh(segment)
            logger.info(
                "Added segment segment_id=%s session_id=%s sequence_number=%d status=%s",
                segment.id,
                segment.session_id,
                segment.sequence_number,
                segment.status.value,
            )
            return segment
        except Exception:
            self._db.rollback()
            raise

    def get_transcript(self, session_id: str) -> list[TranscriptSegment]:
        """Return all segments for a session strictly ordered by sequence_number."""
        session_exists = self._db.scalar(
            select(MeetingSession.id).where(MeetingSession.id == session_id)
        )
        if session_exists is None:
            raise SessionNotFoundError(session_id)

        stmt = (
            select(TranscriptSegment)
            .where(TranscriptSegment.session_id == session_id)
            .order_by(TranscriptSegment.sequence_number.asc())
        )
        return list(self._db.scalars(stmt).all())

    def get_segment(self, segment_id: str) -> TranscriptSegment:
        """Fetch a transcript segment by ID or raise SegmentNotFoundError (404)."""
        segment = self._db.get(TranscriptSegment, segment_id)
        if segment is None:
            raise SegmentNotFoundError(segment_id)
        return segment

    def update_segment_status(
        self,
        segment_id: str,
        status: SegmentStatus,
        *,
        original_text: str | None | Any = _UNSET,
        translated_text: str | None | Any = _UNSET,
        error_code: str | None = None,
    ) -> TranscriptSegment:
        """Update segment status, error_code, and optionally supplied text fields."""
        try:
            segment = self.get_segment(segment_id)
            normalized_error = self._validate_status_error_invariant(status, error_code)

            segment.status = status
            segment.error_code = normalized_error
            if original_text is not _UNSET:
                segment.original_text = cast(str | None, original_text)
            if translated_text is not _UNSET:
                segment.translated_text = cast(str | None, translated_text)

            self._db.commit()
            self._db.refresh(segment)
            logger.info(
                "Updated segment segment_id=%s status=%s error_code=%s",
                segment.id,
                segment.status.value,
                segment.error_code,
            )
            return segment
        except Exception:
            self._db.rollback()
            raise
