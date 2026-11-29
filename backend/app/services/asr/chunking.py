"""Transcribe a long recording the same way the live app does: in 20 s
chunks, each with its session offset, passing the previous text as prompt.

Used by scripts/asr (demo, evaluation). The backend (T03) receives chunks
from the browser and can follow the same pattern; see docs/asr/integration.md.

Owner: T04. Ask T04 before editing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .base import ASRAdapter, ASRError, ASRResult, ASRSegment, DEFAULT_LANGUAGE, ErrorCode
from .preprocess import PreparedAudio, prepare_audio

CHUNK_MS = 20_000
# A last piece shorter than this is merged into the previous chunk.
MIN_TAIL_MS = 2_000
PROMPT_CHARS = 600


def split_chunks(prepared: PreparedAudio, chunk_ms: int = CHUNK_MS) -> list[tuple[int, PreparedAudio]]:
    """Return ``[(offset_ms, chunk), ...]`` covering the whole recording."""
    total = prepared.duration_ms
    if chunk_ms <= 0 or total <= chunk_ms:
        return [(0, prepared)]
    starts = list(range(0, total, chunk_ms))
    if total - starts[-1] < MIN_TAIL_MS:
        starts.pop()
    out = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else total
        out.append((start, prepared.slice_ms(start, end)))
    return out


@dataclass
class LongTranscript:
    segments: list[ASRSegment] = field(default_factory=list)
    chunks: list[ASRResult] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)  # NO_SPEECH chunks
    errors: list[dict[str, Any]] = field(default_factory=list)   # failed chunks
    duration_ms: int = 0

    @property
    def text(self) -> str:
        return " ".join(s.text for s in self.segments)

    @property
    def processing_ms(self) -> int:
        return sum(c.processing_ms for c in self.chunks)


def transcribe_long(
    adapter: ASRAdapter,
    audio: Any,
    *,
    chunk_ms: int = CHUNK_MS,
    language: str = DEFAULT_LANGUAGE,
    use_prompt: bool = True,
    stop_on_error: bool = False,
) -> LongTranscript:
    """Transcribe a whole file. ``chunk_ms=0`` sends it in one request."""
    prepared = prepare_audio(audio, check_silence=False)
    out = LongTranscript(duration_ms=prepared.duration_ms)
    prompt: Optional[str] = None
    for offset, chunk in split_chunks(prepared, chunk_ms):
        try:
            result = adapter.transcribe(chunk, language=language, offset_ms=offset, prompt=prompt)
        except ASRError as err:
            entry = {"offset_ms": offset, "duration_ms": chunk.duration_ms, **err.to_dict()}
            if err.code == ErrorCode.NO_SPEECH:
                out.skipped.append(entry)
                continue
            out.errors.append(entry)
            if stop_on_error:
                raise
            continue
        out.chunks.append(result)
        out.segments.extend(result.segments)
        if use_prompt:
            prompt = out.text[-PROMPT_CHARS:]
    return out
