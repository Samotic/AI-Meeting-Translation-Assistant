"""Real Groq API calls. Skipped unless ASR_RUN_LIVE=1 (uses free-tier quota:
a handful of requests)."""

from __future__ import annotations

import os

import pytest

from app.services.asr.chunking import transcribe_long
from app.services.asr.groq_adapter import GroqAdapter

pytestmark = pytest.mark.live


@pytest.fixture
def groq_adapter(monkeypatch):
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        # Fall back to the repo's .env (git-ignored), like the scripts do.
        from pathlib import Path

        from dotenv import dotenv_values

        env_file = Path(__file__).resolve().parents[3] / ".env"
        key = (dotenv_values(env_file).get("GROQ_API_KEY") or "").strip() if env_file.is_file() else ""
        if key:
            monkeypatch.setenv("GROQ_API_KEY", key)
    if not key:
        # ASR_RUN_LIVE=1 was set on purpose: a missing key is a failure, not a skip.
        pytest.fail("GROQ_API_KEY is not set (environment or .env)")
    return GroqAdapter()


def test_live_transcription(groq_adapter, real_speech_file):
    out = transcribe_long(groq_adapter, real_speech_file)
    sources = {c.extra.get("timestamp_source") for c in out.chunks}
    # Answers the open question from Groq's docs: which timestamp fields come back.
    print(f"\nGROQ timestamp source: {sources}; chunks={len(out.chunks)}; errors={out.errors}")
    print("GROQ:", out.text[:300])
    assert out.errors == []
    assert len(out.text.split()) >= 5
    starts = [s.start_ms for s in out.segments]
    assert starts == sorted(starts)
    assert out.segments[-1].end_ms <= out.duration_ms


def test_live_wrong_key_is_auth_failed(real_speech_file):
    from app.services.asr import ASRError, ErrorCode

    with pytest.raises(ASRError) as exc:
        GroqAdapter(api_key="invalid-key-for-test", max_retries=0).transcribe(real_speech_file)  # pragma: allowlist secret
    assert exc.value.code == ErrorCode.ASR_AUTH_FAILED
