"""Mock summary: no AI, no key, no network. Builds a summary-shaped Markdown
from the transcript itself, so UI, API and storage can be built and tested
without a Groq key. Never use it as a real summary.

Owner: T04. Ask T04 before editing.
"""

from __future__ import annotations

from .base import SummaryResult, Summarizer


class MockSummarizer(Summarizer):
    name = "mock"
    model = "mock"

    def _summarize_lines(self, lines: list[str]) -> SummaryResult:
        first, last = lines[0], lines[-1]
        start = first[1:6] if first.startswith("[") else "00:00"
        end = last[1:6] if last.startswith("[") else "00:00"
        topics = "\n".join(f"- {ln}" for ln in lines[:3])
        markdown = (
            "# Meeting summary\n\n"
            "## Overview\n"
            f"MOCK SUMMARY (no AI was used). The transcript has {len(lines)} lines, from {start} to {end}.\n\n"
            "## Topics discussed\n"
            "### First lines of the transcript\n"
            f"{topics}\n\n"
            "## Decisions\nNone stated.\n\n"
            "## Action items\nNone stated.\n\n"
            "## Open questions\nNone stated.\n"
        )
        return SummaryResult(markdown=markdown, provider=self.name, model=self.model, requests=0, parts=1)
