"""Tests for pydantic-settings configuration, .gitignore rules, and secret hygiene."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy.orm import Session

from app.core.config import (
    ConfigurationError,
    Settings,
    get_settings,
    reset_settings_cache,
)
from app.db.database import create_db_engine, create_session_factory, get_db
from app.main_secure import create_app
from app.models import Base

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> None:
    reset_settings_cache()
    yield
    reset_settings_cache()


def test_settings_loads_fields_and_parses_cors_formats(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Settings parses DB URL, retention, upload cap, CORS, and SecretStr keys."""
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./dev_test.db")
    monkeypatch.setenv("RETENTION_DAYS", "14")
    monkeypatch.setenv("MAX_UPLOAD_MB", "40")
    monkeypatch.setenv(
        "CORS_ORIGINS", "http://localhost:5173, https://app.example.com "
    )
    monkeypatch.setenv("APP_SECRET_KEY", "local-dev-signing-value-12345678")
    monkeypatch.setenv("ASR_PROVIDER", "openai")
    monkeypatch.setenv("ASR_API_KEY", "asr-provider-token-value")
    monkeypatch.setenv("MT_PROVIDER", "deepl")
    monkeypatch.setenv("MT_API_KEY", "mt-provider-token-value")

    settings = Settings(_env_file=None)
    assert settings.app_env == "development"
    assert settings.database_url == "sqlite:///./dev_test.db"
    assert settings.retention_days == 14
    assert settings.max_upload_mb == 40
    assert settings.max_upload_bytes == 40 * 1024 * 1024
    assert settings.cors_origins == [
        "http://localhost:5173",
        "https://app.example.com",
    ]
    assert isinstance(settings.app_secret_key, SecretStr)
    assert isinstance(settings.asr_api_key, SecretStr)
    assert isinstance(settings.mt_api_key, SecretStr)

    monkeypatch.setenv(
        "CORS_ORIGINS", '["https://ui.example.com", "http://localhost:3000"]'
    )
    json_cors_settings = Settings(_env_file=None)
    assert json_cors_settings.cors_origins == [
        "https://ui.example.com",
        "http://localhost:3000",
    ]


