"""Meeting summary service, offline.

Groq is tested with the real Groq SDK talking to a fake HTTP server
(httpx.MockTransport), like the ASR tests: request building, the prompt
rules, splitting long meetings, pacing and error mapping, without a key."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app.services.asr.base import ASRSegment
from app.services.summary import (
    REQUIRED_HEADINGS,
    SummaryError,
    SummaryErrorCode,
    get_summarizer,
    transcript_lines,
)
from app.services.summary import groq_summarizer as gs
from app.services.summary.groq_summarizer import GroqSummarizer, TokenPacer
from app.services.summary.mock_summarizer import MockSummarizer

FAKE_KEY = "fake-groq-key-for-tests-0000"

GOOD = """# Meeting summary

## Overview
Short.

## Topics discussed
### Bugs
- Login bug fixed.

## Decisions
- Release on Thursday. [01:03]

## Action items
- James - fix the download button - tomorrow [00:56]

## Open questions
None stated."""


def chat_response(content, tokens=1000):
    return {
        "id": "chatcmpl-1", "object": "chat.completion", "created": 0, "model": "openai/gpt-oss-120b",
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": tokens // 2, "completion_tokens": tokens // 2, "total_tokens": tokens},
    }


def make(handler, **kwargs) -> GroqSummarizer:
    import groq

    client = groq.Groq(api_key=FAKE_KEY, http_client=httpx.Client(transport=httpx.MockTransport(handler)),
                       max_retries=0)
    kwargs.setdefault("pacer", TokenPacer(10**9))
    return GroqSummarizer(api_key=FAKE_KEY, client=client, **kwargs)


def answering(*contents, captured=None, status=200, headers=None):
    answers = list(contents)

    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(json.loads(request.read()))
        if status != 200:
            return httpx.Response(status, json={"error": {"message": f"bad, key {FAKE_KEY}"}}, headers=headers or {})
        text = answers.pop(0) if len(answers) > 1 else answers[0]
        return httpx.Response(200, json=chat_response(text))

    return handler


def lines(n, words=10):
    return "\n".join(f"[{i // 6:02d}:{(i % 6) * 10:04.1f} - {i // 6:02d}:{(i % 6) * 10 + 9:04.1f}] "
                     + " ".join(["word"] * words) for i in range(n))


# ------------------------------------------------------------------- input
def test_transcript_lines_from_segments_rows_and_text():
    segs = [ASRSegment(900, 2000, "Good morning."), ASRSegment(62_500, 64_000, "  "),
            ASRSegment(4_515_000, 4_517_000, "Thanks.")]
    assert transcript_lines(segs) == ["[00:00] Good morning.", "[75:15] Thanks."]
    rows = [{"start_ms": 21_500, "end_ms": 22_000, "original_text": "From the DB."}]
    assert transcript_lines(rows) == ["[00:21] From the DB."]
    text = "[00:00.9 - 00:02.0] Good morning.\n\n[01:02.5 - 01:04.0] Next.\nplain line"
    assert transcript_lines(text) == ["[00:00] Good morning.", "[01:02] Next.", "plain line"]
    assert transcript_lines("") == [] and transcript_lines([]) == []


def test_short_times_save_characters():
    full = lines(100)
    assert len("\n".join(transcript_lines(full))) < 0.85 * len(full)


def test_empty_transcript_is_an_error_without_any_request():
    calls = []
    with pytest.raises(SummaryError) as exc:
        make(answering(GOOD, captured=calls)).summarize("   \n")
    assert exc.value.code == SummaryErrorCode.EMPTY_TRANSCRIPT and not exc.value.retryable
    assert calls == []


# --------------------------------------------------------------- requests
def test_short_meeting_is_one_request_with_the_rules():
    calls = []
    result = make(answering(GOOD, captured=calls)).summarize(lines(5))
    assert result.markdown == GOOD and result.missing_headings == []
    assert (result.requests, result.parts, result.tokens) == (1, 1, 1000)
    body = calls[0]
    assert body["model"] == "openai/gpt-oss-120b"
    assert body["reasoning_effort"] == "low" and body["include_reasoning"] is False
    system, user = body["messages"][0]["content"], body["messages"][1]["content"]
    assert "ONLY information stated in the transcript" in system
    assert "NO speaker labels" in system and "owner not stated" in system
    for heading in REQUIRED_HEADINGS:
        assert heading in user
    assert "[00:00] word" in user and " - 00:09" not in user


def test_long_meeting_is_split_then_merged():
    long = lines(400)  # about 40,000 characters as compact lines
    parts = gs.split_parts(transcript_lines(long))
    assert len(parts) >= 3
    assert [ln for p in parts for ln in p] == transcript_lines(long)       # nothing lost, order kept
    assert all(sum(len(x) + 1 for x in p) <= gs.PART_CHARS for p in parts)
    calls = []
    notes = [f"- note {i}" for i in range(len(parts))]
    result = make(answering(*notes, GOOD, captured=calls)).summarize(long)
    assert len(calls) == len(parts) + 1 and result.parts == len(parts) and result.requests == len(parts) + 1
    assert "ONE PART" in calls[0]["messages"][1]["content"]
    final = calls[-1]["messages"][1]["content"]
    assert "Merge them into one summary" in final
    assert all(n in final for n in notes)
    assert result.markdown == GOOD


def test_fenced_answer_is_unwrapped_and_missing_headings_reported():
    fenced = "```markdown\n# Meeting summary\n## Overview\nHi.\n```"
    result = make(answering(fenced)).summarize(lines(2))
    assert result.markdown == "# Meeting summary\n## Overview\nHi."
    assert "## Decisions" in result.missing_headings


def test_model_from_env_and_no_reasoning_options_for_other_models(monkeypatch):
    monkeypatch.setenv("SUMMARY_GROQ_MODEL", "llama-3.3-70b-versatile")
    calls = []
    result = make(answering(GOOD, captured=calls)).summarize(lines(2))
    assert calls[0]["model"] == "llama-3.3-70b-versatile" == result.model
    assert "reasoning_effort" not in calls[0]


def test_async():
    result = asyncio.run(make(answering(GOOD)).asummarize([ASRSegment(0, 900, "Hello.")]))
    assert result.markdown == GOOD


# ------------------------------------------------------------------ errors
def test_empty_answer_is_summary_failed():
    with pytest.raises(SummaryError) as exc:
        make(answering("")).summarize(lines(2))
    assert exc.value.code == SummaryErrorCode.SUMMARY_FAILED


def test_missing_key_fails_before_any_request():
    with pytest.raises(SummaryError) as exc:
        GroqSummarizer(api_key="").summarize(lines(2))
    assert exc.value.code == SummaryErrorCode.SUMMARY_AUTH_FAILED
    assert "GROQ_API_KEY" in exc.value.message


@pytest.mark.parametrize("status, code", [
    (400, SummaryErrorCode.SUMMARY_FAILED),
    (401, SummaryErrorCode.SUMMARY_AUTH_FAILED),
    (429, SummaryErrorCode.SUMMARY_RATE_LIMITED),
    (503, SummaryErrorCode.SUMMARY_UNAVAILABLE),
])
def test_http_errors_are_mapped(status, code):
    headers = {"retry-after": "12"} if status == 429 else {}
    with pytest.raises(SummaryError) as exc:
        make(answering(GOOD, status=status, headers=headers)).summarize(lines(2))
    assert exc.value.code == code and exc.value.provider == "groq"
    assert FAKE_KEY not in str(exc.value) and FAKE_KEY not in json.dumps(exc.value.to_dict())
    if status == 429:
        assert exc.value.retry_after_s == 12.0 and exc.value.retryable


def test_timeout_and_network_errors_are_mapped():
    def timeout(request):
        raise httpx.ReadTimeout("slow", request=request)

    def offline(request):
        raise httpx.ConnectError("no internet", request=request)

    for handler, code in [(timeout, SummaryErrorCode.SUMMARY_TIMEOUT), (offline, SummaryErrorCode.SUMMARY_UNAVAILABLE)]:
        with pytest.raises(SummaryError) as exc:
            make(handler).summarize(lines(2))
        assert exc.value.code == code and exc.value.retryable


# ------------------------------------------------------------------ pacing
class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def test_pacer_waits_when_the_minute_is_full():
    clock = FakeClock()
    pacer = TokenPacer(7000, clock=clock, sleep=clock.sleep)
    pacer.wait_for(4000)
    pacer.record(4000)
    clock.t = 10
    pacer.wait_for(4000)                 # 4000 + 4000 > 7000: wait until the first one is 60 s old
    assert clock.sleeps == [50]
    pacer.record(4000)
    pacer.wait_for(10_000)               # bigger than the limit on its own: waits, then goes
    assert clock.t >= 70


def test_pacer_never_blocks_a_single_big_request():
    clock = FakeClock()
    pacer = TokenPacer(1000, clock=clock, sleep=clock.sleep)
    pacer.wait_for(50_000)
    assert clock.sleeps == []


def test_long_meeting_waits_and_reports_it():
    clock = FakeClock()
    pacer = TokenPacer(5000, clock=clock, sleep=clock.sleep)  # each part is estimated at ~4,000 tokens
    result = make(answering("- note", GOOD), pacer=pacer).summarize(lines(400))
    assert clock.sleeps and result.waited_ms == int(sum(clock.sleeps) * 1000)


# ------------------------------------------------------ mock and factory
def test_mock_needs_no_key_and_has_every_heading():
    result = MockSummarizer().summarize(lines(8))
    assert result.missing_headings == [] and "MOCK SUMMARY" in result.markdown
    assert result.provider == "mock" and result.requests == 0
    with pytest.raises(SummaryError):
        MockSummarizer().summarize([])


def test_factory(monkeypatch):
    assert isinstance(get_summarizer("mock"), MockSummarizer)
    assert get_summarizer("groq:openai/gpt-oss-20b").model == "openai/gpt-oss-20b"
    monkeypatch.setenv("SUMMARY_PROVIDER", "mock")
    assert get_summarizer().name == "mock"
    with pytest.raises(ValueError):
        get_summarizer("openai")


def test_result_is_json_serialisable():
    result = MockSummarizer().summarize(lines(3))
    assert json.loads(json.dumps(result.to_dict()))["provider"] == "mock"
