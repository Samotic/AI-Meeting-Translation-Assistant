"""transcribe_demo.py --mic: the recording is saved before the stream is
stopped, and a stop that hangs (macOS PortAudio deadlock, reported on
30 Nov 2026) neither loses the recording nor blocks the run.

A fake sounddevice module stands in for the microphone, so this runs anywhere.
It cannot prove the real macOS deadlock is gone; it proves the order and the
time limit."""

from __future__ import annotations

import sys
import threading
import time
import types
import wave
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "asr"))


class FakeStream:
    instances = []

    def __init__(self, *, samplerate, channels, dtype, callback, hang_on_stop=False):
        self.callback = callback
        self.hang_on_stop = hang_on_stop
        self.events = []
        self.release = threading.Event()
        FakeStream.instances.append(self)

    def start(self):
        self.events.append("start")
        block = np.full((1600, 1), 0.25, dtype="float32")  # 0.1 s at 16 kHz
        for _ in range(10):
            self.callback(block, 1600, None, None)

    def stop(self):
        self.events.append("stop")
        if self.hang_on_stop:
            self.release.wait()  # like Pa_StopStream waiting on a Core Audio mutex

    def close(self):
        self.events.append("close")


@pytest.fixture
def demo(monkeypatch, tmp_path):
    def install(hang):
        fake = types.ModuleType("sounddevice")
        fake.InputStream = lambda **kw: FakeStream(hang_on_stop=hang, **kw)
        monkeypatch.setitem(sys.modules, "sounddevice", fake)
        import transcribe_demo

        monkeypatch.setattr(transcribe_demo, "PRIVATE_DIR", tmp_path / "private")
        monkeypatch.setattr(transcribe_demo, "STOP_TIMEOUT_S", 0.3)
        monkeypatch.setattr(transcribe_demo.time, "sleep", lambda s: None)
        transcribe_demo._STUCK_STREAM.clear()
        FakeStream.instances.clear()
        return transcribe_demo

    yield install
    for s in FakeStream.instances:
        s.release.set()


def saved_wav(tmp_path):
    files = list((tmp_path / "private" / "recordings").glob("mic_*.wav"))
    assert len(files) == 1
    with wave.open(str(files[0])) as w:
        return w.getframerate(), w.getnframes()


def test_normal_stop(demo, tmp_path):
    mod = demo(hang=False)
    prepared = mod.record_microphone(1.0)
    assert prepared.duration_ms == 1000
    assert saved_wav(tmp_path) == (16_000, 16_000)
    assert FakeStream.instances[0].events == ["start", "stop", "close"]
    assert not mod._STUCK_STREAM.is_set()


def test_hanging_stop_keeps_the_recording_and_returns(demo, tmp_path, capsys):
    mod = demo(hang=True)
    t0 = time.monotonic()
    prepared = mod.record_microphone(1.0)
    assert time.monotonic() - t0 < 2.0              # did not wait for the stuck stop
    assert prepared.duration_ms == 1000
    assert saved_wav(tmp_path) == (16_000, 16_000)  # written before stop() was called
    assert mod._STUCK_STREAM.is_set()               # main() then skips PortAudio's shutdown
    assert "did not stop" in capsys.readouterr().out
