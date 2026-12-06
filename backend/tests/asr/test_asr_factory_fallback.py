"""Provider selection from environment variables and automatic fallback."""

from __future__ import annotations

import pytest

from app.services.asr import ASRAdapter, ASRError, ErrorCode, create_adapter, get_asr_adapter
from app.services.asr.base import build_result
from app.services.asr.fallback import FallbackAdapter
from app.services.asr.groq_adapter import GroqAdapter
from app.services.asr.local_adapter import LocalWhisperAdapter
from app.services.asr.mock_adapter import MockAdapter


class Failing(ASRAdapter):
    name = "failing"
    model = "x"

    def __init__(self, code):
        self.code = code

    def _transcribe_prepared(self, prepared, *, language, offset_ms, prompt):
        raise ASRError(self.code, "primary broke", provider=self.name)


def test_default_is_groq_without_fallback():
    adapter = get_asr_adapter()
    assert isinstance(adapter, GroqAdapter)
    assert adapter.model == "whisper-large-v3-turbo"


def test_provider_from_env(monkeypatch):
    monkeypatch.setenv("ASR_PROVIDER", "mock")
    assert isinstance(get_asr_adapter(), MockAdapter)
    monkeypatch.setenv("ASR_PROVIDER", " LOCAL ")
    adapter = get_asr_adapter()
    assert isinstance(adapter, LocalWhisperAdapter) and adapter.model == "base.en"


def test_provider_with_model():
    assert create_adapter("groq:whisper-large-v3").model == "whisper-large-v3"
    assert create_adapter("local:small.en").model == "small.en"


def test_unknown_provider():
    with pytest.raises(ValueError):
        get_asr_adapter("openai")
    with pytest.raises(ValueError):
        get_asr_adapter("groq", fallback="azure")


def test_fallback_wrapping(monkeypatch):
    monkeypatch.setenv("ASR_FALLBACK", "local")
    adapter = get_asr_adapter("groq")
    assert isinstance(adapter, FallbackAdapter)
    assert adapter.name == "groq"
    assert adapter._fallback is None  # local model is not loaded until needed
    assert not isinstance(get_asr_adapter("local", fallback="local"), FallbackAdapter)
    assert not isinstance(get_asr_adapter("groq", fallback="none"), FallbackAdapter)


@pytest.mark.parametrize(
    "code",
    [ErrorCode.ASR_RATE_LIMITED, ErrorCode.ASR_TIMEOUT, ErrorCode.ASR_UNAVAILABLE, ErrorCode.ASR_AUTH_FAILED],
)
def test_fallback_used_for_provider_problems(code, speech_like_wav):
    adapter = FallbackAdapter(Failing(code), lambda: MockAdapter("Saved by the fallback."))
    result = adapter.transcribe(speech_like_wav, offset_ms=20_000)
    assert result.text == "Saved by the fallback."
    assert result.provider == "mock"
    assert result.fallback_from == "failing"
    assert result.fallback_reason == code.value
    assert result.segments[0].start_ms == 20_000


@pytest.mark.parametrize("code", [ErrorCode.ASR_FAILED, ErrorCode.NO_SPEECH])
def test_no_fallback_for_request_or_audio_problems(code, speech_like_wav):
    called = []
    adapter = FallbackAdapter(Failing(code), lambda: called.append(1) or MockAdapter())
    with pytest.raises(ASRError) as exc:
        adapter.transcribe(speech_like_wav)
    assert exc.value.code == code
    assert called == []


def test_invalid_audio_fails_before_any_provider():
    adapter = FallbackAdapter(Failing(ErrorCode.ASR_RATE_LIMITED), lambda: MockAdapter())
    with pytest.raises(ASRError) as exc:
        adapter.transcribe(b"not audio" * 20)
    assert exc.value.code == ErrorCode.INVALID_AUDIO


def test_both_fail_reports_primary_code(speech_like_wav):
    adapter = FallbackAdapter(Failing(ErrorCode.ASR_RATE_LIMITED), lambda: Failing(ErrorCode.ASR_UNAVAILABLE))
    with pytest.raises(ASRError) as exc:
        adapter.transcribe(speech_like_wav)
    assert exc.value.code == ErrorCode.ASR_RATE_LIMITED
    assert "fallback" in exc.value.message and "ASR_UNAVAILABLE" in exc.value.message


def test_fallback_no_speech_is_passed_on(speech_like_wav):
    class Silent(ASRAdapter):
        name = "silent"

        def _transcribe_prepared(self, prepared, *, language, offset_ms, prompt):
            return build_result(raw_segments=[], prepared=prepared, language=language,
                                offset_ms=offset_ms, provider=self.name, model="")

    adapter = FallbackAdapter(Failing(ErrorCode.ASR_TIMEOUT), lambda: Silent())
    with pytest.raises(ASRError) as exc:
        adapter.transcribe(speech_like_wav)
    assert exc.value.code == ErrorCode.NO_SPEECH


def test_groq_without_key_falls_back(speech_like_wav):
    """Demo safety: no key (or wrong key) still produces a transcript."""
    adapter = FallbackAdapter(GroqAdapter(api_key=""), lambda: MockAdapter("Local answer."))
    result = adapter.transcribe(speech_like_wav)
    assert result.text == "Local answer."
    assert result.fallback_reason == "ASR_AUTH_FAILED"
