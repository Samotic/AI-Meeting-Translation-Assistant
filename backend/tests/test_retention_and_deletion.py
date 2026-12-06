"""Tests for hard-delete API, retention purge CLI, ephemeral audio, and log hygiene."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import tempfile
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db import config as db_config
from app.db.config import DEFAULT_RETENTION_DAYS, get_retention_days
from app.db.database import create_db_engine, create_session_factory, get_db
from app.main_secure import create_app
from app.models import (
    Base,
    MeetingSession,
    SegmentStatus,
    SessionStatus,
    TranscriptSegment,
)
from app.repositories import SegmentRepository, SessionRepository
from app.services.storage import in_memory_audio_buffer, temporary_audio_file

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"


@pytest.fixture()
def mem_engine() -> Iterator[Engine]:
    """Create an isolated in-memory SQLite engine with schema applied."""
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def mem_session_factory(mem_engine: Engine):
    """Create a session factory bound to the in-memory SQLite engine."""
    return create_session_factory(mem_engine)


@pytest.fixture()
def mem_db(mem_session_factory) -> Iterator[Session]:
    """Provide a scoped SQLAlchemy Session backed by in-memory SQLite."""
    db = mem_session_factory()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def api_client(mem_session_factory) -> Iterator[TestClient]:
    """Create a FastAPI TestClient wired to the isolated in-memory database."""
    app = create_app()

    def override_get_db() -> Iterator[Session]:
        db = mem_session_factory()
        try:
            yield db
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_delete_session_endpoint_removes_segments_and_returns_404_on_second_call(
    api_client: TestClient, mem_session_factory
) -> None:
    """DELETE /api/sessions/{id} hard-deletes session + segments; repeat call returns 404."""
    with mem_session_factory() as db:
        s_repo = SessionRepository(db)
        seg_repo = SegmentRepository(db)
        meeting, token = s_repo.create_session_with_token(
            source_language="en", target_language="tr"
        )
        seg_repo.add_segment(
            meeting.id,
            start_ms=0,
            end_ms=600,
            original_text="Confidential quote",
            translated_text="Gizli ifade",
            status=SegmentStatus.SUCCESS,
        )
        seg_repo.add_segment(
            meeting.id,
            start_ms=600,
            end_ms=1200,
            original_text="Second line",
            translated_text="İkinci satır",
            status=SegmentStatus.SUCCESS,
        )
        session_id = meeting.id

    headers = {"X-Session-Token": token}
    first_resp = api_client.delete(f"/api/sessions/{session_id}", headers=headers)
    assert first_resp.status_code == 204
    assert first_resp.content == b""

    with mem_session_factory() as verifier:
        assert verifier.get(MeetingSession, session_id) is None
        remaining_segments = verifier.scalars(
            select(TranscriptSegment).where(TranscriptSegment.session_id == session_id)
        ).all()
        assert remaining_segments == []

    second_resp = api_client.delete(f"/api/sessions/{session_id}", headers=headers)
    assert second_resp.status_code == 404
    assert second_resp.json()["error_code"] == "SESSION_NOT_FOUND"

    never_existed_resp = api_client.delete(
        f"/api/sessions/{uuid.uuid4()}", headers=headers
    )
    assert never_existed_resp.status_code == 404
    assert never_existed_resp.json()["error_code"] == "SESSION_NOT_FOUND"


def test_purge_expired_sessions_deletes_only_expired_finished_sessions(
    mem_db: Session, mem_session_factory
) -> None:
    """purge_expired_sessions deletes finished sessions at/past cutoff and keeps others."""
    now = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)

    expired = MeetingSession(
        source_language="en",
        target_language="tr",
        status=SessionStatus.FINISHED,
        created_at=now - timedelta(days=9),
        ended_at=now - timedelta(days=8),
    )
    exact_boundary = MeetingSession(
        source_language="en",
        target_language="tr",
        status=SessionStatus.FINISHED,
        created_at=now - timedelta(days=8),
        ended_at=now - timedelta(days=7),
    )
    recent_finished = MeetingSession(
        source_language="en",
        target_language="tr",
        status=SessionStatus.FINISHED,
        created_at=now - timedelta(days=3),
        ended_at=now - timedelta(days=2),
    )
    old_active = MeetingSession(
        source_language="tr",
        target_language="en",
        status=SessionStatus.ACTIVE,
        created_at=now - timedelta(days=15),
        ended_at=None,
    )
    old_created = MeetingSession(
        source_language="tr",
        target_language="en",
        status=SessionStatus.CREATED,
        created_at=now - timedelta(days=20),
        ended_at=None,
    )

    mem_db.add_all(
        [expired, exact_boundary, recent_finished, old_active, old_created]
    )
    mem_db.flush()

    for idx, parent in enumerate(
        [expired, exact_boundary, recent_finished, old_active, old_created], start=1
    ):
        mem_db.add(
            TranscriptSegment(
                session_id=parent.id,
                sequence_number=idx,
                start_ms=0,
                end_ms=500,
                original_text=f"Segment for {parent.id}",
                translated_text=f"Çeviri {parent.id}",
                status=SegmentStatus.SUCCESS,
            )
        )
    mem_db.commit()

    repo = SessionRepository(mem_db)

    dry = repo.purge_expired_sessions(retention_days=7, now=now, dry_run=True)
    assert dry.matched_count == 2
    assert dry.purged_count == 0
    assert dry.dry_run is True

    result = repo.purge_expired_sessions(retention_days=7, now=now, dry_run=False)
    assert result.matched_count == 2
    assert result.purged_count == 2
    assert result.retention_days == 7
    assert result.dry_run is False

    with mem_session_factory() as verifier:
        remaining_ids = set(verifier.scalars(select(MeetingSession.id)).all())
        assert remaining_ids == {recent_finished.id, old_active.id, old_created.id}

        remaining_seg_session_ids = set(
            verifier.scalars(select(TranscriptSegment.session_id)).all()
        )
        assert remaining_seg_session_ids == {
            recent_finished.id,
            old_active.id,
            old_created.id,
        }


def test_cli_purge_expired_end_to_end_subprocess(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """python -m app.cli purge_expired purges expired DB records via subprocess."""
    db_file = tmp_path / "cli_retention.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    monkeypatch.setenv("DATABASE_URL", db_url)
    cfg = Config(str(ALEMBIC_INI))
    command.upgrade(cfg, "head")

    now = datetime.now(timezone.utc)
    engine = create_db_engine(db_url)
    try:
        session_factory = create_session_factory(engine)
        with session_factory() as db:
            expired = MeetingSession(
                source_language="en",
                target_language="tr",
                status=SessionStatus.FINISHED,
                created_at=now - timedelta(days=11),
                ended_at=now - timedelta(days=10),
            )
            fresh = MeetingSession(
                source_language="en",
                target_language="tr",
                status=SessionStatus.FINISHED,
                created_at=now - timedelta(days=2),
                ended_at=now - timedelta(days=1),
            )
            db.add_all([expired, fresh])
            db.flush()
            db.add_all(
                [
                    TranscriptSegment(
                        session_id=expired.id,
                        sequence_number=1,
                        start_ms=0,
                        end_ms=400,
                        original_text="Expired meeting text",
                        translated_text="Süresi dolmuş metin",
                        status=SegmentStatus.SUCCESS,
                    ),
                    TranscriptSegment(
                        session_id=fresh.id,
                        sequence_number=1,
                        start_ms=0,
                        end_ms=400,
                        original_text="Fresh meeting text",
                        translated_text="Güncel metin",
                        status=SegmentStatus.SUCCESS,
                    ),
                ]
            )
            db.commit()
            expired_id = expired.id
            fresh_id = fresh.id
    finally:
        engine.dispose()

    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["RETENTION_DAYS"] = "7"
    env["PYTHONPATH"] = str(BACKEND_DIR)

    dry_proc = subprocess.run(
        [sys.executable, "-m", "app.cli", "purge_expired", "--dry-run"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert dry_proc.returncode == 0, dry_proc.stderr
    assert "matched=1 purged=0" in dry_proc.stdout
    assert "Expired meeting text" not in dry_proc.stdout + dry_proc.stderr

    run_proc = subprocess.run(
        [sys.executable, "-m", "app.cli", "purge_expired"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run_proc.returncode == 0, run_proc.stderr
    assert "matched=1 purged=1" in run_proc.stdout
    assert "Expired meeting text" not in run_proc.stdout + run_proc.stderr

    verifier_engine = create_db_engine(db_url)
    try:
        verifier_factory = create_session_factory(verifier_engine)
        with verifier_factory() as verifier:
            assert verifier.get(MeetingSession, expired_id) is None
            assert (
                verifier.scalars(
                    select(TranscriptSegment).where(
                        TranscriptSegment.session_id == expired_id
                    )
                ).all()
                == []
            )
            assert verifier.get(MeetingSession, fresh_id) is not None
            assert (
                len(
                    verifier.scalars(
                        select(TranscriptSegment).where(
                            TranscriptSegment.session_id == fresh_id
                        )
                    ).all()
                )
                == 1
            )
    finally:
        verifier_engine.dispose()


def test_get_retention_days_env_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify RETENTION_DAYS default fallback, valid overrides, and error cases."""
    monkeypatch.setattr(db_config, "load_dotenv", lambda **_kwargs: False)

    monkeypatch.delenv("RETENTION_DAYS", raising=False)
    assert get_retention_days() == DEFAULT_RETENTION_DAYS == 7

    monkeypatch.setenv("RETENTION_DAYS", "  ")
    assert get_retention_days() == 7

    monkeypatch.setenv("RETENTION_DAYS", "0")
    assert get_retention_days() == 0

    monkeypatch.setenv("RETENTION_DAYS", "14")
    assert get_retention_days() == 14

    for bad_value in ("-1", "abc", "3.5"):
        monkeypatch.setenv("RETENTION_DAYS", bad_value)
        with pytest.raises(ValueError):
            get_retention_days()


