"""Tests for SQLAlchemy 2.x models, constraints, config, and Alembic migrations."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.db import config as db_config
from app.db.config import DEFAULT_DATABASE_URL, get_database_url
from app.db.database import create_db_engine
from app.models import (
    MeetingSession,
    SegmentStatus,
    SessionStatus,
    TranscriptSegment,
)

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


def _create_session(
    db: Session,
    *,
    source_language: str = "en",
    target_language: str = "tr",
    status: SessionStatus | None = None,
) -> MeetingSession:
    kwargs: dict[str, object] = {
        "source_language": source_language,
        "target_language": target_language,
    }
    if status is not None:
        kwargs["status"] = status
    meeting = MeetingSession(**kwargs)
    db.add(meeting)
    db.commit()
    db.refresh(meeting)
    return meeting


def test_alembic_upgrade_downgrade_upgrade_cycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify full Alembic upgrade -> downgrade -> upgrade cycle and schema metadata."""
    db_file = tmp_path / "alembic_cycle.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = Config(str(ALEMBIC_INI))

    command.upgrade(cfg, "head")
    engine = create_db_engine(db_url)
    try:
        inspector = inspect(engine)
        assert set(inspector.get_table_names()) >= {
            "alembic_version",
            "meeting_sessions",
            "transcript_segments",
        }

        session_cols = {col["name"] for col in inspector.get_columns("meeting_sessions")}
        assert session_cols == {
            "id",
            "created_at",
            "ended_at",
            "source_language",
            "target_language",
            "status",
            "token_hash",
            "title",
            "started_at",
            "duration_ms",
        }

        segment_cols = {
            col["name"] for col in inspector.get_columns("transcript_segments")
        }
        assert segment_cols == {
            "id",
            "session_id",
            "sequence_number",
            "start_ms",
            "end_ms",
            "original_text",
            "translated_text",
            "status",
            "error_code",
            "asr_provider",
            "mt_provider",
            "created_at",
        }

        summary_cols = {col["name"] for col in inspector.get_columns("meeting_summaries")}
        assert summary_cols == {
            "session_id",
            "status",
            "summary_markdown",
            "overview",
            "key_points_json",
            "decisions_json",
            "action_items_json",
            "open_questions_json",
            "provider",
            "model",
            "error_code",
            "insights_json",
            "insights_error",
            "created_at",
            "updated_at",
        }
        summary_fks = inspector.get_foreign_keys("meeting_summaries")
        assert [(fk["referred_table"], fk["options"].get("ondelete")) for fk in summary_fks] == [
            ("meeting_sessions", "CASCADE")
        ]

        fks = inspector.get_foreign_keys("transcript_segments")
        assert len(fks) == 1
        assert fks[0]["referred_table"] == "meeting_sessions"
        assert fks[0]["constrained_columns"] == ["session_id"]
        assert fks[0]["options"].get("ondelete") == "CASCADE"

        uniques = inspector.get_unique_constraints("transcript_segments")
        assert any(
            uq["column_names"] == ["session_id", "sequence_number"] for uq in uniques
        )

        session_indexes = {
            idx["name"] for idx in inspector.get_indexes("meeting_sessions")
        }
        assert {
            "ix_meeting_sessions_status",
            "ix_meeting_sessions_created_at",
        }.issubset(session_indexes)

        segment_indexes = {
            idx["name"] for idx in inspector.get_indexes("transcript_segments")
        }
        assert {
            "ix_transcript_segments_session_id",
            "ix_transcript_segments_session_status",
        }.issubset(segment_indexes)
    finally:
        engine.dispose()

    command.downgrade(cfg, "base")
    engine = create_db_engine(db_url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert "meeting_sessions" not in tables
        assert "transcript_segments" not in tables
        assert "meeting_summaries" not in tables
    finally:
        engine.dispose()

    command.upgrade(cfg, "head")
    engine = create_db_engine(db_url)
    try:
        inspector = inspect(engine)
        assert {"meeting_sessions", "transcript_segments"}.issubset(
            set(inspector.get_table_names())
        )
    finally:
        engine.dispose()


def test_uuid_v4_primary_keys_are_generated(db_session: Session) -> None:
    """Ensure MeetingSession and TranscriptSegment receive non-sequential UUIDv4 IDs."""
    s1 = _create_session(db_session)
    s2 = _create_session(db_session)
    seg = TranscriptSegment(
        session_id=s1.id,
        sequence_number=0,
        start_ms=0,
        end_ms=500,
    )
    db_session.add(seg)
    db_session.commit()
    db_session.refresh(seg)

    for raw_id in (s1.id, s2.id, seg.id):
        parsed = uuid.UUID(raw_id)
        assert parsed.version == 4
        assert str(parsed) == raw_id

    assert len({s1.id, s2.id, seg.id}) == 3


def test_enum_defaults_and_invalid_status_rejection(db_session: Session) -> None:
    """Verify default enum values, valid states, and invalid status rejection."""
    meeting = _create_session(db_session)
    assert meeting.status == SessionStatus.CREATED

    segment = TranscriptSegment(
        session_id=meeting.id,
        sequence_number=0,
        start_ms=0,
        end_ms=1000,
    )
    db_session.add(segment)
    db_session.commit()
    db_session.refresh(segment)
    assert segment.status == SegmentStatus.PENDING

    for valid_session_status in SessionStatus:
        meeting.status = valid_session_status
        db_session.commit()

    # ORM rejects unknown session status strings.
    bad_session = MeetingSession(
        source_language="en",
        target_language="tr",
        status="paused",  # type: ignore[arg-type]
    )
    db_session.add(bad_session)
    with pytest.raises((StatementError, LookupError, ValueError)):
        db_session.commit()
    db_session.rollback()

    # Database CHECK constraint also rejects invalid statuses via raw SQL.
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO meeting_sessions "
                "(id, source_language, target_language, status) "
                "VALUES (:id, 'en', 'tr', 'paused')"
            ),
            {"id": str(uuid.uuid4())},
        )
        db_session.commit()
    db_session.rollback()

    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO transcript_segments "
                "(id, session_id, sequence_number, start_ms, end_ms, status) "
                "VALUES (:id, :sid, 1, 0, 100, 'unknown')"
            ),
            {"id": str(uuid.uuid4()), "sid": meeting.id},
        )
        db_session.commit()
    db_session.rollback()


