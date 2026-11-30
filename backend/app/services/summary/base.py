"""Meeting summary: shared types, input handling and errors.

Owner: T04 (also owns the summary feature). Ask T04 before editing.
"""

from __future__ import annotations

import asyncio
import re
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Iterable, Optional, Union


class SummaryErrorCode(str, Enum):
    EMPTY_TRANSCRIPT = "EMPTY_TRANSCRIPT"          # nothing to summarise
    SUMMARY_FAILED = "SUMMARY_FAILED"              # provider rejected the request or answered nothing
    SUMMARY_TIMEOUT = "SUMMARY_TIMEOUT"            # provider did not answer in time
    SUMMARY_RATE_LIMITED = "SUMMARY_RATE_LIMITED"  # free-tier limit reached (HTTP 429)
    SUMMARY_AUTH_FAILED = "SUMMARY_AUTH_FAILED"    # API key missing or wrong
    SUMMARY_UNAVAILABLE = "SUMMARY_UNAVAILABLE"    # no internet, provider down, package missing


RETRYABLE = {
    SummaryErrorCode.SUMMARY_TIMEOUT,
    SummaryErrorCode.SUMMARY_RATE_LIMITED,
    SummaryErrorCode.SUMMARY_UNAVAILABLE,
}


class SummaryError(Exception):
    """Raised instead of returning an empty or partial summary."""

    def __init__(
        self,
        code: SummaryErrorCode,
        message: str,
        *,
        provider: Optional[str] = None,
        retry_after_s: Optional[float] = None,
    ) -> None:
        super().__init__(f"{code.value}: {message}")
        self.code = code
        self.message = message
        self.provider = provider
        self.retry_after_s = retry_after_s

    @property
    def retryable(self) -> bool:
        return self.code in RETRYABLE

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_code": self.code.value,
            "message": self.message,
            "provider": self.provider,
            "retryable": self.retryable,
            "retry_after_s": self.retry_after_s,
        }


REQUIRED_HEADINGS = (
    "# Meeting summary",
    "## Overview",
    "## Topics discussed",
    "## Decisions",
    "## Action items",
    "## Open questions",
)


@dataclass
class SummaryResult:
    markdown: str                 # the summary, Markdown with the headings above
    provider: str
    model: str
    requests: int = 0             # model requests made
    tokens: int = 0               # tokens used (as reported by the provider)
    parts: int = 1                # transcript parts (1 = summarised in one go)
    processing_ms: int = 0        # wall time, including waiting for rate limits
    waited_ms: int = 0            # of which waiting for the per-minute token limit
    missing_headings: list[str] = field(default_factory=list)  # should be empty

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------- the input
TranscriptInput = Union[str, Iterable[Any]]

_FULL_LINE = re.compile(r"^\[(\d+):(\d+(?:\.\d+)?)\s*-\s*\d+:\d+(?:\.\d+)?\]\s*(.*)$")
_SHORT_LINE = re.compile(r"^\[\d+:\d{2}\]\s")


def _mmss(ms: int) -> str:
    total = max(int(ms), 0) // 1000
    return f"{total // 60:02d}:{total % 60:02d}"


def _field(item: Any, key: str) -> Any:
    return item.get(key) if isinstance(item, dict) else getattr(item, key, None)


def transcript_lines(transcript: TranscriptInput) -> list[str]:
    """Transcript as compact lines ``[mm:ss] text`` (start time only).

    Accepts:
    - ``ASRSegment`` objects, or dicts / DB rows with ``start_ms`` and ``text``
      (``original_text`` also works) - what T03/T06 store per segment;
    - text with one ``[00:00.9 - 00:02.0] text`` line per segment, as written
      by ``transcribe_demo.py --out``;
    - plain text (used line by line, without times).
    The short time format saves about a quarter of the tokens, which matters
    under the free tier's tokens-per-minute limit.
    """
    lines: list[str] = []
    if isinstance(transcript, str):
        for raw in transcript.splitlines():
            raw = raw.strip()
            if not raw:
                continue
            m = _FULL_LINE.match(raw)
            if m:
                ms = int((int(m.group(1)) * 60 + float(m.group(2))) * 1000)
                text = m.group(3).strip()
                if text:
                    lines.append(f"[{_mmss(ms)}] {text}")
            else:
                lines.append(raw)
        return lines
    for seg in transcript:
        text = _field(seg, "text") or _field(seg, "original_text") or ""
        text = " ".join(str(text).split())
        if not text:
            continue
        start = _field(seg, "start_ms")
        lines.append(f"[{_mmss(int(start))}] {text}" if start is not None else text)
    return lines


def check_headings(markdown: str) -> list[str]:
    return [h for h in REQUIRED_HEADINGS if not re.search(rf"(?m)^{re.escape(h)}\s*$", markdown)]


# --------------------------------------------------------------- interface
class Summarizer(ABC):
    name: str = "base"
    model: str = ""

    def summarize(self, transcript: TranscriptInput) -> SummaryResult:
        """Summarise a finished meeting. Raises SummaryError on any failure."""
        lines = transcript_lines(transcript)
        if not lines:
            raise SummaryError(
                SummaryErrorCode.EMPTY_TRANSCRIPT, "The transcript is empty: nothing to summarise.",
                provider=self.name,
            )
        t0 = time.perf_counter()
        result = self._summarize_lines(lines)
        result.processing_ms = int((time.perf_counter() - t0) * 1000)
        result.missing_headings = check_headings(result.markdown)
        return result

    async def asummarize(self, transcript: TranscriptInput) -> SummaryResult:
        """Async version for FastAPI: runs in a worker thread."""
        return await asyncio.to_thread(self.summarize, transcript)

    @abstractmethod
    def _summarize_lines(self, lines: list[str]) -> SummaryResult:
        """Provider work. ``lines`` is non-empty, in ``[mm:ss] text`` form."""
