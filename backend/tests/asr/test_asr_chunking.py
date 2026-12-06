"""20-second chunking, offsets and prompt carry-over."""

from __future__ import annotations

import numpy as np
import pytest

from app.services.asr import ASRAdapter, ASRError, ErrorCode
from app.services.asr.base import build_result
from app.services.asr.chunking import CHUNK_MS, split_chunks, transcribe_long
from app.services.asr.preprocess import PreparedAudio


class Recorder(ASRAdapter):
    """Returns "chunk N" and records the arguments it was called with."""

    name = "recorder"
    model = "r"

    def __init__(self, fail_at=None):
        self.calls = []
        self.fail_at = fail_at

    def _transcribe_prepared(self, prepared, *, language, offset_ms, prompt):
        n = len(self.calls)
        self.calls.append({"offset_ms": offset_ms, "prompt": prompt, "duration_ms": prepared.duration_ms})
        if self.fail_at == n:
            raise ASRError(ErrorCode.ASR_TIMEOUT, "slow")
        return build_result(raw_segments=[(0.0, 1.0, f"chunk {n}.")], prepared=prepared,
                            language=language, offset_ms=offset_ms, provider=self.name, model=self.model)


def test_chunk_length_is_20_seconds():
    assert CHUNK_MS == 20_000


@pytest.mark.parametrize(
    "seconds, offsets, last_ms",
    [
        (15, [0], 15_000),
        (20, [0], 20_000),
        (50, [0, 20_000, 40_000], 10_000),
        (41, [0, 20_000], 21_000),   # 1 s tail merged into the previous chunk
        (43, [0, 20_000, 40_000], 3_000),
    ],
)
def test_split(audio, seconds, offsets, last_ms):
    chunks = split_chunks(PreparedAudio(audio.tone(seconds)))
    assert [o for o, _ in chunks] == offsets
    assert chunks[-1][1].duration_ms == last_ms
    assert sum(c.duration_ms for _, c in chunks) == seconds * 1000


def test_offsets_and_prompts(audio):
    adapter = Recorder()
    out = transcribe_long(adapter, audio.encode(audio.tone(50.0)))
    assert [c["offset_ms"] for c in adapter.calls] == [0, 20_000, 40_000]
    assert adapter.calls[0]["prompt"] is None
    assert adapter.calls[1]["prompt"] == "chunk 0."
    assert adapter.calls[2]["prompt"] == "chunk 0. chunk 1."
    assert [s.start_ms for s in out.segments] == [0, 20_000, 40_000]
    assert out.text == "chunk 0. chunk 1. chunk 2."
    assert out.duration_ms == 50_000


def test_without_prompt(audio):
    adapter = Recorder()
    transcribe_long(adapter, audio.encode(audio.tone(45.0)), use_prompt=False)
    assert all(c["prompt"] is None for c in adapter.calls)


def test_silent_chunk_is_skipped_not_failed(audio):
    samples = np.concatenate([audio.tone(20.0), audio.silence(20.0), audio.tone(10.0)])
    adapter = Recorder()
    out = transcribe_long(adapter, audio.encode(samples))
    assert len(adapter.calls) == 2  # the silent chunk never reached the provider
    assert [s["offset_ms"] for s in out.skipped] == [20_000]
    assert out.skipped[0]["error_code"] == "NO_SPEECH"
    assert out.errors == []


def test_failed_chunk_is_reported_and_others_continue(audio):
    out = transcribe_long(Recorder(fail_at=1), audio.encode(audio.tone(50.0)))
    assert [e["offset_ms"] for e in out.errors] == [20_000]
    assert out.errors[0]["error_code"] == "ASR_TIMEOUT"
    assert len(out.chunks) == 2


def test_stop_on_error(audio):
    with pytest.raises(ASRError):
        transcribe_long(Recorder(fail_at=0), audio.encode(audio.tone(30.0)), stop_on_error=True)


def test_whole_file_mode(audio):
    adapter = Recorder()
    transcribe_long(adapter, audio.encode(audio.tone(50.0)), chunk_ms=0)
    assert len(adapter.calls) == 1 and adapter.calls[0]["duration_ms"] == 50_000


def test_format_transcript_with_and_without_timestamps():
    from app.services.asr.base import ASRSegment
    from app.services.asr.chunking import LongTranscript, format_ms, format_transcript

    segs = [ASRSegment(900, 2_000, "Good morning, everyone."), ASRSegment(2_000, 2_100, "  "),
            ASRSegment(4_515_000, 4_517_250, " Thanks. ")]
    assert format_transcript(segs) == (
        "[00:00.9 - 00:02.0] Good morning, everyone.\n[75:15.0 - 75:17.2] Thanks."
    )
    assert format_transcript(segs, timestamps=False) == "Good morning, everyone.\nThanks."
    assert LongTranscript(segments=segs).to_text(timestamps=False) == "Good morning, everyone.\nThanks."
    assert format_transcript([]) == ""
    assert format_ms(0) == "00:00.0" and format_ms(-5) == "00:00.0"
