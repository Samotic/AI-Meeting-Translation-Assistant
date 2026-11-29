"""The public contract other teams rely on: types, mock adapter, errors."""

from __future__ import annotations

import asyncio

import pytest

from app.services.asr import ASRError, ASRResult, ASRSegment, ErrorCode, get_asr_adapter
from app.services.asr.base import build_result, is_probable_hallucination
from app.services.asr.mock_adapter import MockAdapter
from app.services.asr.preprocess import PreparedAudio


def test_mock_result_shape(speech_like_wav):
    result = MockAdapter().transcribe(speech_like_wav, language="en", offset_ms=40_000)
    assert isinstance(result, ASRResult)
    assert result.provider == "mock" and result.model == "mock"
    assert result.language == "en"
    assert result.offset_ms == 40_000
    assert result.duration_ms == 3_000
    assert result.end_ms == 43_000
    assert result.processing_ms >= 0
    assert result.text
    assert all(isinstance(s, ASRSegment) for s in result.segments)
    # timestamps are session-relative and stay inside the chunk
    assert result.segments[0].start_ms == 40_000
    assert result.segments[-1].end_ms <= 43_000
    starts = [s.start_ms for s in result.segments]
    assert starts == sorted(starts)


def test_to_dict_is_json_ready(speech_like_wav):
    import json

    data = MockAdapter("Hello there.").transcribe(speech_like_wav).to_dict()
    json.dumps(data)
    assert {"text", "segments", "offset_ms", "duration_ms", "end_ms", "processing_ms", "provider", "model"} <= set(data)
    assert set(data["segments"][0]) == {"start_ms", "end_ms", "text"}


def test_mock_text_from_env(monkeypatch, speech_like_wav):
    monkeypatch.setenv("ASR_PROVIDER", "mock")
    monkeypatch.setenv("ASR_MOCK_TEXT", "Budget approved. Next meeting on Friday.")
    result = get_asr_adapter().transcribe(speech_like_wav)
    assert result.text == "Budget approved. Next meeting on Friday."
    assert len(result.segments) == 2


def test_mock_still_validates_audio(audio):
    with pytest.raises(ASRError) as exc:
        MockAdapter().transcribe(audio.encode(audio.silence(2.0), "wav"))
    assert exc.value.code == ErrorCode.NO_SPEECH
    with pytest.raises(ASRError) as exc:
        MockAdapter().transcribe(b"")
    assert exc.value.code == ErrorCode.EMPTY_AUDIO


def test_negative_offset_rejected(speech_like_wav):
    with pytest.raises(ValueError):
        MockAdapter().transcribe(speech_like_wav, offset_ms=-1)


def test_atranscribe(speech_like_wav):
    async def run():
        return await MockAdapter().atranscribe(speech_like_wav, offset_ms=20_000)

    result = asyncio.run(run())
    assert result.offset_ms == 20_000


def test_build_result_clamps_and_drops_empty(audio):
    prepared = PreparedAudio(audio.tone(2.0))
    result = build_result(
        raw_segments=[(0.0, 0.8, "  Hello   world "), (0.8, 1.0, "   "), (1.5, 9.0, "Bye")],
        prepared=prepared,
        language="en",
        offset_ms=1_000,
        provider="x",
        model="y",
    )
    assert [s.text for s in result.segments] == ["Hello world", "Bye"]
    assert result.segments[1].end_ms == 3_000  # clamped to the chunk end
    assert result.text == "Hello world Bye"


def test_build_result_without_text_is_no_speech(audio):
    with pytest.raises(ASRError) as exc:
        build_result(
            raw_segments=[(0, 1, "")],
            prepared=PreparedAudio(audio.tone(1.0)),
            language="en",
            offset_ms=0,
            provider="x",
            model="y",
        )
    assert exc.value.code == ErrorCode.NO_SPEECH


def test_hallucination_rule():
    assert is_probable_hallucination(0.9, -1.5)
    assert not is_probable_hallucination(0.9, -0.2)   # confident: keep
    assert not is_probable_hallucination(0.1, -1.5)   # speech likely: keep
    assert not is_probable_hallucination(None, None)  # unknown: keep


def test_error_object():
    err = ASRError(ErrorCode.ASR_RATE_LIMITED, "slow down", provider="groq", retry_after_s=3)
    assert err.retryable
    assert err.to_dict()["error_code"] == "ASR_RATE_LIMITED"
    assert not ASRError(ErrorCode.INVALID_AUDIO, "bad").retryable
    assert str(err).startswith("ASR_RATE_LIMITED")


def test_error_codes_match_docs():
    assert {c.value for c in ErrorCode} == {
        "EMPTY_AUDIO",
        "INVALID_AUDIO",
        "NO_SPEECH",
        "ASR_FAILED",
        "ASR_TIMEOUT",
        "ASR_RATE_LIMITED",
        "ASR_AUTH_FAILED",
        "ASR_UNAVAILABLE",
    }
