"""Database storage for the live API, on the T06 models (SQLAlchemy).

Implements the same methods as MemoryStorage. Meetings, transcript parts and
summaries survive a backend restart; audio is never stored.

Status mapping (API <-> database):
    session  active   <-> created / active      finished <-> finished
    segment  completed <-> success   empty <-> empty   failed <-> failed
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from threading import RLock

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models import MeetingSession as SessionRow
from app.models import MeetingSummary as SummaryRow
from app.models import SegmentStatus, SessionStatus, SummaryStatus
from app.models import TranscriptSegment as SegmentRow
from app.models.schemas import KeyPoint, MeetingInsights, MeetingSession, MeetingSummary, TranscriptSegment
from app.services.storage.session_store import duplicate, finished, meeting_duration_ms, missing, summary_busy

_SEGMENT_TO_DB = {"completed": SegmentStatus.SUCCESS, "empty": SegmentStatus.EMPTY, "failed": SegmentStatus.FAILED}
_SEGMENT_FROM_DB = {SegmentStatus.SUCCESS: "completed", SegmentStatus.EMPTY: "empty", SegmentStatus.FAILED: "failed",
                    SegmentStatus.PENDING: "failed"}
_LIVE = {SessionStatus.CREATED, SessionStatus.ACTIVE}


def _utc(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; every stored time is UTC."""
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=timezone.utc)


def _loads(text: str | None) -> list:
    if not text:
        return []
    try:
        value = json.loads(text)
    except ValueError:
        return []
    return value if isinstance(value, list) else []


def _insights(text: str | None) -> MeetingInsights | None:
    if not text:
        return None
    try:
        return MeetingInsights.model_validate_json(text)
    except ValueError:  # written by another version: show the summary without it
        return None


