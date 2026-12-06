"""Meeting summary with a Groq chat model (free tier, same GROQ_API_KEY as the ASR).

Short transcripts are summarised in one request. Long ones are cut into
parts; each part becomes short notes, then the notes become one summary
(map -> reduce). The free tier allows about 8,000 tokens per minute for every
Groq chat model (30 Nov 2026), so ``TokenPacer`` waits between requests to
stay under it. Measured: a 25-minute meeting took 4.2 minutes, mostly waiting.

The model is told to use only what the transcript says. The transcript has
no speaker labels, so an owner is named only when the text itself says who
(the first version once gave a task to the wrong person; see
docs/asr/evaluation.md).

Owner: T04. Ask T04 before editing.
"""

from __future__ import annotations

import logging
import os
import re
import time
from collections import deque
from typing import Any, Callable, Optional

from .base import SummaryError, SummaryErrorCode, SummaryResult, Summarizer

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "openai/gpt-oss-120b"
# One request holds at most this many transcript characters (~4 chars per token).
PART_CHARS = 9_000
FINAL_MAX_TOKENS = 2_500
NOTES_MAX_TOKENS = 1_200

SYSTEM = (
    "You write meeting summaries from automatic speech-recognition transcripts. "
    "Use ONLY information stated in the transcript. Never invent names, numbers, dates, "
    "owners or decisions. If something is unclear or missing, say 'not stated'. "
    "The transcript may contain recognition errors; do not guess what a garbled word meant. "
    "The transcript has NO speaker labels: a name next to a sentence is usually the person "
    "being spoken to, not the speaker. Name a person as the owner of a task only when the "
    "text itself says so (e.g. 'Daniel, can you connect the service?' - 'Yes.'); otherwise "
    "write 'owner not stated'. "
    "Write in English, plain and short."
)

FORMAT = """Write the summary in Markdown with exactly these headings:

# Meeting summary
## Overview
2-4 sentences: what the meeting was about and its main outcome.
## Topics discussed
One ### sub-heading per topic, in the order discussed, with 1-4 bullets each.
## Decisions
Only what the group agreed to do or not do (not status updates, facts or proposals), as bullets,
each with the time [mm:ss] where the decision was made. If there are none, write exactly "None stated." (no time).
## Action items
Every task someone agreed to or was asked to do ("I can take ...", "I will ...", "can you ...? - yes", "we should ..."),
as "Owner - task - due date" bullets with [mm:ss]; write "owner not stated" / "no date" when missing.
If there are none, write exactly "None stated." (no time).
## Open questions
Bullets, or exactly "None stated."
"""

NOTES = """These are notes on ONE PART of a longer meeting (time range {span}).
List, as short bullets with [mm:ss] times: topics discussed, decisions, action items
(every task someone agreed to or was asked to do; owner only if the text names them,
otherwise "owner not stated"; due date if stated), open questions. Only what this part says.
Do not write a summary heading."""

MERGE = ("Below are notes on consecutive parts of ONE meeting, in order. Merge them into one summary. "
         "Join topics that continue across parts. The same decision, task or question may appear in "
         "several notes: list it ONCE, with the time it was first mentioned. If the notes name different "
         "owners for it, or only some name one, write 'owner not stated'. Keep the whole summary "
         "about as long as a summary of one part.\n\n")

_TIME = re.compile(r"^\[(\d+:\d{2})\]")
_FENCE = re.compile(r"^```(?:markdown|md)?\s*\n(.*?)\n```\s*$", re.S)


def split_parts(lines: list[str], part_chars: int = PART_CHARS) -> list[list[str]]:
    """Cut the transcript into parts at line borders, each at most part_chars."""
    parts: list[list[str]] = [[]]
    size = 0
    for ln in lines:
        if parts[-1] and size + len(ln) + 1 > part_chars:
            parts.append([])
            size = 0
        parts[-1].append(ln)
        size += len(ln) + 1
    return [p for p in parts if p]


def span_of(part: list[str]) -> str:
    first, last = _TIME.match(part[0]), _TIME.match(part[-1])
    return f"{first.group(1)}-{last.group(1)}" if first and last else "unknown"


def estimate_tokens(text: str, max_out: int) -> int:
    return len(text) // 3 + max_out  # generous: English is ~4 chars per token


def clean_markdown(text: str) -> str:
    text = text.strip()
    m = _FENCE.match(text)  # some answers wrap the whole summary in ```markdown
    return m.group(1).strip() if m else text


class TokenPacer:
    """Waits before a request so the tokens of the last 60 s stay under the limit."""

    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.per_minute = per_minute
        self.clock, self.sleep = clock, sleep
        self.used: deque[tuple[float, int]] = deque()
        self.waited_s = 0.0

    def _in_window(self) -> int:
        now = self.clock()
        while self.used and now - self.used[0][0] >= 60:
            self.used.popleft()
        return sum(n for _, n in self.used)

    def wait_for(self, estimate: int) -> None:
        while True:
            in_window = self._in_window()  # also forgets requests older than 60 s
            if not self.used or in_window + estimate <= self.per_minute:
                return
            pause = max(0.5, 60 - (self.clock() - self.used[0][0]))
            self.waited_s += pause
            logger.info("Summary: waiting %.0f s for the per-minute token limit", pause)
            self.sleep(pause)

    def record(self, tokens: int) -> None:
        self.used.append((self.clock(), tokens))


