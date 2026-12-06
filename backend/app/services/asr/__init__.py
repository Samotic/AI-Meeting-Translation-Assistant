"""T04 speech recognition (ASR) service.

Quick use:

    from app.services.asr import get_asr_adapter, ASRError

    asr = get_asr_adapter()            # reads ASR_PROVIDER / ASR_FALLBACK
    try:
        result = asr.transcribe(chunk_bytes, language="en", offset_ms=40_000, prompt=prev_text)
        for seg in result.segments:    # start_ms / end_ms are session-relative
            print(seg.start_ms, seg.end_ms, seg.text)
    except ASRError as err:
        print(err.code.value, err.message)   # store as status="failed", error_code=err.code.value

In FastAPI use ``await asr.atranscribe(...)``. Full guide: docs/asr/integration.md

Environment variables (this module does NOT read .env itself; the app or
script that imports it is responsible for loading configuration):

    ASR_PROVIDER   groq | local | mock          (default: groq)
    ASR_FALLBACK   none | local | mock          (default: none)
    GROQ_API_KEY   required for groq
    ASR_GROQ_MODEL         default whisper-large-v3-turbo
    ASR_LOCAL_MODEL        default base.en (small.en = more accurate, slower)

A provider may be written as "name:model", e.g. "groq:whisper-large-v3".

Owner: T04 (AI Speech Recognition & Transcription). Ask T04 before editing.
"""

from __future__ import annotations

import os
from typing import Optional

from .base import (
    ASRAdapter,
    ASRError,
    ASRResult,
    ASRSegment,
    DEFAULT_LANGUAGE,
    ErrorCode,
)

__all__ = [
    "ASRAdapter",
    "ASRError",
    "ASRResult",
    "ASRSegment",
    "DEFAULT_LANGUAGE",
    "ErrorCode",
    "PROVIDERS",
    "create_adapter",
    "get_asr_adapter",
]

PROVIDERS = ("groq", "local", "mock")


def create_adapter(spec: str) -> ASRAdapter:
    """Create one adapter from "groq", "local", "mock" or "name:model"."""
    name, _, model = spec.strip().lower().partition(":")
    model = model or None
    if name == "groq":
        from .groq_adapter import GroqAdapter

        return GroqAdapter(model=model)
    if name == "local":
        from .local_adapter import LocalWhisperAdapter

        return LocalWhisperAdapter(model=model)
    if name == "mock":
        from .mock_adapter import MockAdapter

        return MockAdapter()
    raise ValueError(f"Unknown ASR provider '{spec}'. Use one of: {', '.join(PROVIDERS)}")


def get_asr_adapter(provider: Optional[str] = None, fallback: Optional[str] = None) -> ASRAdapter:
    """Return the configured adapter, wrapped with automatic fallback if set."""
    provider = (provider or os.getenv("ASR_PROVIDER") or "groq").strip().lower()
    fallback = (fallback or os.getenv("ASR_FALLBACK") or "none").strip().lower()

    primary = create_adapter(provider)
    if fallback in ("", "none", "off", "false", "0"):
        return primary
    if fallback.partition(":")[0] == provider.partition(":")[0]:
        return primary  # falling back to the same provider makes no sense
    if fallback.partition(":")[0] not in PROVIDERS:
        raise ValueError(f"Unknown ASR fallback '{fallback}'. Use none or one of: {', '.join(PROVIDERS)}")

    from .fallback import FallbackAdapter

    return FallbackAdapter(primary, lambda: create_adapter(fallback), fallback_name=fallback)
