"""Meeting summary prototype (scripts/asr/summarize_meeting.py), offline:
a fake chat client stands in for Groq, a fake clock for time."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "asr"))
import summarize_meeting as sm  # noqa: E402


class FakeChat:
    def __init__(self, answers=None):
        self.calls = []
        self.answers = answers

    def create(self, **kwargs):
        self.calls.append(kwargs)
        n = len(self.calls)
        text = self.answers[n - 1] if self.answers else f"answer {n}"
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
                               usage=SimpleNamespace(total_tokens=1000))


def fake_client(answers=None):
    chat = FakeChat(answers)
    return SimpleNamespace(chat=SimpleNamespace(completions=chat)), chat


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def lines(n, words=10):
    return [f"[{i // 6:02d}:{(i % 6) * 10:04.1f} - {i // 6:02d}:{(i % 6) * 10 + 9:04.1f}] " + " ".join(["word"] * words)
            for i in range(n)]


def test_short_transcript_is_one_request_with_rules():
    client, chat = fake_client(["# Meeting summary\n## Overview\nShort."])
    out = sm.Summarizer(client, pacer=sm.TokenPacer(10**9)).summarize(lines(5))
    assert out.startswith("# Meeting summary")
    assert len(chat.calls) == 1
    call = chat.calls[0]
    assert call["model"] == "openai/gpt-oss-120b"
    assert call["reasoning_effort"] == "low" and call["include_reasoning"] is False
    system, user = call["messages"][0]["content"], call["messages"][1]["content"]
    assert "ONLY information stated in the transcript" in system
    for heading in ("## Overview", "## Topics discussed", "## Decisions", "## Action items", "## Open questions"):
        assert heading in user
    assert "[00:00.0 - 00:09.0] word" in user


def test_long_transcript_is_split_then_merged():
    long = lines(300)  # about 23,000 characters
    parts = sm.split_parts(long)
    assert len(parts) >= 3
    assert [ln for p in parts for ln in p] == long          # nothing lost, order kept
    assert all(sum(len(x) + 1 for x in p) <= sm.PART_CHARS for p in parts)
    client, chat = fake_client()
    sm.Summarizer(client, pacer=sm.TokenPacer(10**9)).summarize(long)
    assert len(chat.calls) == len(parts) + 1
    final = chat.calls[-1]["messages"][1]["content"]
    assert "Merge them into one summary" in final
    assert all(f"answer {i}" in final for i in range(1, len(parts) + 1))


def test_other_model_gets_no_reasoning_options():
    client, chat = fake_client()
    sm.Summarizer(client, model="llama-3.3-70b-versatile", pacer=sm.TokenPacer(10**9)).summarize(lines(3))
    assert "reasoning_effort" not in chat.calls[0]


def test_empty_answer_is_an_error():
    client, _ = fake_client([""])
    with pytest.raises(RuntimeError):
        sm.Summarizer(client, pacer=sm.TokenPacer(10**9)).summarize(lines(3))


def test_pacer_waits_when_the_minute_is_full():
    clock = FakeClock()
    pacer = sm.TokenPacer(7000, clock=clock, sleep=clock.sleep)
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
    pacer = sm.TokenPacer(1000, clock=clock, sleep=clock.sleep)
    pacer.wait_for(50_000)
    assert clock.sleeps == []


def test_load_txt_and_json(tmp_path):
    txt = tmp_path / "t.txt"
    txt.write_text("[00:00.9 - 00:02.0] Good morning.\n\n[00:02.0 - 00:04.2] Let's start.\n", encoding="utf-8")
    assert sm.load_transcript(txt) == ["[00:00.9 - 00:02.0] Good morning.", "[00:02.0 - 00:04.2] Let's start."]
    js = tmp_path / "t.json"
    js.write_text(json.dumps({"segments": [{"start_ms": 900, "end_ms": 2000, "text": "Good morning."}]}), encoding="utf-8")
    assert sm.load_transcript(js) == ["[00:00.9 - 00:02.0] Good morning."]
    assert sm.span_of(sm.load_transcript(txt)) == "00:00.9-00:04.2"
