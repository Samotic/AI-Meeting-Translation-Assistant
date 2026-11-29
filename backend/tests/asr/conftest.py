"""Test setup for the T04 ASR service.

* puts ``backend/`` on sys.path so ``import app.services.asr`` works without
  any shared ``__init__.py`` or pytest.ini (namespace packages)
* registers the ``slow`` and ``live`` markers here, not in a shared config
* generates test audio in memory: no audio files are committed

Default run (offline, no key, no model download):
    python -m pytest backend/tests/asr

Extra runs:
    ASR_RUN_SLOW=1  -> also run tests with the real local model (downloads base.en)
    ASR_RUN_LIVE=1  -> also run tests against the real Groq API (needs GROQ_API_KEY)
    ASR_TEST_AUDIO=path/to/speech.wav  -> real speech file used by slow/live tests

Owner: T04. Ask T04 before editing.
"""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import numpy as np
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

SR = 16_000

_ASR_ENV = [
    "ASR_PROVIDER",
    "ASR_FALLBACK",
    "ASR_GROQ_MODEL",
    "ASR_GROQ_TIMEOUT_S",
    "ASR_GROQ_MAX_RETRIES",
    "ASR_LOCAL_MODEL",
    "ASR_LOCAL_DEVICE",
    "ASR_LOCAL_COMPUTE_TYPE",
    "ASR_MOCK_TEXT",
]


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: runs the real local Whisper model (set ASR_RUN_SLOW=1)")
    config.addinivalue_line("markers", "live: calls the real Groq API (set ASR_RUN_LIVE=1 and GROQ_API_KEY)")


def pytest_collection_modifyitems(config, items):
    run_slow = os.getenv("ASR_RUN_SLOW") == "1"
    run_live = os.getenv("ASR_RUN_LIVE") == "1"
    skip_slow = pytest.mark.skip(reason="slow test: set ASR_RUN_SLOW=1 to run")
    skip_live = pytest.mark.skip(reason="live Groq test: set ASR_RUN_LIVE=1 to run")
    for item in items:
        if "asr" not in Path(str(item.fspath)).parts:
            continue  # only touch our own tests
        if "slow" in item.keywords and not run_slow:
            item.add_marker(skip_slow)
        if "live" in item.keywords and not run_live:
            item.add_marker(skip_live)


@pytest.fixture(autouse=True)
def _clean_asr_env(monkeypatch, request):
    """Unit tests must not depend on the developer's .env or shell variables.
    Slow/live tests keep GROQ_API_KEY so they can reach the real services."""
    for name in _ASR_ENV:
        monkeypatch.delenv(name, raising=False)
    if "live" not in request.keywords:
        monkeypatch.delenv("GROQ_API_KEY", raising=False)


# ---------------------------------------------------------------- audio helpers
def tone(seconds: float, freq: float = 440.0, amp: float = 0.3) -> np.ndarray:
    t = np.arange(int(SR * seconds)) / SR
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(SR * seconds), dtype=np.float32)


_FORMATS = {
    # name: (container, codec, encoder sample rate)
    "wav": ("wav", "pcm_s16le", SR),
    "webm": ("webm", "libopus", 48_000),  # Chrome / Firefox MediaRecorder
    "ogg": ("ogg", "libopus", 48_000),
    "mp4": ("mp4", "aac", SR),            # Safari MediaRecorder
    "m4a": ("ipod", "aac", SR),           # Windows Voice Recorder
    "mp3": ("mp3", "libmp3lame", SR),
    "flac": ("flac", "flac", SR),
}


def encode(samples: np.ndarray, fmt: str = "wav") -> bytes:
    import av

    container, codec, rate = _FORMATS[fmt]
    buf = io.BytesIO()
    out = av.open(buf, mode="w", format=container)
    stream = out.add_stream(codec, rate=rate, layout="mono")
    pcm = (np.clip(samples, -1, 1) * 32767).astype(np.int16).reshape(1, -1)
    frame = av.AudioFrame.from_ndarray(pcm, format="s16", layout="mono")
    frame.sample_rate = SR
    for packet in stream.encode(frame):
        out.mux(packet)
    for packet in stream.encode(None):
        out.mux(packet)
    out.close()
    return buf.getvalue()


@pytest.fixture
def audio():
    """Audio helpers as a fixture (importing conftest by name is fragile when
    other teams add their own conftest.py files)."""
    from types import SimpleNamespace

    return SimpleNamespace(tone=tone, silence=silence, encode=encode, SR=SR, formats=tuple(_FORMATS))


@pytest.fixture
def speech_like_wav() -> bytes:
    """3 s of tone: loud enough to pass the silence check."""
    return encode(tone(3.0), "wav")


@pytest.fixture
def real_speech_file() -> Path:
    """Real speech for slow/live tests (e.g. a TTS sample or a recording)."""
    path = os.getenv("ASR_TEST_AUDIO")
    if not path:
        default = REPO_ROOT / "private" / "recordings" / "tts_dialogue_1.wav"
        path = str(default) if default.is_file() else ""
    if not path or not Path(path).is_file():
        # Only slow/live tests use this fixture, and they run only when asked
        # for (ASR_RUN_SLOW / ASR_RUN_LIVE): missing audio must fail loudly.
        pytest.fail("No real speech audio: set ASR_TEST_AUDIO or run scripts/asr/make_tts_samples.ps1")
    return Path(path)
