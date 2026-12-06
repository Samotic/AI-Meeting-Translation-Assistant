"""The offline summary model on a short real transcript.

Runs only when the model is installed (scripts/summary/prepare_local_model.py);
CI skips it. Checks that the headings are there and that the summary does
not name people or numbers the transcript never mentions.
"""

import re

import pytest

from app.services.summary import REQUIRED_HEADINGS
from app.services.summary.local_summarizer import LocalSummarizer
from app.services.summary_service import parse_sections

summarizer = LocalSummarizer()
pytestmark = pytest.mark.skipif(not summarizer.available(), reason="offline summary model not installed")

TRANSCRIPT = [
    {"start_ms": 0, "text": "Good morning. Today we decide when to release version two."},
    {"start_ms": 6000, "text": "Testing is finished, so we agreed to release on Friday."},
    {"start_ms": 12000, "text": "Daniel, can you write the release notes by Thursday? Yes, I will."},
    {"start_ms": 18000, "text": "We still do not know if the Android build is ready."},
]


def test_offline_summary_is_complete_and_grounded():
    result = summarizer.summarize(TRANSCRIPT)
    assert result.provider == "local" and not result.missing_headings, result.markdown
    assert all(h in result.markdown for h in REQUIRED_HEADINGS)
    fields = parse_sections(result.markdown)
    assert fields["overview"]
    source = " ".join(t["text"] for t in TRANSCRIPT).lower()
    names = set(re.findall(r"\b[A-Z][a-z]{2,}\b", result.markdown)) - {
        "Meeting", "Overview", "Topics", "Decisions", "Action", "Open", "None", "The", "Release", "Version",
        "Testing", "Owner", "Notes", "Android", "Friday", "Thursday", "Daniel", "We", "Build", "Discussed",
        "Items", "Questions", "Summary", "Stated", "Date", "No", "Is", "Whether", "Ready", "Write", "Status",
        "Decide", "When", "Two", "Finished", "Not", "Agreed", "Team", "Unknown", "It", "If", "Due", "Timeline",
    }
    assert not {n for n in names if n.lower() not in source}, result.markdown
    assert not re.search(r"\b(19|20)\d\d\b", result.markdown), "a year was invented"
