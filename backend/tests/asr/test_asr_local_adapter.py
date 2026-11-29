"""Local faster-whisper adapter. Offline tests use a fake model; the slow
test runs the real base.en model (ASR_RUN_SLOW=1)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services.asr import ASRError, ErrorCode
from app.services.asr import local_adapter
from app.services.asr.local_adapter import LocalWhisperAdapter


class FakeWhisper:
    def __init__(self, segments):
        self.segments = segments
        self.kwargs = None

    def transcribe(self, samples, **kwargs):
        self.kwargs = kwargs
        return iter(self.segments), SimpleNamespace(duration=len(samples) / 16_000)


def seg(start, end, text, nsp=0.01, lp=-0.2):
    return SimpleNamespace(start=start, end=end, text=text, no_speech_prob=nsp, avg_logprob=lp)


@pytest.fixture
def fake(monkeypatch):
    model = FakeWhisper([seg(0.0, 1.0, " Good morning."), seg(1.0, 2.0, " Thanks for watching.", 0.9, -1.3)])
    monkeypatch.setattr(local_adapter, "_load_model", lambda *a: model)
    return model


def test_segments_offset_and_filter(fake, speech_like_wav):
    result = LocalWhisperAdapter().transcribe(speech_like_wav, offset_ms=60_000, prompt="Earlier text.")
    assert result.provider == "local" and result.model == "base.en"
    assert [s.text for s in result.segments] == ["Good morning."]
    assert (result.segments[0].start_ms, result.segments[0].end_ms) == (60_000, 61_000)
    assert result.extra["dropped_segments"] == 1
    assert fake.kwargs["initial_prompt"] == "Earlier text."
    assert fake.kwargs["vad_filter"] is True
    assert fake.kwargs["language"] == "en"


def test_other_language_switches_to_multilingual_model(monkeypatch, speech_like_wav):
    loaded = []
    model = FakeWhisper([seg(0.0, 1.0, " Günaydın.")])
    monkeypatch.setattr(local_adapter, "_load_model", lambda name, *a: loaded.append(name) or model)
    result = LocalWhisperAdapter("base.en").transcribe(speech_like_wav, language="tr")
    assert loaded == ["base"]
    assert model.kwargs["language"] == "tr"
    assert result.language == "tr" and result.model == "base"


def test_english_keeps_english_model(monkeypatch, speech_like_wav):
    loaded = []
    model = FakeWhisper([seg(0.0, 1.0, " Hello.")])
    monkeypatch.setattr(local_adapter, "_load_model", lambda name, *a: loaded.append(name) or model)
    LocalWhisperAdapter("base.en").transcribe(speech_like_wav, language="en")
    assert loaded == ["base.en"]


def test_multilingual_model_keeps_language(fake, speech_like_wav):
    LocalWhisperAdapter("base").transcribe(speech_like_wav, language="tr")
    assert fake.kwargs["language"] == "tr"


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("ASR_LOCAL_MODEL", "small.en")
    monkeypatch.setenv("ASR_LOCAL_COMPUTE_TYPE", "float32")
    adapter = LocalWhisperAdapter()
    assert (adapter.model, adapter.device, adapter.compute_type) == ("small.en", "cpu", "float32")


def test_model_load_failure_is_unavailable(monkeypatch, speech_like_wav):
    import faster_whisper

    def boom(*a, **k):
        raise OSError("cannot download")

    monkeypatch.setattr(faster_whisper, "WhisperModel", boom)
    monkeypatch.setattr(local_adapter, "_MODELS", {})
    with pytest.raises(ASRError) as exc:
        LocalWhisperAdapter("tiny.en").transcribe(speech_like_wav)
    assert exc.value.code == ErrorCode.ASR_UNAVAILABLE


def test_runtime_failure_is_asr_failed(monkeypatch, speech_like_wav):
    class Broken:
        def transcribe(self, *a, **k):
            raise RuntimeError("bad")

    monkeypatch.setattr(local_adapter, "_load_model", lambda *a: Broken())
    with pytest.raises(ASRError) as exc:
        LocalWhisperAdapter().transcribe(speech_like_wav)
    assert exc.value.code == ErrorCode.ASR_FAILED


@pytest.mark.slow
def test_real_local_model(real_speech_file):
    from app.services.asr.chunking import transcribe_long

    out = transcribe_long(LocalWhisperAdapter(), real_speech_file)
    print("\nLOCAL:", out.text[:300])
    assert len(out.text.split()) >= 5
    assert out.errors == []
    starts = [s.start_ms for s in out.segments]
    assert starts == sorted(starts)
    assert out.segments[-1].end_ms <= out.duration_ms