def test_unique_session_sequence_constraint(db_session: Session) -> None:
    """Duplicate sequence_number fails within same session but succeeds across sessions."""
    s1 = _create_session(db_session)
    s2 = _create_session(db_session)

    db_session.add(
        TranscriptSegment(
            session_id=s1.id,
            sequence_number=0,
            start_ms=0,
            end_ms=400,
        )
    )
    db_session.commit()

    # Same sequence_number in a different session is allowed.
    db_session.add(
        TranscriptSegment(
            session_id=s2.id,
            sequence_number=0,
            start_ms=0,
            end_ms=400,
        )
    )
    db_session.commit()

    # Duplicate (session_id, sequence_number) violates UNIQUE constraint.
    db_session.add(
        TranscriptSegment(
            session_id=s1.id,
            sequence_number=0,
            start_ms=500,
            end_ms=900,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


@pytest.mark.parametrize(
    ("sequence_number", "start_ms", "end_ms", "should_pass"),
    [
        (0, 0, 0, True),
        (1, 100, 500, True),
        (2, 500, 499, False),  # start_ms > end_ms
        (3, -1, 100, False),  # negative start_ms
        (-1, 0, 100, False),  # negative sequence_number
    ],
)
def test_segment_timing_and_sequence_check_constraints(
    db_session: Session,
    sequence_number: int,
    start_ms: int,
    end_ms: int,
    should_pass: bool,
) -> None:
    """Verify CHECK constraints on start_ms <= end_ms and non-negative bounds."""
    meeting = _create_session(db_session)
    seg = TranscriptSegment(
        session_id=meeting.id,
        sequence_number=sequence_number,
        start_ms=start_ms,
        end_ms=end_ms,
    )
    db_session.add(seg)

    if should_pass:
        db_session.commit()
        assert seg.id is not None
    else:
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()


@pytest.mark.parametrize(
    ("status", "error_code", "should_pass"),
    [
        (SegmentStatus.FAILED, None, False),
        (SegmentStatus.FAILED, "", False),
        (SegmentStatus.FAILED, "ASR_TIMEOUT", True),
        (SegmentStatus.SUCCESS, "ASR_TIMEOUT", False),
        (SegmentStatus.PENDING, "MT_ERROR", False),
        (SegmentStatus.SUCCESS, None, True),
        (SegmentStatus.PENDING, None, True),
        (SegmentStatus.EMPTY, "NO_SPEECH", True),
        (SegmentStatus.EMPTY, None, False),
        (SegmentStatus.EMPTY, "", False),
    ],
)
def test_failed_segment_error_code_invariant(
    db_session: Session,
    status: SegmentStatus,
    error_code: str | None,
    should_pass: bool,
) -> None:
    """Failed segments must carry a non-empty error_code; non-failed must not."""
    meeting = _create_session(db_session)
    seg = TranscriptSegment(
        session_id=meeting.id,
        sequence_number=0,
        start_ms=0,
        end_ms=1000,
        original_text="Hello" if status == SegmentStatus.SUCCESS else None,
        translated_text="Merhaba" if status == SegmentStatus.SUCCESS else None,
        status=status,
        error_code=error_code,
    )
    db_session.add(seg)

    if should_pass:
        db_session.commit()
        assert seg.status == status
        assert seg.error_code == error_code
    else:
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()


def test_on_delete_cascade_orm_and_raw_sql(db_session: Session) -> None:
    """Deleting a MeetingSession removes its TranscriptSegments via ORM and raw SQL."""
    s_orm = _create_session(db_session)
    s_sql = _create_session(db_session)

    db_session.add_all(
        [
            TranscriptSegment(
                session_id=s_orm.id,
                sequence_number=0,
                start_ms=0,
                end_ms=250,
            ),
            TranscriptSegment(
                session_id=s_orm.id,
                sequence_number=1,
                start_ms=250,
                end_ms=500,
            ),
            TranscriptSegment(
                session_id=s_sql.id,
                sequence_number=0,
                start_ms=0,
                end_ms=300,
            ),
        ]
    )
    db_session.commit()

    # 1) ORM delete
    db_session.delete(s_orm)
    db_session.commit()
    remaining_orm = db_session.scalars(
        select(TranscriptSegment).where(TranscriptSegment.session_id == s_orm.id)
    ).all()
    assert remaining_orm == []

    # 2) Direct SQL DELETE verifies database-level ON DELETE CASCADE (PRAGMA foreign_keys=ON)
    db_session.execute(
        text("DELETE FROM meeting_sessions WHERE id = :sid"),
        {"sid": s_sql.id},
    )
    db_session.commit()
    remaining_sql = db_session.scalars(
        select(TranscriptSegment).where(TranscriptSegment.session_id == s_sql.id)
    ).all()
    assert remaining_sql == []


def test_get_database_url_env_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify DATABASE_URL fallback to SQLite default and custom URL passthrough."""
    monkeypatch.setattr(db_config, "load_dotenv", lambda **_kwargs: False)

    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert get_database_url() == DEFAULT_DATABASE_URL

    monkeypatch.setenv("DATABASE_URL", "   ")
    assert get_database_url() == DEFAULT_DATABASE_URL

    pg_url = "postgresql+psycopg://postgres:secret@localhost:5432/meeting_assistant"  # pragma: allowlist secret
    monkeypatch.setenv("DATABASE_URL", pg_url)
    assert get_database_url() == pg_url

    sqlite_url = "sqlite:///./custom.db"
    monkeypatch.setenv("DATABASE_URL", sqlite_url)
    assert get_database_url() == sqlite_url