def test_temporary_audio_file_and_memory_buffer_cleanup() -> None:
    """temporary_audio_file always deletes temp files on normal exit and errors."""
    created_path: Path | None = None
    sample_audio = b"RIFF....WAVEfmt "

    with temporary_audio_file(sample_audio, suffix=".wav") as audio_path:
        created_path = audio_path
        assert audio_path.exists()
        assert audio_path.suffix == ".wav"
        assert audio_path.read_bytes() == sample_audio
        assert audio_path.parent.resolve() == Path(tempfile.gettempdir()).resolve()
        assert REPO_ROOT not in audio_path.parents

    assert created_path is not None
    assert not created_path.exists()

    # Exception inside the with block must still delete the temporary file.
    err_path: Path | None = None
    with pytest.raises(RuntimeError, match="asr crashed"):
        with temporary_audio_file(b"\x00\x01\x02", suffix=".pcm") as audio_path:
            err_path = audio_path
            assert audio_path.exists()
            raise RuntimeError("asr crashed")

    assert err_path is not None
    assert not err_path.exists()

    # Unsafe extensions or prefixes are rejected before creating any file.
    for bad_kwargs in (
        {"suffix": ".exe"},
        {"suffix": "../evil.wav"},
        {"prefix": "../escape_"},
    ):
        with pytest.raises(ValueError):
            with temporary_audio_file(b"data", **bad_kwargs):
                pass

    # In-memory buffer closes cleanly on exit and on exception.
    with in_memory_audio_buffer(sample_audio) as buf:
        assert buf.read() == sample_audio
        assert not buf.closed
    assert buf.closed

    with pytest.raises(RuntimeError, match="stream aborted"):
        with in_memory_audio_buffer(sample_audio) as err_buf:
            raise RuntimeError("stream aborted")
    assert err_buf.closed


