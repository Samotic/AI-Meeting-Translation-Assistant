"""Data-access repository for MeetingSession lifecycle and retention operations."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import MeetingSession, SessionStatus
from app.models.base import utc_now
from app.repositories.exceptions import SessionClosedError, SessionNotFoundError
from app.security.tokens import generate_session_token, hash_session_token

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PurgeResult:
    """Metadata summary returned by retention purge operations."""

    matched_count: int
    purged_count: int
    cutoff: datetime
    retention_days: int
    dry_run: bool


class SessionRepository:
    """Encapsulates persistence, deletion, and retention for meeting sessions."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def create_session(
        self,
        *,
        source_language: str,
        target_language: str,
        status: SessionStatus = SessionStatus.CREATED,
        token_hash: str | None = None,
    ) -> MeetingSession:
        """Create and persist a new meeting translation session."""
        src = source_language.strip()
        tgt = target_language.strip()
        if not src or not tgt:
            raise ValueError("source_language and target_language must not be empty.")

        resolved_hash = token_hash or hash_session_token(generate_session_token())
        meeting = MeetingSession(
            source_language=src,
            target_language=tgt,
            status=status,
            token_hash=resolved_hash,
        )
        try:
            self._db.add(meeting)
            self._db.commit()
            self._db.refresh(meeting)
            logger.info(
                "Created meeting session session_id=%s status=%s",
                meeting.id,
                meeting.status.value,
            )
            return meeting
        except Exception:
            self._db.rollback()
            raise

    def create_session_with_token(
        self,
        *,
        source_language: str,
        target_language: str,
        status: SessionStatus = SessionStatus.CREATED,
    ) -> tuple[MeetingSession, str]:
        """Create a session, store only the hashed token, and return ``(session, raw_token)``."""
        raw_token = generate_session_token()
        meeting = self.create_session(
            source_language=source_language,
            target_language=target_language,
            status=status,
            token_hash=hash_session_token(raw_token),
        )
        return meeting, raw_token

    def get_session(self, session_id: str) -> MeetingSession:
        """Fetch a meeting session by ID or raise SessionNotFoundError (404)."""
        meeting = self._db.get(MeetingSession, session_id)
        if meeting is None:
            raise SessionNotFoundError(session_id)
        return meeting

    def finish_session(self, session_id: str) -> MeetingSession:
        """Mark a session as finished and record ended_at idempotently."""
        meeting = self.get_session(session_id)
        if meeting.status == SessionStatus.DELETED:
            raise SessionClosedError(session_id, meeting.status)
        if meeting.status == SessionStatus.FINISHED:
            return meeting

        try:
            meeting.status = SessionStatus.FINISHED
            meeting.ended_at = utc_now()
            self._db.commit()
            self._db.refresh(meeting)
            logger.info("Finished meeting session session_id=%s", meeting.id)
            return meeting
        except Exception:
            self._db.rollback()
            raise

    def delete_session(self, session_id: str) -> None:
        """Hard-delete a meeting session and cascade-delete its transcript segments."""
        meeting = self.get_session(session_id)
        try:
            self._db.delete(meeting)
            self._db.commit()
            logger.info("Deleted meeting session session_id=%s", session_id)
        except Exception:
            self._db.rollback()
            raise

    def purge_expired_sessions(
        self,
        *,
        retention_days: int,
        now: datetime | None = None,
        dry_run: bool = False,
    ) -> PurgeResult:
        """Hard-delete finished sessions whose ended_at is at or before the retention cutoff."""
        if retention_days < 0:
            raise ValueError("retention_days must be >= 0.")

        if now is None:
            reference_now = utc_now()
        elif now.tzinfo is None:
            reference_now = now.replace(tzinfo=timezone.utc)
        else:
            reference_now = now.astimezone(timezone.utc)

        cutoff = reference_now - timedelta(days=retention_days)

        expired_ids = list(
            self._db.scalars(
                select(MeetingSession.id).where(
                    MeetingSession.status == SessionStatus.FINISHED,
                    MeetingSession.ended_at.is_not(None),
                    MeetingSession.ended_at <= cutoff,
                )
            ).all()
        )

        if dry_run or not expired_ids:
            logger.info(
                "Retention purge check matched=%d purged=0 retention_days=%d cutoff=%s dry_run=%s",
                len(expired_ids),
                retention_days,
                cutoff.isoformat(),
                dry_run,
            )
            return PurgeResult(
                matched_count=len(expired_ids),
                purged_count=0,
                cutoff=cutoff,
                retention_days=retention_days,
                dry_run=dry_run,
            )

        try:
            self._db.execute(
                delete(MeetingSession).where(MeetingSession.id.in_(expired_ids))
            )
            self._db.commit()
            self._db.expire_all()
            logger.info(
                "Retention purge completed matched=%d purged=%d retention_days=%d cutoff=%s",
                len(expired_ids),
                len(expired_ids),
                retention_days,
                cutoff.isoformat(),
            )
            return PurgeResult(
                matched_count=len(expired_ids),
                purged_count=len(expired_ids),
                cutoff=cutoff,
                retention_days=retention_days,
                dry_run=False,
            )
        except Exception:
            self._db.rollback()
            raise
