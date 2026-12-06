"""Core types for the T04 speech recognition (ASR) service.

Everything another module needs to call ASR lives here:

* ``ASRAdapter.transcribe(audio, language="en", offset_ms=0, prompt=None)``
* ``ASRResult`` / ``ASRSegment``: what a successful call returns
* ``ASRError`` / ``ErrorCode``: what a failed call raises

A call either returns a non-empty ``ASRResult`` or raises ``ASRError``.
It never returns an empty "success" (README section 3: explicit failure).

Owner: T04 (AI Speech Recognition & Transcription). Ask T04 before editing.
"""

from __future__ import annotations

import asyncio
import os
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any, BinaryIO, Optional, Union

if TYPE_CHECKING:  # pragma: no cover
    from .preprocess import PreparedAudio

# Accepted audio inputs: raw bytes, a file path, an open binary file,
# or audio that was already decoded by ``preprocess.prepare_audio``.
AudioInput = Union[bytes, bytearray, str, os.PathLike, BinaryIO, "PreparedAudio"]

DEFAULT_LANGUAGE = "en"


class ErrorCode(str, Enum):
    """Error codes stored in a segment's ``error_code`` field."""

    EMPTY_AUDIO = "EMPTY_AUDIO"            # no bytes / zero samples
    INVALID_AUDIO = "INVALID_AUDIO"        # cannot be decoded, no audio stream, too large
    NO_SPEECH = "NO_SPEECH"                # decoded fine but silent / nothing was said
    ASR_FAILED = "ASR_FAILED"              # provider rejected the request or answered nonsense
    ASR_TIMEOUT = "ASR_TIMEOUT"            # provider did not answer in time
    ASR_RATE_LIMITED = "ASR_RATE_LIMITED"  # provider quota hit (HTTP 429)
    ASR_AUTH_FAILED = "ASR_AUTH_FAILED"    # API key missing or rejected
    ASR_UNAVAILABLE = "ASR_UNAVAILABLE"    # network down, provider 5xx, model not installed


# Failures that say nothing about the audio itself: another provider may succeed.
FALLBACK_CODES = frozenset(
    {
        ErrorCode.ASR_RATE_LIMITED,
        ErrorCode.ASR_TIMEOUT,
        ErrorCode.ASR_UNAVAILABLE,
        ErrorCode.ASR_AUTH_FAILED,
    }
)

# Failures worth retrying later with the same provider.
RETRYABLE_CODES = frozenset(
    {ErrorCode.ASR_RATE_LIMITED, ErrorCode.ASR_TIMEOUT, ErrorCode.ASR_UNAVAILABLE}
)


