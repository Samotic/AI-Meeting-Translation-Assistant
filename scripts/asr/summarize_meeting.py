"""T04 prototype: meeting transcript -> structured English summary with headings.

Input is a transcript made by transcribe_demo.py (.txt with one
"[00:00.9 - 00:02.0] text" line per segment, or .json). The summary is made
with a Groq chat model, using the same free GROQ_API_KEY as the ASR.

    python scripts/asr/transcribe_demo.py meeting.m4a --out private/transcripts/meeting.txt
    python scripts/asr/summarize_meeting.py private/transcripts/meeting.txt --out private/transcripts/meeting_summary.md

Long meetings: the free tier allows about 8,000 tokens per minute for the
default model, so a long transcript is cut into parts, each part becomes short
notes, and the notes become the final summary (map -> reduce). The script
waits between requests so it stays under that limit.

The model is told to use only what the transcript says. It is still a
language model: check names, numbers and deadlines against the transcript.

Owner: T04. A prototype for the "summary at the end of the meeting" request;
if another team member owns the summary feature, their module wins.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Optional

from _common import bootstrap

bootstrap()

DEFAULT_MODEL = "openai/gpt-oss-120b"
# One request holds at most this many transcript characters (~1 token per 4 chars).
PART_CHARS = 9_000
# Stay below the free tier's tokens-per-minute limit (8,000 for gpt-oss-120b, 30 Nov 2026).
TOKENS_PER_MINUTE = int(os.getenv("ASR_SUMMARY_TPM", "7000"))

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
Bullets, each with the time [mm:ss] where the decision was made. If there are none, write exactly "None stated." (no time).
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

LINE = re.compile(r"^\[(\d+:\d+(?:\.\d+)?) - (\d+:\d+(?:\.\d+)?)\]\s*(.*)$")


# ------------------------------------------------------------------ transcript
def load_transcript(path: Path) -> list[str]:
    """Transcript lines '[mm:ss.s - mm:ss.s] text' (from .txt or .json)."""
    if path.suffix.lower() == ".json":
        from app.services.asr.base import ASRSegment
        from app.services.asr.chunking import format_transcript

        data = json.loads(path.read_text(encoding="utf-8"))
        segs = [ASRSegment(int(s["start_ms"]), int(s["end_ms"]), str(s["text"])) for s in data["segments"]]
        text = format_transcript(segs)
    else:
        text = path.read_text(encoding="utf-8")
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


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
    first, last = LINE.match(part[0]), LINE.match(part[-1])
    if first and last:
        return f"{first.group(1)}-{last.group(2)}"
    return "unknown"


# -------------------------------------------------------------- token pacing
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
            print(f"  waiting {pause:.0f} s for the per-minute token limit ...", flush=True)
            self.sleep(pause)

    def record(self, tokens: int) -> None:
        self.used.append((self.clock(), tokens))


def estimate_tokens(text: str, max_out: int) -> int:
    return len(text) // 3 + max_out  # generous: English is ~4 chars per token


# ----------------------------------------------------------------- the model
class Summarizer:
    def __init__(self, client: Any, model: str = DEFAULT_MODEL, pacer: Optional[TokenPacer] = None) -> None:
        self.client, self.model = client, model
        self.pacer = pacer or TokenPacer(TOKENS_PER_MINUTE)
        self.requests = 0
        self.tokens = 0

    def _ask(self, user: str, max_out: int) -> str:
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
        resp = self.client.chat.completions.create(**kwargs)
        used = getattr(getattr(resp, "usage", None), "total_tokens", None) or estimate_tokens(user, max_out)
        self.pacer.record(int(used))
        self.requests += 1
        self.tokens += int(used)
        content = (resp.choices[0].message.content or "").strip()
        if not content:
            raise RuntimeError("The model returned an empty answer (try again, or raise max tokens).")
        return content

    def summarize(self, lines: list[str]) -> str:
        parts = split_parts(lines)
        if len(parts) == 1:
            return self._ask(FORMAT + "\nTranscript:\n" + "\n".join(lines), 2500)
        notes = []
        for i, part in enumerate(parts, 1):
            print(f"  part {i}/{len(parts)} ({span_of(part)}) ...", flush=True)
            text = self._ask(NOTES.format(span=span_of(part)) + "\n\nTranscript part:\n" + "\n".join(part), 1200)
            notes.append(f"Notes for {span_of(part)}:\n{text}")
        print("  combining the notes ...", flush=True)
        return self._ask(
            "Below are notes on consecutive parts of ONE meeting, in order. Merge them into one summary; "
            "join topics that continue across parts.\n\n" + FORMAT + "\n\n" + "\n\n".join(notes), 2500)


def make_client() -> Any:
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        sys.exit("GROQ_API_KEY is not set. Put it in the .env file (never commit it).")
    from groq import Groq

    return Groq(api_key=key, timeout=60, max_retries=3)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("transcript", type=Path, help="transcript .txt or .json from transcribe_demo.py --out")
    p.add_argument("--model", default=os.getenv("ASR_SUMMARY_MODEL", DEFAULT_MODEL))
    p.add_argument("--out", type=Path, help="save the summary (.md)")
    args = p.parse_args()

    lines = load_transcript(args.transcript)
    if not lines:
        print("The transcript is empty: nothing to summarise.")
        return 2
    words = sum(len(LINE.sub(r"\3", ln).split()) for ln in lines)
    print(f"Transcript: {len(lines)} lines, {words} words, {len(split_parts(lines))} part(s). Model: {args.model}")

    summarizer = Summarizer(make_client(), args.model)
    t0 = time.perf_counter()
    try:
        summary = summarizer.summarize(lines)
    except Exception as exc:  # groq errors: show type and message, never the key
        key = os.getenv("GROQ_API_KEY", "")
        msg = f"{type(exc).__name__}: {exc}"
        print("Failed: " + (msg.replace(key, "***") if key else msg)[:400])
        return 1
    took = time.perf_counter() - t0

    print()
    print(summary)
    print()
    print(f"{summarizer.requests} request(s), {summarizer.tokens} tokens, {took:.1f} s "
          f"(of which {summarizer.pacer.waited_s:.0f} s waiting for the rate limit)")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(summary + "\n", encoding="utf-8")
        print(f"Saved the summary to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
