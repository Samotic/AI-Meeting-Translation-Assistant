"""Real Groq summary (ASR_RUN_LIVE=1 and GROQ_API_KEY): one short request."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.services.summary import get_summarizer

REPO_ROOT = Path(__file__).resolve().parents[3]

TRANSCRIPT = """[00:00.0 - 00:03.0] Hi everyone, thanks for joining.
[00:03.0 - 00:07.0] The download button doesn't work on mobile phones.
[00:07.0 - 00:10.0] That one is important. James, please focus on it tomorrow.
[00:10.0 - 00:12.0] No problem. I will send an update in the afternoon.
[00:12.0 - 00:15.0] Great. If it is fixed, we release on Thursday."""


@pytest.mark.live
def test_real_groq_summary():
    if not os.getenv("GROQ_API_KEY"):
        try:
            from dotenv import load_dotenv

            load_dotenv(REPO_ROOT / ".env")
        except ImportError:
            pass
    if not os.getenv("GROQ_API_KEY", "").strip():
        pytest.fail("GROQ_API_KEY is not set (environment or .env)")
    result = get_summarizer("groq").summarize(TRANSCRIPT)
    print("\nSUMMARY:\n" + result.markdown)
    assert result.missing_headings == []
    assert "James" in result.markdown and "Thursday" in result.markdown
    assert result.requests == 1 and result.tokens > 0