class ASRError(Exception):
    """Raised by every adapter on failure. Never contains the API key."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        provider: Optional[str] = None,
        retry_after_s: Optional[float] = None,
    ) -> None:
        self.code = ErrorCode(code)
        self.message = message
        self.provider = provider
        self.retry_after_s = retry_after_s
        super().__init__(f"{self.code.value}: {message}")

    @property
    def retryable(self) -> bool:
        return self.code in RETRYABLE_CODES

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_code": self.code.value,
            "message": self.message,
            "provider": self.provider,
            "retryable": self.retryable,
            "retry_after_s": self.retry_after_s,
        }


@dataclass(frozen=True)
class ASRSegment:
    """One piece of recognised speech.

    ``start_ms`` / ``end_ms`` are relative to the start of the *session*
    (the ``offset_ms`` passed to ``transcribe`` is already added).
    """

    start_ms: int
    end_ms: int
    text: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ASRResult:
    """Successful transcription of one audio chunk."""

    text: str
    segments: list[ASRSegment]
    language: str
    offset_ms: int        # session time at which this chunk starts
    duration_ms: int      # length of this chunk's audio
    processing_ms: int    # wall-clock time spent on recognition (latency)
    provider: str         # "groq", "local" or "mock"
    model: str            # e.g. "whisper-large-v3-turbo", "base.en"
    fallback_from: Optional[str] = None     # set when a fallback provider answered
    fallback_reason: Optional[str] = None   # error code of the primary provider
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def end_ms(self) -> int:
        """Session time at which this chunk ends (offset for the next chunk)."""
        return self.offset_ms + self.duration_ms

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["end_ms"] = self.end_ms
        return data


class ASRAdapter(ABC):
    """Interface every provider implements."""

    #: short provider name, e.g. "groq"
    name: str = "base"
    #: model identifier reported in results
    model: str = ""

    def transcribe(
        self,
        audio: AudioInput,
        language: str = DEFAULT_LANGUAGE,
        offset_ms: int = 0,
        prompt: Optional[str] = None,
    ) -> ASRResult:
        """Transcribe one audio chunk (blocking).

        Args:
            audio: bytes, path, binary file object or ``PreparedAudio``.
                Formats: anything FFmpeg/PyAV can decode (webm, ogg, mp4,
                m4a, mp3, wav, flac, ...). Each chunk must be a complete,
                standalone file (see docs/asr/integration.md).
            language: ISO-639-1 code. The project uses "en".
            offset_ms: where this chunk starts inside the session, in ms.
                It is added to every segment's start/end.
            prompt: optional text of the previous chunk, which helps the
                model continue names and sentences across chunk borders.

        Raises:
            ASRError: on any failure (see ``ErrorCode``).
        """
        from .preprocess import prepare_audio  # local import keeps base.py light

        if offset_ms < 0:
            raise ValueError("offset_ms must be >= 0")
        prepared = prepare_audio(audio)
        started = time.perf_counter()
        result = self._transcribe_prepared(
            prepared, language=language, offset_ms=int(offset_ms), prompt=prompt
        )
        result.processing_ms = int(round((time.perf_counter() - started) * 1000))
        return result

    async def atranscribe(
        self,
        audio: AudioInput,
        language: str = DEFAULT_LANGUAGE,
        offset_ms: int = 0,
        prompt: Optional[str] = None,
    ) -> ASRResult:
        """Async wrapper for FastAPI: runs ``transcribe`` in a worker thread
        so the event loop is not blocked."""
        return await asyncio.to_thread(self.transcribe, audio, language, offset_ms, prompt)

    @abstractmethod
    def _transcribe_prepared(
        self,
        prepared: "PreparedAudio",
        *,
        language: str,
        offset_ms: int,
        prompt: Optional[str],
    ) -> ASRResult:
        """Provider-specific work. ``prepared`` is already validated:
        16 kHz mono, not empty, contains sound above the silence threshold."""


def build_result(
    *,
    raw_segments: list[tuple[float, float, str]],
    prepared: "PreparedAudio",
    language: str,
    offset_ms: int,
    provider: str,
    model: str,
) -> ASRResult:
    """Turn provider segments (seconds, relative to the chunk) into an
    ``ASRResult`` with session-relative milliseconds.

    Raises ``ASRError(NO_SPEECH)`` when no segment has text, so an empty
    transcript never looks like a success.
    """
    duration_ms = prepared.duration_ms
    segments: list[ASRSegment] = []
    after_end = 0
    for start_s, end_s, text in raw_segments:
        text = " ".join((text or "").split())
        if not text:
            continue
        raw_start = int(round(float(start_s) * 1000))
        if raw_start >= duration_ms > 0:
            # Starts at or after the end of the audio: cannot be speech. Seen
            # with Groq on 30 Nov 2026 (1 of 75 chunks): Whisper looped at the
            # end of a 20 s chunk and repeated garbled sentences timed past it.
            after_end += 1
            continue
        start = min(max(raw_start, 0), duration_ms)
        end = min(max(int(round(float(end_s) * 1000)), start), duration_ms)
        segments.append(ASRSegment(start_ms=offset_ms + start, end_ms=offset_ms + end, text=text))

    if not segments:
        raise ASRError(
            ErrorCode.NO_SPEECH,
            "The audio was decoded but no speech was recognised.",
            provider=provider,
        )

    result = ASRResult(
        text=" ".join(s.text for s in segments),
        segments=segments,
        language=language,
        offset_ms=offset_ms,
        duration_ms=duration_ms,
        processing_ms=0,
        provider=provider,
        model=model,
    )
    if after_end:
        result.extra["dropped_after_end"] = after_end
    return result


def is_probable_hallucination(no_speech_prob: Any, avg_logprob: Any) -> bool:
    """Whisper's own rule for "this segment is probably not speech":
    high no-speech probability *and* low confidence. Missing values -> keep."""
    try:
        return float(no_speech_prob) > 0.6 and float(avg_logprob) < -1.0
    except (TypeError, ValueError):
        return False