def test_logs_never_contain_transcript_text_or_raw_audio(
    api_client: TestClient,
    mem_session_factory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Ensure DEBUG logs never leak transcript text or audio content."""
    sentinel_original = "CONFIDENTIAL_ORIGINAL_SECRET_PHRASE_9912"
    sentinel_translated = "GIZLI_CEVIRI_METNI_8841"
    sentinel_audio_ascii = "RAW_AUDIO_SECRET_PAYLOAD_7731"

    caplog.set_level(logging.DEBUG)

    with mem_session_factory() as db:
        s_repo = SessionRepository(db)
        seg_repo = SegmentRepository(db)

        s1, s1_token = s_repo.create_session_with_token(
            source_language="en", target_language="tr"
        )
        seg = seg_repo.add_segment(
            s1.id,
            start_ms=0,
            end_ms=1000,
            original_text=sentinel_original,
            translated_text=None,
            status=SegmentStatus.PENDING,
        )
        seg_repo.update_segment_status(
            seg.id,
            SegmentStatus.SUCCESS,
            original_text=sentinel_original,
            translated_text=sentinel_translated,
        )

        # Create an expired finished session to cover purge logging too.
        s2 = MeetingSession(
            source_language="en",
            target_language="tr",
            status=SessionStatus.FINISHED,
            created_at=datetime.now(timezone.utc) - timedelta(days=10),
            ended_at=datetime.now(timezone.utc) - timedelta(days=9),
        )
        db.add(s2)
        db.flush()
        db.add(
            TranscriptSegment(
                session_id=s2.id,
                sequence_number=1,
                start_ms=0,
                end_ms=500,
                original_text=sentinel_original,
                translated_text=sentinel_translated,
                status=SegmentStatus.SUCCESS,
            )
        )
        db.commit()

        s_repo.purge_expired_sessions(retention_days=7)
        s1_id = s1.id

    del_resp = api_client.delete(
        f"/api/sessions/{s1_id}", headers={"X-Session-Token": s1_token}
    )
    assert del_resp.status_code == 204

    with temporary_audio_file(sentinel_audio_ascii.encode("utf-8"), suffix=".wav"):
        pass

    with pytest.raises(RuntimeError, match="forced"):
        with temporary_audio_file(sentinel_audio_ascii.encode("utf-8"), suffix=".wav"):
            raise RuntimeError("forced")

    # Confirm logging actually fired during the lifecycle (not vacuously empty).
    app_logs = [rec for rec in caplog.records if rec.name.startswith("app.")]
    assert len(app_logs) >= 5

    combined_output = caplog.text + "\n" + "\n".join(
        f"{rec.getMessage()} {rec.args!r}" for rec in caplog.records
    )
    assert sentinel_original not in combined_output
    assert sentinel_translated not in combined_output
    assert sentinel_audio_ascii not in combined_output