class DatabaseStorage:
    def __init__(self, session_factory: sessionmaker[Session]):
        self.factory = session_factory
        self.lock = RLock()
        self.pending: set[tuple[str, int]] = set()

    # ---------------------------------------------------------------- mapping
    @staticmethod
    def _session(row: SessionRow) -> MeetingSession:
        summary = row.summary
        return MeetingSession(
            session_id=row.id, created_at=_utc(row.created_at), started_at=_utc(row.started_at),
            ended_at=_utc(row.ended_at), source_language=row.source_language, target_language=row.target_language,
            status="active" if row.status in _LIVE else "finished", title=row.title, duration_ms=row.duration_ms,
            summary_status=summary.status.value if summary is not None else None,
        )

    @staticmethod
    def _segment(row: SegmentRow, session: SessionRow) -> TranscriptSegment:
        return TranscriptSegment(
            segment_id=row.id, session_id=row.session_id, sequence_number=row.sequence_number,
            start_ms=row.start_ms, end_ms=row.end_ms, source_language=session.source_language,
            target_language=session.target_language, original_text=row.original_text or "",
            translated_text=row.translated_text or "", status=_SEGMENT_FROM_DB[row.status],
            error_code=row.error_code or ("PROCESSING_INCOMPLETE" if row.status == SegmentStatus.PENDING else None),
            created_at=_utc(row.created_at), provider=row.asr_provider or "real",
            asr_provider=row.asr_provider, mt_provider=row.mt_provider,
        )

    @staticmethod
    def _summary(row: SummaryRow) -> MeetingSummary:
        return MeetingSummary(
            session_id=row.session_id, status=row.status.value, overview=row.overview,
            key_points=[KeyPoint(**k) for k in _loads(row.key_points_json) if isinstance(k, dict)],
            decisions=_loads(row.decisions_json), action_items=_loads(row.action_items_json),
            open_questions=_loads(row.open_questions_json), markdown=row.summary_markdown,
            provider=row.provider, model=row.model, ai_generated=row.provider != "mock",
            error_code=row.error_code, created_at=_utc(row.created_at), updated_at=_utc(row.updated_at),
            insights=_insights(row.insights_json), insights_error=row.insights_error,
        )

    def _row(self, db: Session, session_id: str) -> SessionRow:
        row = db.get(SessionRow, session_id)
        if row is None or row.status == SessionStatus.DELETED:
            raise missing()
        return row

    # --------------------------------------------------------------- sessions
    def create(self, session: MeetingSession, token_hash: str | None = None) -> None:
        with self.factory() as db:
            db.add(SessionRow(
                id=session.session_id, created_at=session.created_at, started_at=session.started_at or session.created_at,
                source_language=session.source_language, target_language=session.target_language,
                status=SessionStatus.ACTIVE, token_hash=token_hash, title=session.title,
            ))
            db.commit()

    def token_hash(self, session_id: str) -> str | None:
        with self.factory() as db:
            return self._row(db, session_id).token_hash

    def get(self, session_id: str) -> MeetingSession | None:
        with self.factory() as db:
            row = db.get(SessionRow, session_id)
            if row is None or row.status == SessionStatus.DELETED:
                return None
            return self._session(row)

    def list_sessions(self) -> list[MeetingSession]:
        with self.factory() as db:
            rows = db.scalars(select(SessionRow).where(SessionRow.status != SessionStatus.DELETED)
                              .order_by(SessionRow.created_at.desc())).all()
            return [self._session(r) for r in rows]

    def finish(self, session_id: str) -> MeetingSession:
        with self.lock, self.factory() as db:
            row = self._row(db, session_id)
            if row.status in _LIVE:
                row.status = SessionStatus.FINISHED
                row.ended_at = datetime.now(timezone.utc)
                parts = [self._segment(s, row) for s in row.segments]
                row.duration_ms = meeting_duration_ms(self._session(row), parts)
                db.commit()
                db.refresh(row)
            return self._session(row)

    def delete(self, session_id: str) -> None:
        with self.lock, self.factory() as db:
            db.delete(self._row(db, session_id))  # ON DELETE CASCADE removes parts and summary
            db.commit()

    # --------------------------------------------------------------- segments
    def reserve(self, session_id: str, sequence: int) -> MeetingSession:
        with self.lock, self.factory() as db:
            row = self._row(db, session_id)
            if row.status not in _LIVE:
                raise finished()
            existing = db.scalar(select(SegmentRow).where(SegmentRow.session_id == session_id,
                                                          SegmentRow.sequence_number == sequence))
            key = (session_id, sequence)
            if (existing is not None and existing.status != SegmentStatus.FAILED) or key in self.pending:
                raise duplicate()
            self.pending.add(key)
            return self._session(row)

    def release(self, session_id: str, sequence: int) -> None:
        with self.lock:
            self.pending.discard((session_id, sequence))

    def save(self, segment: TranscriptSegment) -> None:
        with self.lock, self.factory() as db:
            row = self._row(db, segment.session_id)
            if row.status not in _LIVE:
                raise finished()
            existing = db.scalar(select(SegmentRow).where(SegmentRow.session_id == segment.session_id,
                                                          SegmentRow.sequence_number == segment.sequence_number))
            if existing is not None:
                if existing.status != SegmentStatus.FAILED:
                    raise duplicate()
                db.delete(existing)  # a retry replaces the failed part
                db.flush()
            db.add(SegmentRow(
                id=segment.segment_id, session_id=segment.session_id, sequence_number=segment.sequence_number,
                start_ms=segment.start_ms, end_ms=segment.end_ms, original_text=segment.original_text,
                translated_text=segment.translated_text or None, status=_SEGMENT_TO_DB[segment.status],
                error_code=segment.error_code if segment.status != "completed" else None,
                asr_provider=segment.asr_provider or segment.provider, mt_provider=segment.mt_provider,
                created_at=segment.created_at,
            ))
            try:
                db.commit()
            except IntegrityError as exc:
                db.rollback()
                raise duplicate() from exc

    def transcript(self, session_id: str) -> list[TranscriptSegment]:
        with self.factory() as db:
            row = self._row(db, session_id)
            return [self._segment(s, row) for s in row.segments]

    # -------------------------------------------------------------- summaries
    def get_summary(self, session_id: str) -> MeetingSummary | None:
        with self.factory() as db:
            row = self._row(db, session_id)
            return self._summary(row.summary) if row.summary is not None else None

    def begin_summary(self, session_id: str) -> None:
        with self.lock, self.factory() as db:
            row = self._row(db, session_id)
            current = row.summary
            if current is not None and current.status == SummaryStatus.PENDING:
                raise summary_busy()
            if current is None:
                db.add(SummaryRow(session_id=session_id, status=SummaryStatus.PENDING))
            else:
                for name in ("summary_markdown", "overview", "key_points_json", "decisions_json", "action_items_json",
                             "open_questions_json", "provider", "model", "error_code", "insights_json", "insights_error"):
                    setattr(current, name, None)
                current.status = SummaryStatus.PENDING
                current.updated_at = datetime.now(timezone.utc)
            db.commit()

    def fail_interrupted_summaries(self) -> int:
        """At start-up: a summary still 'pending' was cut off by a restart."""
        with self.lock, self.factory() as db:
            rows = db.scalars(select(SummaryRow).where(SummaryRow.status == SummaryStatus.PENDING)).all()
            for row in rows:
                row.status = SummaryStatus.FAILED
                row.error_code = "SUMMARY_INTERRUPTED"
            db.commit()
            return len(rows)

    def save_summary(self, summary: MeetingSummary) -> MeetingSummary:
        with self.lock, self.factory() as db:
            row = self._row(db, summary.session_id)
            target = row.summary or SummaryRow(session_id=summary.session_id)
            target.status = SummaryStatus(summary.status)
            target.summary_markdown = summary.markdown
            target.overview = summary.overview
            target.key_points_json = json.dumps([k.model_dump() for k in summary.key_points], ensure_ascii=False)
            target.decisions_json = json.dumps(summary.decisions, ensure_ascii=False)
            target.action_items_json = json.dumps(summary.action_items, ensure_ascii=False)
            target.open_questions_json = json.dumps(summary.open_questions, ensure_ascii=False)
            target.provider = summary.provider
            target.model = summary.model
            target.error_code = summary.error_code if summary.status == "failed" else None
            target.insights_json = summary.insights.model_dump_json() if summary.insights is not None else None
            target.insights_error = summary.insights_error
            target.updated_at = datetime.now(timezone.utc)
            if row.summary is None:
                db.add(target)
            db.commit()
            db.refresh(target)
            saved = self._summary(target)
            return saved.model_copy(update={"message": summary.message, "ai_generated": summary.ai_generated})
