"""Groq Whisper adapter (primary ASR provider, free tier).

Sends each chunk as 16 kHz mono WAV to Groq's OpenAI-compatible
``audio.transcriptions`` endpoint with ``response_format="verbose_json"``.

Word and segment timestamps are requested. Measured on 29 Nov 2026: Groq
returns both; words carry punctuation, segments are coarse. ``_parse_response``
accepts every shape:
  1. ``words`` (+ ``segments``) -> one segment per sentence; words inside a
     segment flagged by no_speech_prob / avg_logprob are dropped (preferred)
  2. only ``segments``          -> used as they are, minus flagged ones
  3. only ``text``              -> one segment covering the chunk

The API key is read from GROQ_API_KEY and never appears in errors or logs.

Owner: T04. Ask T04 before editing.
"""

from __future__ import annotations

import logging
import os
from typing import Any, Optional

from .base import ASRAdapter, ASRError, ASRResult, ErrorCode, build_result, is_probable_hallucination
from .preprocess import PreparedAudio

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "whisper-large-v3-turbo"
# Groq rejects uploads above 25 MB (free tier). 16 kHz mono WAV is 32 kB/s,
# so one request can carry ~13 minutes; 20 s chunks are ~640 kB.
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
# Whisper reads at most 224 prompt tokens; ~600 characters stays well below.
MAX_PROMPT_CHARS = 600
# When only word timestamps come back, start a new segment after a pause this long.
_WORD_GAP_S = 1.0

# Whisper copies the writing style of its prompt. Measured on 29 Nov 2026 with
# Groq: a prompt without punctuation (e.g. a lower-case previous chunk) gives a
# lower-case, unpunctuated chunk with a single segment, which then becomes the
# next prompt, so the problem carries on. Even the first chunk without any
# prompt sometimes came back unpunctuated. So for English the prompt always
# has punctuation: the previous text if it has some, else this neutral sentence.
STYLE_PROMPT = "Hello, everyone. Welcome to the meeting. Let's get started."


def build_prompt(previous: Optional[str], language: str) -> Optional[str]:
    """Prompt actually sent to Groq for one chunk."""
    prev = (previous or "").strip()
    if language != "en":
        return prev[-MAX_PROMPT_CHARS:] or None
    if prev and any(ch in prev for ch in ".?!,"):
        return prev[-MAX_PROMPT_CHARS:]
    return STYLE_PROMPT


class GroqAdapter(ASRAdapter):
    name = "groq"

    def __init__(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout_s: Optional[float] = None,
        max_retries: Optional[int] = None,
        client: Any = None,
    ) -> None:
        self.model = model or os.getenv("ASR_GROQ_MODEL", DEFAULT_MODEL)
        self._api_key = api_key if api_key is not None else os.getenv("GROQ_API_KEY", "")
        self._timeout_s = float(timeout_s if timeout_s is not None else os.getenv("ASR_GROQ_TIMEOUT_S", "30"))
        # The Groq SDK itself retries 429 / 5xx / connection errors with
        # exponential backoff and honours the Retry-After header.
        self._max_retries = int(max_retries if max_retries is not None else os.getenv("ASR_GROQ_MAX_RETRIES", "2"))
        self._client = client  # injected in tests; created lazily otherwise

    # ------------------------------------------------------------------ client
    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self._api_key.strip():
            raise ASRError(
                ErrorCode.ASR_AUTH_FAILED,
                "GROQ_API_KEY is not set. Put it in the .env file (never commit it).",
                provider=self.name,
            )
        try:
            from groq import Groq
        except ImportError as exc:
            raise ASRError(
                ErrorCode.ASR_UNAVAILABLE,
                "The 'groq' package is not installed (pip install -r backend/requirements-asr.txt).",
                provider=self.name,
            ) from exc
        self._client = Groq(api_key=self._api_key.strip(), timeout=self._timeout_s, max_retries=self._max_retries)
        return self._client

    # -------------------------------------------------------------- transcribe
    def _transcribe_prepared(
        self,
        prepared: PreparedAudio,
        *,
        language: str,
        offset_ms: int,
        prompt: Optional[str],
    ) -> ASRResult:
        wav = prepared.to_wav_bytes()
        if len(wav) > MAX_UPLOAD_BYTES:
            raise ASRError(
                ErrorCode.INVALID_AUDIO,
                "The audio is too long for one Groq request (over ~13 minutes). Send it in chunks.",
                provider=self.name,
            )
        client = self._get_client()
        kwargs: dict[str, Any] = {
            "file": ("chunk.wav", wav),
            "model": self.model,
            "language": language,
            "response_format": "verbose_json",
            # words: sentence-level timestamps (see _parse_response);
            # segment: no_speech_prob / avg_logprob for the hallucination filter.
            "timestamp_granularities": ["word", "segment"],
            "temperature": 0.0,
        }
        sent_prompt = build_prompt(prompt, language)
        if sent_prompt:
            kwargs["prompt"] = sent_prompt

        try:
            response = client.audio.transcriptions.create(**kwargs)
        except ASRError:
            raise
        except Exception as exc:
            raise self._map_exception(exc) from exc

        raw_segments, extra = _parse_response(response)
        result = build_result(
            raw_segments=raw_segments,
            prepared=prepared,
            language=language,
            offset_ms=offset_ms,
            provider=self.name,
            model=self.model,
        )
        result.extra.update(extra)
        result.extra["prompt_source"] = (
            "none" if not sent_prompt else "style" if sent_prompt == STYLE_PROMPT else "previous"
        )
        return result

    # ------------------------------------------------------------------ errors
    def _map_exception(self, exc: Exception) -> ASRError:
        try:
            import groq
        except ImportError:  # pragma: no cover - client was created, so groq exists
            groq = None  # type: ignore[assignment]

        message = self._safe_message(exc)
        code = ErrorCode.ASR_FAILED
        retry_after: Optional[float] = None

        if groq is not None:
            # APITimeoutError is a subclass of APIConnectionError: check it first.
            if isinstance(exc, groq.APITimeoutError):
                code = ErrorCode.ASR_TIMEOUT
            elif isinstance(exc, groq.APIConnectionError):
                code = ErrorCode.ASR_UNAVAILABLE
            elif isinstance(exc, groq.RateLimitError):
                code = ErrorCode.ASR_RATE_LIMITED
                retry_after = _retry_after_seconds(exc)
            elif isinstance(exc, (groq.AuthenticationError, groq.PermissionDeniedError)):
                code = ErrorCode.ASR_AUTH_FAILED
            elif isinstance(exc, groq.APIStatusError):
                status = getattr(exc, "status_code", 0) or 0
                code = ErrorCode.ASR_UNAVAILABLE if status >= 500 else ErrorCode.ASR_FAILED

        logger.warning("Groq transcription failed: %s (%s)", code.value, type(exc).__name__)
        return ASRError(code, message, provider=self.name, retry_after_s=retry_after)

    def _safe_message(self, exc: Exception) -> str:
        text = f"{type(exc).__name__}: {exc}"
        key = self._api_key.strip()
        if key:
            text = text.replace(key, "***")
        return text[:500]