class GroqSummarizer(Summarizer):
    name = "groq"

    def __init__(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        client: Any = None,
        tokens_per_minute: Optional[int] = None,
        timeout_s: Optional[float] = None,
        max_retries: Optional[int] = None,
        pacer: Optional[TokenPacer] = None,
    ) -> None:
        self.model = model or os.getenv("SUMMARY_GROQ_MODEL", DEFAULT_MODEL)
        self._api_key = api_key if api_key is not None else os.getenv("GROQ_API_KEY", "")
        self._timeout_s = float(timeout_s if timeout_s is not None else os.getenv("SUMMARY_TIMEOUT_S", "60"))
        self._max_retries = int(max_retries if max_retries is not None else os.getenv("SUMMARY_MAX_RETRIES", "3"))
        tpm = int(tokens_per_minute if tokens_per_minute is not None else os.getenv("SUMMARY_TPM", "7000"))
        self.pacer = pacer or TokenPacer(tpm)
        self._client = client

    # ------------------------------------------------------------------ client
    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self._api_key.strip():
            raise SummaryError(SummaryErrorCode.SUMMARY_AUTH_FAILED,
                               "GROQ_API_KEY is not set. Put it in the .env file (never commit it).",
                               provider=self.name)
        try:
            from groq import Groq
        except ImportError as exc:
            raise SummaryError(SummaryErrorCode.SUMMARY_UNAVAILABLE,
                               "The 'groq' package is not installed (pip install -r backend/requirements-asr.txt).",
                               provider=self.name) from exc
        self._client = Groq(api_key=self._api_key.strip(), timeout=self._timeout_s, max_retries=self._max_retries)
        return self._client

    # -------------------------------------------------------------- summarise
    def _summarize_lines(self, lines: list[str]) -> SummaryResult:
        result = SummaryResult(markdown="", provider=self.name, model=self.model)
        waited_before = self.pacer.waited_s
        parts = split_parts(lines)
        result.parts = len(parts)
        if len(parts) == 1:
            text = self._ask(FORMAT + "\nTranscript:\n" + "\n".join(lines), FINAL_MAX_TOKENS, result)
        else:
            notes = []
            for part in parts:
                prompt = NOTES.format(span=span_of(part)) + "\n\nTranscript part:\n" + "\n".join(part)
                notes.append(f"Notes for {span_of(part)}:\n" + self._ask(prompt, NOTES_MAX_TOKENS, result))
            text = self._ask(MERGE + FORMAT + "\n\n" + "\n\n".join(notes), FINAL_MAX_TOKENS, result)
        result.markdown = clean_markdown(text)
        result.waited_ms = int((self.pacer.waited_s - waited_before) * 1000)
        return result

    def _ask(self, user: str, max_out: int, result: SummaryResult) -> str:
        client = self._get_client()
        self.pacer.wait_for(estimate_tokens(SYSTEM + user, max_out))
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            "temperature": 0.2,
            "max_completion_tokens": max_out,
        }
        if self.model.startswith("openai/gpt-oss"):
            kwargs["reasoning_effort"] = "low"
            kwargs["include_reasoning"] = False
        try:
            resp = client.chat.completions.create(**kwargs)
        except SummaryError:
            raise
        except Exception as exc:
            raise self._map_exception(exc) from exc
        used = getattr(getattr(resp, "usage", None), "total_tokens", None) or estimate_tokens(user, max_out)
        self.pacer.record(int(used))
        result.requests += 1
        result.tokens += int(used)
        try:
            content = (resp.choices[0].message.content or "").strip()
        except (AttributeError, IndexError):
            content = ""
        if not content:
            raise SummaryError(SummaryErrorCode.SUMMARY_FAILED,
                               "The model returned an empty answer.", provider=self.name)
        return content

    # ------------------------------------------------------------------ errors
    def _map_exception(self, exc: Exception) -> SummaryError:
        try:
            import groq
        except ImportError:  # pragma: no cover - the client exists, so groq does
            groq = None  # type: ignore[assignment]
        code = SummaryErrorCode.SUMMARY_FAILED
        retry_after: Optional[float] = None
        if groq is not None:
            if isinstance(exc, groq.APITimeoutError):  # subclass of APIConnectionError: first
                code = SummaryErrorCode.SUMMARY_TIMEOUT
            elif isinstance(exc, groq.APIConnectionError):
                code = SummaryErrorCode.SUMMARY_UNAVAILABLE
            elif isinstance(exc, groq.RateLimitError):
                code = SummaryErrorCode.SUMMARY_RATE_LIMITED
                retry_after = _retry_after_seconds(exc)
            elif isinstance(exc, (groq.AuthenticationError, groq.PermissionDeniedError)):
                code = SummaryErrorCode.SUMMARY_AUTH_FAILED
            elif isinstance(exc, groq.APIStatusError):
                status = getattr(exc, "status_code", 0) or 0
                code = SummaryErrorCode.SUMMARY_UNAVAILABLE if status >= 500 else SummaryErrorCode.SUMMARY_FAILED
        message = f"{type(exc).__name__}: {exc}"
        key = self._api_key.strip()
        if key:
            message = message.replace(key, "***")
        logger.warning("Groq summary failed: %s (%s)", code.value, type(exc).__name__)
        return SummaryError(code, message[:500], provider=self.name, retry_after_s=retry_after)


def _retry_after_seconds(exc: Exception) -> Optional[float]:
    headers = getattr(getattr(exc, "response", None), "headers", None)
    try:
        value = headers.get("retry-after") if headers else None
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None
