"""Meeting summary service: finished transcript -> summary with headings.

Quick use (T03, when a session is finished):

    from app.services.summary import get_summarizer, SummaryError

    summarizer = get_summarizer()          # reads SUMMARY_PROVIDER
    try:
        result = await summarizer.asummarize(segments)   # ASRSegment list or DB rows
        markdown = result.markdown                        # store and show this
    except SummaryError as err:
        status = "failed"; error_code = err.code.value    # err.retryable: try again later

``segments`` may be ``ASRSegment`` objects, dicts / rows with ``start_ms`` and
``text`` (or ``original_text``), or transcript text. Long meetings take minutes
on the free tier: run it as a background task. Full guide: docs/asr/integration.md (section 9).

Environment variables (this module does NOT read .env itself):

    SUMMARY_PROVIDER     groq | local | mock         (default: groq)
    SUMMARY_FALLBACK     optional second provider used when the first fails (e.g. local)
    GROQ_API_KEY         required for groq (the same key as the ASR)
    SUMMARY_GROQ_MODEL   default openai/gpt-oss-120b
    SUMMARY_TPM          tokens per minute to allow itself (default 7000; free tier is 8000)
    SUMMARY_TIMEOUT_S    per request (default 60)
    SUMMARY_MAX_RETRIES  Groq SDK retries for 429 / 5xx / network (default 3)

A provider may be written as "name:model", e.g. "groq:openai/gpt-oss-20b".

Owner: T04 (AI Speech Recognition & Transcription; also owns the summary). Ask T04 before editing.
"""

from __future__ import annotations

import os
from typing import Optional

from .base import (
    REQUIRED_HEADINGS,
    SummaryError,
    SummaryErrorCode,
    SummaryResult,
    Summarizer,
    transcript_lines,
)

__all__ = [
    "PROVIDERS",
    "REQUIRED_HEADINGS",
    "SummaryError",
    "SummaryErrorCode",
    "SummaryResult",
    "Summarizer",
    "get_summarizer",
    "transcript_lines",
]

PROVIDERS = ("groq", "local", "mock")


def get_summarizer(provider: Optional[str] = None, fallback: Optional[str] = None) -> Summarizer:
    """Return the configured summarizer ("groq", "local", "mock" or "groq:<model>"),
    wrapped with SUMMARY_FALLBACK when one is set (integration branch)."""
    primary = _one(provider or os.getenv("SUMMARY_PROVIDER") or "groq")
    second = (fallback if fallback is not None else os.getenv("SUMMARY_FALLBACK", "")).strip()
    if second and second.lower() not in ("none", primary.name):
        from .fallback_summarizer import FallbackSummarizer
        return FallbackSummarizer(primary, _one(second))
    return primary


def _one(spec: str) -> Summarizer:
    spec = spec.strip()
    name, _, model = spec.partition(":")
    name = name.lower()
    if name == "groq":
        from .groq_summarizer import GroqSummarizer

        return GroqSummarizer(model=model or None)
    if name == "local":
        from .local_summarizer import LocalSummarizer
        return LocalSummarizer()
    if name == "mock":
        from .mock_summarizer import MockSummarizer

        return MockSummarizer()
    raise ValueError(f"Unknown summary provider '{spec}'. Use one of: {', '.join(PROVIDERS)}")
