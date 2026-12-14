"""The session API with the real T04/T05 bridges (fake providers, offline)."""

from __future__ import annotations

import io
import struct
import wave

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.asr import ASRError, ErrorCode
from app.services.asr.base import ASRResult, ASRSegment
from app.services.live_adapters import SpeechRecognizer, TextTranslator, default_provider_env
from app.services.translation import MTErrorCode, TranslationError
from app.services.translation.mock_translator import MockTranslator


class FakeT04:
    name, model = "fake", "fake-1"

    def __init__(self, error=None, text="Good morning, everyone."):
        self.error, self.text = error, text

    def transcribe(self, audio, language="en", offset_ms=0, prompt=None):
        if self.error:
            raise ASRError(self.error, "boom", provider="fake")
        return ASRResult(text=self.text, segments=[ASRSegment(offset_ms, offset_ms + 1500, self.text)],
                         language=language, offset_ms=offset_ms, duration_ms=20_000, processing_ms=1,
                         provider="fake", model="fake-1")


class FailingMT(MockTranslator):
    def __init__(self, code):
        self.code = code

    def _translate(self, *args):
        raise TranslationError(self.code, "boom", provider="fake")


def wav():
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(struct.pack("<1600h", *([4000, -4000] * 800)))
    return out.getvalue()


def client(asr=None, mt=None):
    app = create_app(settings=Settings(mode="real"), asr=SpeechRecognizer(asr or FakeT04()),
                     translator=TextTranslator(mt or MockTranslator()))
    return TestClient(app)


def upload(c, seq=1, start=40_000):
    sid = c.post("/api/sessions", json={"source_language": "en", "target_language": "tr"}).json()["session_id"]
    r = c.post(f"/api/sessions/{sid}/segments", files={"audio": ("c.wav", wav(), "audio/wav")},
               data={"sequence_number": str(seq), "chunk_start_ms": str(start), "duration_ms": "20000"})
    return c, sid, r


def test_speech_and_translation_reach_the_segment():
    with client() as c:
        c, sid, r = upload(c)
        assert r.status_code == 201
        seg = r.json()
        assert seg["original_text"] == "Good morning, everyone."
        assert seg["translated_text"] == "[MOCK TR] Good morning, everyone."
        assert (seg["start_ms"], seg["end_ms"], seg["status"]) == (40_000, 60_000, "completed")
        assert (seg["asr_provider"], seg["mt_provider"]) == ("fake:fake-1", "mock:mock")
        assert c.get("/health").json() == {"status": "ok", "mode": "real", "session_token_required": False,
                                           "asr": "fake:fake-1", "translation": "mock",
                                           "languages": ["en", "tr"], "questions": None}


def test_silence_is_a_quiet_empty_segment():
    with client(FakeT04(ErrorCode.NO_SPEECH)) as c:
        c, sid, r = upload(c)
        assert r.status_code == 201
        seg = r.json()
        assert (seg["status"], seg["error_code"], seg["original_text"]) == ("empty", "NO_SPEECH", "")
        assert [s["status"] for s in c.get(f"/api/sessions/{sid}/transcript").json()] == ["empty"]


@pytest.mark.parametrize("code,status", [
    (ErrorCode.INVALID_AUDIO, 422), (ErrorCode.EMPTY_AUDIO, 400), (ErrorCode.ASR_RATE_LIMITED, 429),
    (ErrorCode.ASR_TIMEOUT, 504), (ErrorCode.ASR_UNAVAILABLE, 503), (ErrorCode.ASR_AUTH_FAILED, 503),
    (ErrorCode.ASR_FAILED, 502),
])
def test_asr_errors_keep_their_code(code, status):
    with client(FakeT04(code)) as c:
        c, sid, r = upload(c)
        assert r.status_code == status
        assert r.json()["error_code"] == code.value
        assert "boom" not in r.json()["message"]  # provider details stay on the server
        retry = c.post(f"/api/sessions/{sid}/segments", files={"audio": ("c.wav", wav(), "audio/wav")},
                       data={"sequence_number": "1"})
        assert retry.status_code == status  # the failed sequence was released, so it can be retried


@pytest.mark.parametrize("code,status", [(MTErrorCode.MT_RATE_LIMITED, 429), (MTErrorCode.MT_TIMEOUT, 504),
                                         (MTErrorCode.MT_UNAVAILABLE, 503), (MTErrorCode.MT_FAILED, 502)])
def test_translation_errors_keep_the_speech_as_a_failed_part(code, status):
    # Whatever the provider error, the recognised speech is kept and the part
    # is marked failed with MT_FAILED (the frontend offers a retry).
    with client(mt=FailingMT(code)) as c:
        _, sid, r = upload(c)
        assert r.status_code == 201
        seg = r.json()
        assert (seg["status"], seg["error_code"], seg["original_text"], seg["translated_text"]) == (
            "failed", "MT_FAILED", "Good morning, everyone.", "")
        assert "boom" not in r.text
        assert [s["status"] for s in c.get(f"/api/sessions/{sid}/transcript").json()] == ["failed"]


def test_default_providers(monkeypatch):
    for var in ("ASR_PROVIDER", "ASR_FALLBACK", "MT_PROVIDER", "MT_FALLBACK", "GROQ_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    default_provider_env()
    assert (os_get("ASR_PROVIDER"), os_get("MT_PROVIDER"), os_get("MT_FALLBACK")) == ("local", "local", None)
    for var in ("ASR_PROVIDER", "MT_PROVIDER"):
        monkeypatch.delenv(var)
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setenv("MT_PROVIDER", "mock")
    default_provider_env()
    assert (os_get("ASR_PROVIDER"), os_get("ASR_FALLBACK"), os_get("MT_PROVIDER"), os_get("MT_FALLBACK")) == (
        "groq", "local", "mock", None)


def os_get(name):
    import os
    return os.environ.get(name)
