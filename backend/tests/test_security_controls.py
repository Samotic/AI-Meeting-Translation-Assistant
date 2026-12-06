"""Security and access-control tests (ownership, validation, CORS, rate limit, logs)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.core.config import ConfigurationError, Settings
from app.db.database import create_db_engine, create_session_factory, get_db
from app.main_secure import create_app
from app.models import Base, MeetingSession
from app.security import (
    SESSION_TOKEN_HEADER,
    SensitiveDataFilter,
    SlidingWindowRateLimiter,
    hash_session_token,
)


def _build_test_app(
    *,
    max_upload_mb: int = 1,
    max_segment_duration_ms: int = 10_000,
    cors_origins: list[str] | None = None,
    rate_limit_enabled: bool = False,
    rate_limit_per_minute: int = 60,
    rate_limiter: SlidingWindowRateLimiter | None = None,
):
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    settings = Settings(
        _env_file=None,
        app_env="test",
        max_upload_mb=max_upload_mb,
        max_segment_duration_ms=max_segment_duration_ms,
        cors_origins=cors_origins or ["https://frontend.example.com"],
        allowed_languages=["en", "tr"],
        rate_limit_enabled=rate_limit_enabled,
        rate_limit_per_minute=rate_limit_per_minute,
        app_secret_key=SecretStr("test-suite-signing-key-value-1234"),
    )

    app = create_app(settings=settings, rate_limiter=rate_limiter)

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
    return app, engine, session_factory


@pytest.fixture()
def secured_env() -> Iterator[tuple[TestClient, Engine, object]]:
    """Provide a TestClient backed by an isolated in-memory database."""
    app, engine, session_factory = _build_test_app()
    try:
        with TestClient(app) as client:
            yield client, engine, session_factory
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _create_session_via_api(
    client: TestClient, *, source: str = "en", target: str = "tr"
) -> tuple[str, str]:
    resp = client.post(
        "/api/sessions",
        json={"source_language": source, "target_language": target},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return body["session_id"], body["session_token"]


def test_session_ownership_enforces_hashed_token_across_all_routes(
    secured_env,
) -> None:
    """Missing, wrong, or cross-session tokens return 403; valid token succeeds; unknown returns 404."""
    client, _engine, session_factory = secured_env

    sid_a, token_a = _create_session_via_api(client)
    sid_b, token_b = _create_session_via_api(client)
    assert token_a != token_b

    # DB must persist only the SHA-256 hash, never the plaintext token.
    with session_factory() as db:
        stored = db.get(MeetingSession, sid_a)
        assert stored is not None
        assert stored.token_hash == hash_session_token(token_a)
        assert stored.token_hash != token_a

    # GET /api/sessions/{id} must never expose session_token or token_hash.
    meta_resp = client.get(
        f"/api/sessions/{sid_a}", headers={SESSION_TOKEN_HEADER: token_a}
    )
    assert meta_resp.status_code == 200
    assert "session_token" not in meta_resp.json()
    assert "token_hash" not in meta_resp.json()

    # Check 403 when token is missing, invalid, or belongs to another session.
    bad_header_cases = [
        {},
        {SESSION_TOKEN_HEADER: ""},
        {SESSION_TOKEN_HEADER: "wrong-token-value"},
        {SESSION_TOKEN_HEADER: token_b},
    ]
    for headers in bad_header_cases:
        assert (
            client.get(f"/api/sessions/{sid_a}", headers=headers).status_code == 403
        )
        assert (
            client.get(f"/api/sessions/{sid_a}/transcript", headers=headers).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/sessions/{sid_a}/segments",
                headers=headers,
                data={"start_ms": "0", "end_ms": "500"},
                files={"audio": ("clip.wav", b"RIFF0000", "audio/wav")},
            ).status_code
            == 403
        )
        assert (
            client.post(f"/api/sessions/{sid_a}/finish", headers=headers).status_code
            == 403
        )
        del_resp = client.delete(f"/api/sessions/{sid_a}", headers=headers)
        assert del_resp.status_code == 403
        assert del_resp.json() == {
            "error_code": "SESSION_FORBIDDEN",
            "message": "Missing or invalid session token.",
        }

    # Unknown session with non-empty token returns 404; without token returns 403.
    missing_sid = str(uuid.uuid4())
    assert client.get(f"/api/sessions/{missing_sid}").status_code == 403
    missing_resp = client.get(
        f"/api/sessions/{missing_sid}", headers={SESSION_TOKEN_HEADER: token_a}
    )
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error_code"] == "SESSION_NOT_FOUND"

    # Valid owner token completes segment upload, transcript read, finish, and delete.
    owner_headers = {SESSION_TOKEN_HEADER: token_a}
    seg_resp = client.post(
        f"/api/sessions/{sid_a}/segments",
        headers=owner_headers,
        data={
            "start_ms": "0",
            "end_ms": "1200",
            "original_text": "Hello",
            "translated_text": "Merhaba",
        },
        files={"audio": ("clip.wav", b"RIFF1234", "audio/wav")},
    )
    assert seg_resp.status_code == 201
    assert seg_resp.json()["sequence_number"] == 1

    tr_resp = client.get(f"/api/sessions/{sid_a}/transcript", headers=owner_headers)
    assert tr_resp.status_code == 200
    assert len(tr_resp.json()["segments"]) == 1

    fin_resp = client.post(f"/api/sessions/{sid_a}/finish", headers=owner_headers)
    assert fin_resp.status_code == 200
    assert fin_resp.json()["status"] == "finished"

    del_ok = client.delete(f"/api/sessions/{sid_a}", headers=owner_headers)
    assert del_ok.status_code == 204


def test_input_validation_languages_mime_size_empty_and_duration() -> None:
    """Validate language allowlist, audio MIME types, empty/oversized uploads, and duration."""
    app, engine, _sf = _build_test_app(
        max_upload_mb=1, max_segment_duration_ms=5_000
    )
    try:
        with TestClient(app) as client:
            # Invalid / unsupported languages and identical pair
            for payload in (
                {"source_language": "fr", "target_language": "tr"},
                {"source_language": "en", "target_language": "de"},
                {"source_language": "en", "target_language": "en"},
            ):
                resp = client.post("/api/sessions", json=payload)
                assert resp.status_code == 422
                assert resp.json()["error_code"] == "INVALID_LANGUAGE"

            sid, token = _create_session_via_api(client, source="EN", target="TR")
            headers = {SESSION_TOKEN_HEADER: token}

            # Disallowed MIME types -> 415
            for bad_mime in ("text/plain", "application/octet-stream", "video/mp4"):
                resp = client.post(
                    f"/api/sessions/{sid}/segments",
                    headers=headers,
                    data={"start_ms": "0", "end_ms": "500"},
                    files={"audio": ("bad.bin", b"1234", bad_mime)},
                )
                assert resp.status_code == 415
                assert resp.json()["error_code"] == "UNSUPPORTED_AUDIO_MIME_TYPE"

            # Empty audio payload -> 400
            empty_resp = client.post(
                f"/api/sessions/{sid}/segments",
                headers=headers,
                data={"start_ms": "0", "end_ms": "500"},
                files={"audio": ("empty.wav", b"", "audio/wav")},
            )
            assert empty_resp.status_code == 400
            assert empty_resp.json()["error_code"] == "EMPTY_AUDIO_UPLOAD"

            # Oversized upload (> 1 MiB) -> 413
            oversized = b"x" * (1024 * 1024 + 1)
            big_resp = client.post(
                f"/api/sessions/{sid}/segments",
                headers=headers,
                data={"start_ms": "0", "end_ms": "500"},
                files={"audio": ("big.wav", oversized, "audio/wav")},
            )
            assert big_resp.status_code == 413
            assert big_resp.json()["error_code"] == "AUDIO_FILE_TOO_LARGE"

            # Duration exceeding max_segment_duration_ms -> 422
            long_resp = client.post(
                f"/api/sessions/{sid}/segments",
                headers=headers,
                data={"start_ms": "0", "end_ms": "5001"},
                files={"audio": ("ok.wav", b"RIFF1234", "audio/wav")},
            )
            assert long_resp.status_code == 422
            assert long_resp.json()["error_code"] == "SEGMENT_DURATION_EXCEEDED"

            # Allowed MIME with codec parameters succeeds
            codec_resp = client.post(
                f"/api/sessions/{sid}/segments",
                headers=headers,
                data={"start_ms": "0", "end_ms": "1500"},
                files={"audio": ("chunk.webm", b"WEBM1234", "audio/webm;codecs=opus")},
            )
            assert codec_resp.status_code == 201
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_strict_cors_blocks_wildcard_and_disallowed_origins() -> None:
    """CORS allows only configured origins and rejects '*' in all environments."""
    with pytest.raises(ConfigurationError, match="Wildcard CORS"):
        Settings(
            _env_file=None,
            app_env="development",
            app_secret_key=SecretStr("dev-secret-key-value-12345"),
            cors_origins=["*"],
        )

    app, engine, _sf = _build_test_app(cors_origins=["https://allowed.example.com"])
    try:
        with TestClient(app) as client:
            ok_preflight = client.options(
                "/api/sessions",
                headers={
                    "Origin": "https://allowed.example.com",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": SESSION_TOKEN_HEADER,
                },
            )
            assert ok_preflight.status_code == 200
            assert (
                ok_preflight.headers.get("access-control-allow-origin")
                == "https://allowed.example.com"
            )
            assert ok_preflight.headers.get("access-control-allow-origin") != "*"

            bad_preflight = client.options(
                "/api/sessions",
                headers={
                    "Origin": "https://evil.example.net",
                    "Access-Control-Request-Method": "POST",
                },
            )
            assert "access-control-allow-origin" not in bad_preflight.headers
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_rate_limiter_returns_429_and_resets_after_window() -> None:
    """Exceeding rate limit returns 429 RATE_LIMIT_EXCEEDED with Retry-After header."""
    fake_now = [1000.0]
    limiter = SlidingWindowRateLimiter(
        max_requests=3, window_seconds=60, clock=lambda: fake_now[0]
    )
    app, engine, _sf = _build_test_app(
        rate_limit_enabled=True, rate_limiter=limiter
    )
    try:
        with TestClient(app) as client:
            for _ in range(3):
                resp = client.post(
                    "/api/sessions",
                    json={"source_language": "en", "target_language": "tr"},
                )
                assert resp.status_code == 201

            blocked = client.post(
                "/api/sessions",
                json={"source_language": "en", "target_language": "tr"},
            )
            assert blocked.status_code == 429
            assert blocked.json()["error_code"] == "RATE_LIMIT_EXCEEDED"
            assert int(blocked.headers["Retry-After"]) >= 1

            # Advance clock past the 60-second sliding window.
            fake_now[0] += 61.0
            recovered = client.post(
                "/api/sessions",
                json={"source_language": "en", "target_language": "tr"},
            )
            assert recovered.status_code == 201
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_sensitive_data_filter_and_api_log_hygiene(
    secured_env, caplog: pytest.LogCaptureFixture
) -> None:
    """Logging filter redacts transcript text, tokens, and raw audio while keeping metadata."""
    log_filter = SensitiveDataFilter()
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=(
            "session_id=%s status=%s duration_ms=%d "
            "X-Session-Token: secret-tok-123 original_text='Secret text' "
            "translated_text='Gizli metin' bytes=%r"
        ),
        args=("sess-1", "success", 42, b"RAW_AUDIO_BYTES_991"),
        exc_info=None,
    )
    record.session_token = "raw-extra-token"  # type: ignore[attr-defined]
    record.original_text = "extra transcript"  # type: ignore[attr-defined]

    assert log_filter.filter(record) is True
    rendered = record.getMessage()
    assert "sess-1" in rendered
    assert "success" in rendered
    assert "42" in rendered
    assert "secret-tok-123" not in rendered
    assert "Secret text" not in rendered
    assert "Gizli metin" not in rendered
    assert "RAW_AUDIO_BYTES_991" not in rendered
    assert "<redacted-bytes len=19>" in rendered
    assert record.session_token == "[REDACTED]"  # type: ignore[attr-defined]
    assert record.original_text == "[REDACTED]"  # type: ignore[attr-defined]

    # End-to-end API flow log inspection at DEBUG level.
    client, _engine, _sf = secured_env
    caplog.set_level(logging.DEBUG)

    sid, token = _create_session_via_api(client)
    sentinel_orig = "TOP_SECRET_MEETING_PHRASE_4455"
    sentinel_trans = "COK_GIZLI_TOPLANTI_IFADESI_5566"
    sentinel_audio = b"BINARY_RAW_AUDIO_PAYLOAD_6677"

    seg_resp = client.post(
        f"/api/sessions/{sid}/segments",
        headers={SESSION_TOKEN_HEADER: token},
        data={
            "start_ms": "0",
            "end_ms": "900",
            "original_text": sentinel_orig,
            "translated_text": sentinel_trans,
        },
        files={"audio": ("clip.wav", sentinel_audio, "audio/wav")},
    )
    assert seg_resp.status_code == 201
    assert (
        client.get(
            f"/api/sessions/{sid}/transcript",
            headers={SESSION_TOKEN_HEADER: token},
        ).status_code
        == 200
    )

    assert any(rec.name.startswith("app.") for rec in caplog.records)
    log_dump = caplog.text + "\n" + "\n".join(
        f"{rec.getMessage()} {rec.args!r}" for rec in caplog.records
    )
    assert token not in log_dump
    assert sentinel_orig not in log_dump
    assert sentinel_trans not in log_dump
    assert "BINARY_RAW_AUDIO_PAYLOAD_6677" not in log_dump


def test_standard_error_format_hides_stack_traces() -> None:
    """Unhandled exceptions return standard 500 JSON without stack traces or secrets."""
    app, engine, _sf = _build_test_app()
    crash_router = APIRouter()

    @crash_router.get("/api/test-boom")
    def _boom() -> None:
        raise RuntimeError("internal database path C:/secret/trace detail")

    app.include_router(crash_router)

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            resp = client.get("/api/test-boom")
            assert resp.status_code == 500
            assert resp.json() == {
                "error_code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected internal error occurred.",
            }
            assert "Traceback" not in resp.text
            assert "RuntimeError" not in resp.text
            assert "C:/secret/trace" not in resp.text
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
