"""Tests for streaming transcript export (txt, md, json, srt) and security guards."""

from __future__ import annotations

import logging
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.database import create_db_engine, create_session_factory, get_db
from app.main_secure import create_app
from app.models import Base, SegmentStatus
from app.repositories import SegmentRepository
from app.schemas import TranscriptResponse
from app.security import SESSION_TOKEN_HEADER
from app.services.export import (
    FAILED_SEGMENT_MARKER,
    ExportFormat,
    SrtTrack,
    build_safe_export_filename,
)


@pytest.fixture()
def export_env() -> Iterator[tuple[TestClient, object]]:
    """Provide a TestClient and session factory wired to in-memory SQLite."""
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    settings = Settings(
        _env_file=None,
        app_env="test",
        cors_origins=["https://frontend.example.com"],
        rate_limit_enabled=False,
        app_secret_key=SecretStr("test-export-signing-key-value-123"),
    )
    app = create_app(settings=settings)

    def override_get_db() -> Iterator[Session]:
        db = session_factory()
        try:
            yield db
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, session_factory
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _create_session(client: TestClient) -> tuple[str, str]:
    resp = client.post(
        "/api/sessions",
        json={"source_language": "en", "target_language": "tr"},
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["session_id"], data["session_token"]


def _seed_sample_segments(session_factory, session_id: str) -> None:
    with session_factory() as db:
        seg_repo = SegmentRepository(db)
        seg_repo.add_segment(
            session_id,
            start_ms=0,
            end_ms=2500,
            original_text="Good morning team.",
            translated_text="Günaydın ekip.",
            status=SegmentStatus.SUCCESS,
        )
        seg_repo.add_segment(
            session_id,
            start_ms=2500,
            end_ms=65120,
            original_text="Let us review the metrics.",
            translated_text="Metrikleri gözden geçirelim.",
            status=SegmentStatus.SUCCESS,
        )


def test_export_all_four_formats_for_populated_session(export_env) -> None:
    """GET /api/sessions/{id}/export produces valid txt, md, json, and srt outputs."""
    client, session_factory = export_env
    sid, token = _create_session(client)
    _seed_sample_segments(session_factory, sid)
    headers = {SESSION_TOKEN_HEADER: token}

    # 1) TXT
    txt_resp = client.get(
        f"/api/sessions/{sid}/export?format=txt", headers=headers
    )
    assert txt_resp.status_code == 200
    assert txt_resp.headers["content-type"].startswith("text/plain")
    assert (
        txt_resp.headers["content-disposition"]
        == f'attachment; filename="transcript-{sid}.txt"'
    )
    assert txt_resp.headers["cache-control"] == "no-store"
    assert txt_resp.headers["x-content-type-options"] == "nosniff"
    assert "[00:00:00.000 - 00:00:02.500]" in txt_resp.text
    assert "[00:00:02.500 - 00:01:05.120]" in txt_resp.text
    assert "Good morning team." in txt_resp.text
    assert "Günaydın ekip." in txt_resp.text

    # 2) MD
    md_resp = client.get(
        f"/api/sessions/{sid}/export?format=md", headers=headers
    )
    assert md_resp.status_code == 200
    assert md_resp.headers["content-type"].startswith("text/markdown")
    assert (
        md_resp.headers["content-disposition"]
        == f'attachment; filename="transcript-{sid}.md"'
    )
    assert "# Meeting Transcript" in md_resp.text
    assert "### #1 `00:00:00.000 - 00:00:02.500`" in md_resp.text
    assert "Metrikleri gözden geçirelim." in md_resp.text

    # 3) JSON (aligned with TranscriptResponse schema)
    json_resp = client.get(
        f"/api/sessions/{sid}/export?format=json", headers=headers
    )
    assert json_resp.status_code == 200
    assert json_resp.headers["content-type"].startswith("application/json")
    assert (
        json_resp.headers["content-disposition"]
        == f'attachment; filename="transcript-{sid}.json"'
    )
    parsed = TranscriptResponse.model_validate(json_resp.json())
    assert parsed.session_id == sid
    assert [s.sequence_number for s in parsed.segments] == [1, 2]
    assert parsed.segments[0].original_text == "Good morning team."
    assert parsed.segments[1].translated_text == "Metrikleri gözden geçirelim."

    # 4) SRT (both, original, translated)
    srt_both = client.get(
        f"/api/sessions/{sid}/export?format=srt", headers=headers
    )
    assert srt_both.status_code == 200
    assert srt_both.headers["content-type"].startswith("application/x-subrip")
    assert (
        srt_both.headers["content-disposition"]
        == f'attachment; filename="transcript-{sid}.srt"'
    )
    assert "1\n00:00:00,000 --> 00:00:02,500\n[en] Good morning team.\n[tr] Günaydın ekip." in srt_both.text
    assert "2\n00:00:02,500 --> 00:01:05,120\n" in srt_both.text

    srt_orig = client.get(
        f"/api/sessions/{sid}/export?format=srt&srt_track=original",
        headers=headers,
    )
    assert srt_orig.status_code == 200
    assert (
        srt_orig.headers["content-disposition"]
        == f'attachment; filename="transcript-{sid}-original.srt"'
    )
    assert "Good morning team." in srt_orig.text
    assert "Günaydın ekip." not in srt_orig.text

    srt_trans = client.get(
        f"/api/sessions/{sid}/export?format=srt&srt_track=translated",
        headers=headers,
    )
    assert srt_trans.status_code == 200
    assert (
        srt_trans.headers["content-disposition"]
        == f'attachment; filename="transcript-{sid}-translated.srt"'
    )
    assert "Günaydın ekip." in srt_trans.text
    assert "Good morning team." not in srt_trans.text


def test_export_empty_session_across_all_formats(export_env) -> None:
    """Exporting a session with zero segments succeeds cleanly in all 4 formats."""
    client, _sf = export_env
    sid, token = _create_session(client)
    headers = {SESSION_TOKEN_HEADER: token}

    txt_resp = client.get(f"/api/sessions/{sid}/export?format=txt", headers=headers)
    assert txt_resp.status_code == 200
    assert "(No transcript segments)" in txt_resp.text

    md_resp = client.get(f"/api/sessions/{sid}/export?format=md", headers=headers)
    assert md_resp.status_code == 200
    assert "_No transcript segments._" in md_resp.text

    json_resp = client.get(f"/api/sessions/{sid}/export?format=json", headers=headers)
    assert json_resp.status_code == 200
    assert json_resp.json()["segments"] == []

    srt_resp = client.get(f"/api/sessions/{sid}/export?format=srt", headers=headers)
    assert srt_resp.status_code == 200
    assert srt_resp.text == ""


def test_export_explicitly_marks_failed_and_pending_segments(export_env) -> None:
    """Failed segments are explicitly marked '[çeviri başarısız]' in all 4 formats."""
    client, session_factory = export_env
    sid, token = _create_session(client)

    with session_factory() as db:
        seg_repo = SegmentRepository(db)
        seg_repo.add_segment(
            sid,
            start_ms=0,
            end_ms=1000,
            original_text="Works fine.",
            translated_text="İyi çalışıyor.",
            status=SegmentStatus.SUCCESS,
        )
        # ASR succeeded, MT failed
        seg_repo.add_segment(
            sid,
            start_ms=1000,
            end_ms=2500,
            original_text="Translation timed out.",
            translated_text=None,
            status=SegmentStatus.FAILED,
            error_code="MT_TIMEOUT",
        )
        # Complete ASR failure
        seg_repo.add_segment(
            sid,
            start_ms=2500,
            end_ms=4000,
            original_text=None,
            translated_text=None,
            status=SegmentStatus.FAILED,
            error_code="ASR_ERROR",
        )
        # Pending segment
        seg_repo.add_segment(
            sid,
            start_ms=4000,
            end_ms=5000,
            status=SegmentStatus.PENDING,
        )

    headers = {SESSION_TOKEN_HEADER: token}

    for fmt in ("txt", "md"):
        resp = client.get(f"/api/sessions/{sid}/export?format={fmt}", headers=headers)
        assert resp.status_code == 200
        assert FAILED_SEGMENT_MARKER in resp.text
        assert "MT_TIMEOUT" in resp.text
        assert "ASR_ERROR" in resp.text
        assert "[işleniyor]" in resp.text

    json_resp = client.get(f"/api/sessions/{sid}/export?format=json", headers=headers)
    assert json_resp.status_code == 200
    segs = json_resp.json()["segments"]
    assert segs[1]["status"] == "failed"
    assert segs[1]["error_code"] == "MT_TIMEOUT"
    assert segs[1]["display_warning"] == FAILED_SEGMENT_MARKER
    assert segs[2]["status"] == "failed"
    assert segs[2]["display_warning"] == FAILED_SEGMENT_MARKER
    assert "display_warning" not in segs[0]

    for track in ("both", "original", "translated"):
        srt_resp = client.get(
            f"/api/sessions/{sid}/export?format=srt&srt_track={track}",
            headers=headers,
        )
        assert srt_resp.status_code == 200
        assert FAILED_SEGMENT_MARKER in srt_resp.text
        assert "MT_TIMEOUT" in srt_resp.text
        assert "ASR_ERROR" in srt_resp.text


def test_export_enforces_ownership_and_validates_query_params(export_env) -> None:
    """Missing/wrong tokens return 403, unknown sessions 404, invalid queries 422."""
    client, _sf = export_env
    sid_a, token_a = _create_session(client)
    _sid_b, token_b = _create_session(client)

    for bad_headers in (
        {},
        {SESSION_TOKEN_HEADER: ""},
        {SESSION_TOKEN_HEADER: "wrong-token"},
        {SESSION_TOKEN_HEADER: token_b},
    ):
        resp = client.get(
            f"/api/sessions/{sid_a}/export?format=txt", headers=bad_headers
        )
        assert resp.status_code == 403
        assert resp.json()["error_code"] == "SESSION_FORBIDDEN"

    unknown_resp = client.get(
        f"/api/sessions/{uuid.uuid4()}/export?format=txt",
        headers={SESSION_TOKEN_HEADER: token_a},
    )
    assert unknown_resp.status_code == 404
    assert unknown_resp.json()["error_code"] == "SESSION_NOT_FOUND"

    bad_fmt = client.get(
        f"/api/sessions/{sid_a}/export?format=pdf",
        headers={SESSION_TOKEN_HEADER: token_a},
    )
    assert bad_fmt.status_code == 422
    assert bad_fmt.json()["error_code"] == "UNSUPPORTED_EXPORT_FORMAT"

    bad_track = client.get(
        f"/api/sessions/{sid_a}/export?format=srt&srt_track=invalid",
        headers={SESSION_TOKEN_HEADER: token_a},
    )
    assert bad_track.status_code == 422
    assert bad_track.json()["error_code"] == "INVALID_SRT_TRACK"


def test_export_filename_sanitization_and_zero_disk_persistence(
    export_env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Export filenames reject injection and exports create zero files on disk."""
    sanitized = build_safe_export_filename(
        '../../evil"\r\nX-Inject: 1', ExportFormat.TXT
    )
    assert sanitized == "transcript-evilX-Inject1.txt"
    assert "/" not in sanitized and "\\" not in sanitized and '"' not in sanitized
    assert build_safe_export_filename("abc-123", ExportFormat.SRT, SrtTrack.ORIGINAL) == (
        "transcript-abc-123-original.srt"
    )

    client, session_factory = export_env
    sid, token = _create_session(client)
    _seed_sample_segments(session_factory, sid)
    headers = {SESSION_TOKEN_HEADER: token}

    # Isolate temp directory and verify zero files are created during exports.
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    for fmt in ("txt", "md", "json", "srt"):
        resp = client.get(
            f"/api/sessions/{sid}/export?format={fmt}", headers=headers
        )
        assert resp.status_code == 200

    assert list(tmp_path.iterdir()) == []


def test_export_logs_no_transcript_or_token_and_exposes_cors_header(
    export_env, caplog: pytest.LogCaptureFixture
) -> None:
    """Export logs only metadata and exposes Content-Disposition over CORS."""
    client, session_factory = export_env
    sid, token = _create_session(client)
    sentinel_orig = "EXPORT_SECRET_ORIGINAL_TEXT_3344"
    sentinel_trans = "EXPORT_GIZLI_CEVIRI_METNI_5566"

    with session_factory() as db:
        SegmentRepository(db).add_segment(
            sid,
            start_ms=0,
            end_ms=900,
            original_text=sentinel_orig,
            translated_text=sentinel_trans,
            status=SegmentStatus.SUCCESS,
        )

    caplog.set_level(logging.DEBUG)
    resp = client.get(
        f"/api/sessions/{sid}/export?format=txt",
        headers={
            SESSION_TOKEN_HEADER: token,
            "Origin": "https://frontend.example.com",
        },
    )
    assert resp.status_code == 200
    assert (
        resp.headers.get("access-control-allow-origin")
        == "https://frontend.example.com"
    )
    assert "Content-Disposition" in (
        resp.headers.get("access-control-expose-headers") or ""
    )

    assert any(rec.name == "app.api.secure_sessions" for rec in caplog.records)
    log_dump = caplog.text + "\n" + "\n".join(
        f"{rec.getMessage()} {rec.args!r}" for rec in caplog.records
    )
    assert token not in log_dump
    assert sentinel_orig not in log_dump
    assert sentinel_trans not in log_dump