def _retry_after_seconds(exc: Exception) -> Optional[float]:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    value = headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Response parsing (pure functions, unit-tested with all three shapes)
# ---------------------------------------------------------------------------
def _to_dict(response: Any) -> dict[str, Any]:
    if isinstance(response, dict):
        return response
    for attr in ("to_dict", "model_dump"):
        fn = getattr(response, attr, None)
        if callable(fn):
            try:
                data = fn()
                if isinstance(data, dict):
                    return data
            except Exception:  # pragma: no cover - fall through to __dict__
                pass
    if isinstance(response, str):
        return {"text": response}
    return dict(getattr(response, "__dict__", {}))


def _get(item: Any, key: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def _parse_response(response: Any) -> tuple[list[tuple[float, float, str]], dict[str, Any]]:
    """Return ``(segments, extra)``; segments are (start_s, end_s, text)."""
    data = _to_dict(response)
    segments = data.get("segments") or []
    words = data.get("words") or []
    extra: dict[str, Any] = {"timestamp_source": "text_only", "dropped_segments": 0}
    if isinstance(data.get("x_groq"), dict) and data["x_groq"].get("id"):
        extra["request_id"] = data["x_groq"]["id"]

    kept: list[tuple[float, float, str]] = []
    dropped_ranges: list[tuple[float, float]] = []
    for seg in segments:
        start, end = float(_get(seg, "start", 0.0)), float(_get(seg, "end", 0.0))
        if is_probable_hallucination(_get(seg, "no_speech_prob"), _get(seg, "avg_logprob")):
            extra["dropped_segments"] += 1
            dropped_ranges.append((start, end))
            continue
        kept.append((start, end, str(_get(seg, "text", ""))))

    if words:
        # Preferred: Groq's own segments are coarse (often one per 20 s chunk,
        # or split mid-sentence), but its words carry punctuation and exact
        # times, so they give one segment per sentence. Words inside a segment
        # judged to be a hallucination are dropped with it.
        def keep(w: Any) -> bool:
            mid = (float(_get(w, "start", 0.0)) + float(_get(w, "end", 0.0))) / 2
            return not any(a <= mid <= b for a, b in dropped_ranges)

        extra["timestamp_source"] = "words"
        return _group_words([w for w in words if keep(w)]), extra

    if segments:
        extra["timestamp_source"] = "segments"
        return kept, extra

    text = str(data.get("text") or "")
    duration = data.get("duration")
    end = float(duration) if duration else 1e9  # clamped to the chunk length later
    return ([(0.0, end, text)] if text.strip() else []), extra


def _group_words(words: list[Any]) -> list[tuple[float, float, str]]:
    """Group word timestamps into segments at sentence ends and long pauses."""
    out: list[tuple[float, float, str]] = []
    cur: list[str] = []
    seg_start = seg_end = 0.0
    for w in words:
        token = str(_get(w, "word", "")).strip()
        if not token:
            continue
        start = float(_get(w, "start", seg_end))
        end = float(_get(w, "end", start))
        if cur and start - seg_end > _WORD_GAP_S:
            out.append((seg_start, seg_end, " ".join(cur)))
            cur = []
        if not cur:
            seg_start = start
        cur.append(token)
        seg_end = end
        if token[-1:] in ".?!":
            out.append((seg_start, seg_end, " ".join(cur)))
            cur = []
    if cur:
        out.append((seg_start, seg_end, " ".join(cur)))
    return out
