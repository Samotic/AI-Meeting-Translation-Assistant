"""T04: meeting transcript -> English summary with headings (command line).

Uses the backend summary service (backend/app/services/summary), the same
code the app calls when a meeting is finished.

    python scripts/asr/transcribe_demo.py meeting.m4a --out private/transcripts/meeting.txt
    python scripts/asr/summarize_meeting.py private/transcripts/meeting.txt --out private/transcripts/meeting_summary.md
    python scripts/asr/summarize_meeting.py meeting.txt --provider mock     # no key, no AI

Input: a transcript from transcribe_demo.py --out (.txt or .json), or plain text.
Settings come from .env (GROQ_API_KEY, SUMMARY_PROVIDER, SUMMARY_GROQ_MODEL).

It is a language model: check names, numbers and dates against the transcript.

Owner: T04.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from _common import bootstrap

bootstrap()

from app.services.summary import SummaryError, get_summarizer, transcript_lines  # noqa: E402


def load_transcript(path: Path):
    """Segments from a .json transcript, otherwise the text itself."""
    if path.suffix.lower() == ".json":
        return json.loads(path.read_text(encoding="utf-8"))["segments"]
    return path.read_text(encoding="utf-8")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("transcript", type=Path, help="transcript .txt or .json from transcribe_demo.py --out")
    p.add_argument("--provider", help="groq | mock | groq:<model> (default: SUMMARY_PROVIDER or groq)")
    p.add_argument("--out", type=Path, help="save the summary (.md)")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="  %(message)s")
    for noisy in ("httpx", "groq"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    if not args.transcript.is_file():
        print(f"Transcript not found: {args.transcript}")
        return 2
    transcript = load_transcript(args.transcript)
    lines = transcript_lines(transcript)
    words = sum(len(ln.split()) - (1 if ln.startswith("[") else 0) for ln in lines)
    try:
        summarizer = get_summarizer(args.provider)
    except ValueError as exc:
        p.error(str(exc))
    print(f"Transcript: {len(lines)} lines, {words} words. Provider: {summarizer.name} ({summarizer.model})")

    try:
        result = summarizer.summarize(transcript)
    except SummaryError as err:
        print(f"Failed: {err.code.value} - {err.message}")
        return 1

    print()
    print(result.markdown)
    print()
    print(f"{result.requests} request(s) in {result.parts} part(s), {result.tokens} tokens, "
          f"{result.processing_ms / 1000:.1f} s (of which {result.waited_ms / 1000:.0f} s waiting for the rate limit)")
    if result.missing_headings:
        print("Warning: missing headings: " + ", ".join(result.missing_headings))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(result.markdown + "\n", encoding="utf-8")
        print(f"Saved the summary to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