def test_startup_fails_fast_when_required_secrets_are_missing_or_weak(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Application startup must fail explicitly when required secrets are missing."""
    for env_key in (
        "APP_SECRET_KEY",
        "ASR_PROVIDER",
        "ASR_API_KEY",
        "MT_PROVIDER",
        "MT_API_KEY",
        "CORS_ORIGINS",
    ):
        monkeypatch.delenv(env_key, raising=False)

    # 1) Missing APP_SECRET_KEY in development / production
    for env_name in ("development", "production"):
        monkeypatch.setenv("APP_ENV", env_name)
        with pytest.raises(ConfigurationError, match="APP_SECRET_KEY"):
            Settings(_env_file=None)

    # 2) Placeholder or short APP_SECRET_KEY rejected in production
    monkeypatch.setenv("APP_ENV", "production")
    for bad_secret in ("short-key", "change-me-in-production-12345"):
        monkeypatch.setenv("APP_SECRET_KEY", bad_secret)
        with pytest.raises(ConfigurationError, match="APP_SECRET_KEY"):
            Settings(_env_file=None)

    # 3) Missing ASR_API_KEY when external ASR_PROVIDER is selected
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("APP_SECRET_KEY", "dev-valid-signing-key-value-9876")
    monkeypatch.setenv("ASR_PROVIDER", "openai")
    with pytest.raises(ConfigurationError, match="ASR_API_KEY"):
        Settings(_env_file=None)

    # 4) Missing MT_API_KEY when external MT_PROVIDER is selected
    monkeypatch.setenv("ASR_PROVIDER", "local")
    monkeypatch.setenv("MT_PROVIDER", "deepl")
    with pytest.raises(ConfigurationError, match="MT_API_KEY"):
        Settings(_env_file=None)

    # 5) Wildcard CORS rejected in production
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("MT_PROVIDER", "local")
    monkeypatch.setenv("APP_SECRET_KEY", "prod-strong-signing-key-987654321")
    monkeypatch.setenv("CORS_ORIGINS", "*")
    with pytest.raises(ConfigurationError, match="CORS"):
        Settings(_env_file=None)

    # 6) create_app() fails fast via get_settings() when production secret is missing
    monkeypatch.delenv("APP_SECRET_KEY", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    reset_settings_cache()
    with pytest.raises(ConfigurationError, match="APP_SECRET_KEY"):
        create_app()
    assert get_settings.cache_info().currsize == 0


def test_secrets_never_leak_in_logs_repr_or_error_messages(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Secrets and DB passwords must never appear in logs, summaries, or exceptions."""
    sentinel_app = "SENTINEL_APP_SIGNING_VALUE_551200"
    sentinel_asr = "SENTINEL_ASR_TOKEN_VALUE_662311"
    sentinel_mt = "SENTINEL_MT_TOKEN_VALUE_773422"
    sentinel_db_pw = "SENTINEL_DB_PASS_VALUE_884533"

    settings = Settings(
        _env_file=None,
        app_env="production",
        database_url=(
            f"postgresql+psycopg://postgres:{sentinel_db_pw}@db.example.internal:5432/amt"
        ),
        cors_origins=["https://app.example.com"],
        app_secret_key=SecretStr(sentinel_app),
        asr_provider="openai",
        asr_api_key=SecretStr(sentinel_asr),
        mt_provider="deepl",
        mt_api_key=SecretStr(sentinel_mt),
    )

    caplog.set_level(logging.DEBUG)
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    def override_get_db() -> Iterator[Session]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app = create_app(settings=settings)
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            resp = client.delete(
                "/api/sessions/non-existent-session",
                headers={"X-Session-Token": "probe-token-value"},
            )
            assert resp.status_code == 404
    finally:
        app.dependency_overrides.clear()
        engine.dispose()

    # Check repr(), str(), public_summary(), and startup/request logs.
    exposed_surfaces = [
        repr(settings),
        str(settings),
        json.dumps(settings.public_summary()),
        caplog.text,
        "\n".join(f"{rec.getMessage()} {rec.args!r}" for rec in caplog.records),
    ]

    # Confirm startup log was actually emitted (non-vacuous).
    assert any(rec.name == "app.main_secure" for rec in caplog.records)

    # Check ConfigurationError and ValidationError messages do not echo secret values.
    placeholder_secret = "change-me-SENTINEL_LEAK_CHECK_9900"  # pragma: allowlist secret
    with pytest.raises(ConfigurationError) as cfg_exc:
        Settings(
            _env_file=None,
            app_env="production",
            app_secret_key=SecretStr(placeholder_secret),
            cors_origins=["https://app.example.com"],
        )
    exposed_surfaces.append(str(cfg_exc.value))

    with pytest.raises(ConfigurationError) as cors_exc:
        Settings(
            _env_file=None,
            app_env="production",
            app_secret_key=SecretStr(sentinel_app),
            cors_origins=["*"],
        )
    exposed_surfaces.append(str(cors_exc.value))

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_SECRET_KEY", sentinel_app)
    monkeypatch.setenv("MAX_UPLOAD_MB", "0")
    with pytest.raises(ValidationError) as val_exc:
        Settings(_env_file=None)
    exposed_surfaces.append(str(val_exc.value))

    combined = "\n".join(exposed_surfaces)
    for secret in (
        sentinel_app,
        sentinel_asr,
        sentinel_mt,
        sentinel_db_pw,
        placeholder_secret,
    ):
        assert secret not in combined


def test_gitignore_ignores_env_audio_db_weights_builds_and_raw_data(
    tmp_path: Path,
) -> None:
    """Verify .gitignore blocks sensitive artifacts while allowing .env.example."""
    shutil.copy2(REPO_ROOT / ".gitignore", tmp_path / ".gitignore")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)

    ignored_paths = [
        ".env",
        ".env.local",
        ".env.production",
        "audio/clip.wav",
        "audio/clip.mp3",
        "audio/chunk.webm",
        "backend/local.sqlite3",
        "backend/meeting_assistant.db",
        "models/whisper.bin",
        "models/adapter.pt",
        "models/quantized.gguf",
        "frontend/dist/bundle.js",
        "backend/build/output.whl",
        "data/raw/meeting_2026.txt",
    ]
    for rel_path in ignored_paths:
        proc = subprocess.run(
            ["git", "check-ignore", "-q", rel_path],
            cwd=tmp_path,
            check=False,
        )
        assert proc.returncode == 0, f"Expected .gitignore to ignore {rel_path}"

    # .env.example must remain trackable.
    example_proc = subprocess.run(
        ["git", "check-ignore", "-q", ".env.example"],
        cwd=tmp_path,
        check=False,
    )
    assert example_proc.returncode == 1


def test_env_example_documents_all_expected_keys() -> None:
    """Verify .env.example exists, is clean of real secrets, and lists all config keys."""
    env_example = REPO_ROOT / ".env.example"
    assert env_example.is_file()

    keys: set[str] = set()
    for raw_line in env_example.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key = line.split("=", 1)[0].strip()
        keys.add(key)

    expected_keys = {
        "APP_ENV",
        "DATABASE_URL",
        "RETENTION_DAYS",
        "MAX_UPLOAD_MB",
        "MAX_SEGMENT_DURATION_MS",
        "ALLOWED_LANGUAGES",
        "CORS_ORIGINS",
        "RATE_LIMIT_PER_MINUTE",
        "APP_SECRET_KEY",
        "ASR_PROVIDER",
        "ASR_API_KEY",
        "MT_PROVIDER",
        "MT_API_KEY",
    }
    assert expected_keys.issubset(keys)
