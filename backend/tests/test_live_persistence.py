"""The served app (create_live_app): database storage, per-meeting tokens,
history lookup, summaries, rate limiting, and data surviving a restart.

These use BACKEND_MODE=mock (labelled fake ASR/MT/summary, no models) on a
temporary SQLite file, so they run in CI without keys or downloads.
"""

from __future__ import annotations

import io
import struct
import wave

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import Settings
from app.main import create_app, create_live_app, migrate, open_database
from app.models.schemas import MeetingSummary
from app.services.contracts import TranscriptionResult
from app.services.summary import SummaryError, SummaryErrorCode, SummaryResult, Summarizer, get_summarizer
from app.services.summary.fallback_summarizer import FallbackSummarizer
from app.services.summary.local_summarizer import LocalSummarizer
from app.services.summary_service import parse_sections, summary_input


def wav() -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(struct.pack("<1600h", *([4000, -4000] * 800)))
    return out.getvalue()


@pytest.fixture
def db_url(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'live.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("BACKEND_MODE", "mock")
    return url


def live(settings=None, **kwargs):
    return TestClient(create_live_app(settings=settings or Settings(mode="mock", require_session_token=True), **kwargs))


def new_meeting(c, title=None, source="en", target="tr"):
    body = {"source_language": source, "target_language": target}
    if title is not None:
        body["title"] = title
    r = c.post("/api/sessions", json=body)
    assert r.status_code == 201
    data = r.json()
    return data["session_id"], {"X-Session-Token": data["session_token"]}


def send(c, sid, headers, seq, start=0, duration=5000):
    return c.post(f"/api/sessions/{sid}/segments", headers=headers,
                  files={"audio": ("part.wav", wav(), "audio/wav")},
                  data={"sequence_number": str(seq), "chunk_start_ms": str(start), "duration_ms": str(duration)})


# ------------------------------------------------------------------ restart
def test_meeting_transcript_and_summary_survive_a_restart(db_url):
    with live() as c:
        sid, auth = new_meeting(c, title="  Weekly   sync ")
        for seq in range(1, 10):  # 9 labelled mock parts = enough words for a summary
            assert send(c, sid, auth, seq, (seq - 1) * 5000).status_code == 201
        finished = c.post(f"/api/sessions/{sid}/finish", headers=auth).json()
        assert finished["status"] == "finished" and finished["ended_at"] and finished["duration_ms"] > 0
        summary = c.post(f"/api/sessions/{sid}/summary", headers=auth).json()
        assert summary["status"] == "completed" and summary["provider"] == "mock" and summary["ai_generated"] is False
        before = c.get(f"/api/sessions/{sid}/transcript", headers=auth).json()

    # A new process: a fresh app on the same database file.
    with live() as c:
        meeting = c.get(f"/api/sessions/{sid}", headers=auth).json()
        assert (meeting["title"], meeting["status"], meeting["summary_status"]) == ("Weekly sync", "finished", "completed")
        assert meeting["duration_ms"] == finished["duration_ms"]
        assert c.get(f"/api/sessions/{sid}/transcript", headers=auth).json() == before
        assert [s["sequence_number"] for s in before] == list(range(1, 10))
        assert all(s["status"] == "completed" and s["original_text"] for s in before)
        again = c.get(f"/api/sessions/{sid}/summary", headers=auth).json()
        assert again["overview"] == summary["overview"] and again["markdown"] == summary["markdown"]
        history = c.post("/api/sessions/lookup", json={"sessions": [{"session_id": sid, "session_token": auth["X-Session-Token"]}]}).json()
        assert [h["session_id"] for h in history] == [sid]


def test_database_stores_no_token_and_no_audio(db_url):
    with live() as c:
        sid, auth = new_meeting(c)
        send(c, sid, auth, 1)
        assert "session_token" not in c.get(f"/api/sessions/{sid}", headers=auth).json()
    engine = create_engine(db_url)
    with engine.connect() as conn:
        stored_hash = conn.execute(text("select token_hash from meeting_sessions")).scalar_one()
        assert stored_hash != auth["X-Session-Token"] and len(stored_hash) == 64
        for table in ("meeting_sessions", "transcript_segments", "meeting_summaries"):
            cols = [row[1] for row in conn.execute(text(f"pragma table_info({table})"))]
            assert not any("audio" in col or "blob" in col for col in cols)
    engine.dispose()


def test_upgrade_keeps_meetings_from_the_previous_schema(tmp_path):
    from alembic import command
    from alembic.config import Config
    from app.main import BACKEND_DIR

    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    cfg = Config()
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "9d85cc4624d9")  # T06's last revision
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("insert into meeting_sessions (id, created_at, source_language, target_language, status) "
                          "values ('old-1', '2026-11-01 10:00:00', 'en', 'tr', 'finished')"))
        conn.execute(text("insert into transcript_segments (id, session_id, sequence_number, start_ms, end_ms, "
                          "original_text, translated_text, status, created_at) values ('seg-1', 'old-1', 1, 0, 900, "
                          "'Hello', 'Merhaba', 'success', '2026-11-01 10:00:01')"))
    engine.dispose()
    store = open_database(url)  # runs the new migration
    assert store.get("old-1").status == "finished"
    [seg] = store.transcript("old-1")
    assert (seg.status, seg.original_text, seg.translated_text) == ("completed", "Hello", "Merhaba")


# ------------------------------------------------------------------- tokens
def test_every_meeting_route_needs_its_token(db_url):
    with live() as c:
        sid, auth = new_meeting(c)
        other, _ = new_meeting(c)
        wrong = {"X-Session-Token": "not-the-token"}
        routes = [("get", f"/api/sessions/{sid}"), ("get", f"/api/sessions/{sid}/transcript"),
                  ("post", f"/api/sessions/{sid}/finish"), ("get", f"/api/sessions/{sid}/summary"),
                  ("post", f"/api/sessions/{sid}/summary"), ("delete", f"/api/sessions/{sid}")]
        for method, path in routes:
            for headers in ({}, wrong, {"X-Session-Token": c.post("/api/sessions", json={"source_language": "en", "target_language": "tr"}).json()["session_token"]}):
                r = getattr(c, method)(path, headers=headers)
                assert r.status_code == 403 and r.json()["error_code"] == "SESSION_FORBIDDEN", (method, path)
        assert send(c, sid, wrong, 1).status_code == 403
        assert c.get("/api/sessions/00000000-0000-4000-8000-000000000000", headers=auth).status_code == 404
        assert c.get("/api/sessions").json()["error_code"] == "LISTING_DISABLED"
        found = c.post("/api/sessions/lookup", json={"sessions": [
            {"session_id": sid, "session_token": auth["X-Session-Token"]},
            {"session_id": other, "session_token": "wrong"},
            {"session_id": "missing", "session_token": "x"},
        ]}).json()
        assert [m["session_id"] for m in found] == [sid]
        assert c.get(f"/api/sessions/{sid}", headers=auth).status_code == 200


def test_delete_removes_transcript_and_summary(db_url):
    with live() as c:
        sid, auth = new_meeting(c)
        send(c, sid, auth, 1)  # too short: the summary is stored as failed, which delete also removes
        c.post(f"/api/sessions/{sid}/finish", headers=auth)
        c.post(f"/api/sessions/{sid}/summary", headers=auth)
        assert c.delete(f"/api/sessions/{sid}", headers=auth).status_code == 204
        assert c.get(f"/api/sessions/{sid}", headers=auth).status_code == 404
    engine = create_engine(db_url)
    with engine.connect() as conn:
        for table in ("meeting_sessions", "transcript_segments", "meeting_summaries"):
            assert conn.execute(text(f"select count(*) from {table}")).scalar_one() == 0
    engine.dispose()


def test_rate_limit_answers_429_with_retry_after(db_url):
    with live(Settings(mode="mock", require_session_token=True, rate_limit_per_minute=3)) as c:
        codes = [c.post("/api/sessions/lookup", json={"sessions": []}).status_code for _ in range(4)]
        assert codes == [200, 200, 200, 429]
        r = c.post("/api/sessions/lookup", json={"sessions": []}, headers={"Origin": "http://localhost:5173"})
        assert r.json()["error_code"] == "RATE_LIMIT_EXCEEDED" and int(r.headers["Retry-After"]) >= 1
        assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"  # the browser can read it


# ------------------------------------------------------- failed translation
def test_failed_translation_is_stored_and_replaced_by_a_retry(db_url):
    state = {"fail": True}

    class ASR:
        name = "fake-asr"
        def transcribe(self, *a):
            return TranscriptionResult("We ship on Friday.", 0, 4000, provider="fake:1")

    class MT:
        name = "fake-mt"
        def translate(self, *a):
            if state["fail"]:
                raise RuntimeError("provider down")
            return "Cuma günü gönderiyoruz."

    store = open_database()
    with TestClient(create_app(settings=Settings(mode="mock", require_session_token=True), storage=store, asr=ASR(), translator=MT())) as c:
        sid, auth = new_meeting(c)
        failed = send(c, sid, auth, 1).json()
        assert (failed["status"], failed["error_code"], failed["original_text"]) == ("failed", "MT_FAILED", "We ship on Friday.")
        state["fail"] = False
        ok = send(c, sid, auth, 1).json()
        assert (ok["status"], ok["translated_text"], ok["asr_provider"], ok["mt_provider"]) == ("completed", "Cuma günü gönderiyoruz.", "fake:1", "fake-mt")
        assert send(c, sid, auth, 1).json()["error_code"] == "DUPLICATE_SEQUENCE"
        assert [s["status"] for s in c.get(f"/api/sessions/{sid}/transcript", headers=auth).json()] == ["completed"]


# ------------------------------------------------------------------ summary
class Failing(Summarizer):
    name, model = "failing", "x"
    def __init__(self, code):
        self.code = code
    def _summarize_lines(self, lines):
        raise SummaryError(self.code, "provider said no", provider=self.name)


class Fixed(Summarizer):
    name, model = "fixed", "fixed-1"
    def __init__(self, markdown):
        self.markdown = markdown
    def _summarize_lines(self, lines):
        return SummaryResult(markdown=self.markdown, provider=self.name, model=self.model)


LINES = [
    "Good morning everyone, today we plan the release of version two.",
    "Testing is finished, so we agreed to ship the release on Friday.",
    "Daniel, can you write the release notes before Friday? Yes, I will write them.",
    "We still do not know if the Android build is ready for the release.",
]


class Talk:
    """Recognises one line of a short planning meeting per part."""
    name = "talk"
    def transcribe(self, audio, language, offset_ms, duration_ms):
        line = LINES[(offset_ms // 5000) % len(LINES)]
        return TranscriptionResult(line, offset_ms, offset_ms + duration_ms, provider="talk")


def test_previous_part_text_is_sent_as_context(db_url):
    """Groq's Whisper dropped the half-sentence at the start of a part when it
    had no context (real run, 10 Dec 2026); T04's adapters accept the previous
    part's text as a prompt."""
    seen: list[tuple[int, str | None]] = []

    class ContextASR:
        name = "ctx"
        accepts_prompt = True
        def transcribe(self, audio, language, offset_ms, duration_ms, prompt=None):
            seen.append((offset_ms, prompt))
            return TranscriptionResult(f"Line at {offset_ms}.", offset_ms, offset_ms + duration_ms)

    class PlainASR(Talk):  # no accepts_prompt: must never get a prompt argument
        pass

    class MT:
        name = "mt"
        def translate(self, text, *a):
            return "çeviri"

    with TestClient(create_app(settings=Settings(mode="mock", require_session_token=True), storage=open_database(), asr=ContextASR(), translator=MT())) as c:
        sid, auth = new_meeting(c)
        for seq in (1, 2, 3):
            assert send(c, sid, auth, seq, (seq - 1) * 5000).status_code == 201
        assert send(c, sid, auth, 5, 20000).status_code == 201  # part 4 missing: no context
    assert seen == [(0, None), (5000, "Line at 0."), (10000, "Line at 5000."), (20000, None)]

    with TestClient(create_app(settings=Settings(mode="mock", require_session_token=True), storage=open_database(), asr=PlainASR(), translator=MT())) as c:
        sid, auth = new_meeting(c)
        assert send(c, sid, auth, 1).status_code == 201
        assert send(c, sid, auth, 2, 5000).status_code == 201


def talk_meeting(c):
    sid, auth = new_meeting(c)
    for seq in range(1, 5):
        assert send(c, sid, auth, seq, (seq - 1) * 5000).json()["status"] == "completed"
    return sid, auth


GOOD = """# Meeting summary
## Overview
The team planned the release.
## Topics discussed
### Release
- Ship on Friday [00:04]
## Decisions
- Release on Friday [00:04]
## Action items
- Daniel - write the release notes - before Friday [00:10]
## Open questions
None stated.
"""


def summary_app(summarizer, store=None):
    return TestClient(create_app(settings=Settings(mode="mock", require_session_token=True), storage=store, asr=Talk(), summarizer=summarizer))


def test_summary_rules_failure_and_retry(db_url):
    store = open_database()
    holder = {"s": Failing(SummaryErrorCode.SUMMARY_RATE_LIMITED)}

    class Switch(Summarizer):
        name, model = "switch", ""
        def _summarize_lines(self, lines):
            return holder["s"]._summarize_lines(lines)

    with summary_app(Switch(), store) as c:
        sid, auth = talk_meeting(c)
        r = c.post(f"/api/sessions/{sid}/summary", headers=auth)
        assert r.status_code == 409 and r.json()["error_code"] == "SESSION_ACTIVE"
        assert c.get(f"/api/sessions/{sid}/summary", headers=auth).json()["error_code"] == "SUMMARY_NOT_FOUND"
        c.post(f"/api/sessions/{sid}/finish", headers=auth)
        failed = c.post(f"/api/sessions/{sid}/summary", headers=auth).json()
        assert (failed["status"], failed["error_code"], failed["overview"]) == ("failed", "SUMMARY_RATE_LIMITED", None)
        assert failed["message"] and "provider said no" not in str(failed)
        assert c.get(f"/api/sessions/{sid}", headers=auth).json()["summary_status"] == "failed"
        holder["s"] = Fixed(GOOD)
        done = c.post(f"/api/sessions/{sid}/summary", headers=auth).json()
        assert done["status"] == "completed" and done["error_code"] is None
        assert done["overview"] == "The team planned the release."
        assert done["key_points"] == [{"title": "Release", "points": ["Ship on Friday [00:04]"]}]
        assert done["decisions"] == ["Release on Friday [00:04]"]
        assert done["action_items"] == ["Daniel - write the release notes - before Friday [00:10]"]
        assert done["open_questions"] == []
        assert (done["provider"], done["model"], done["ai_generated"]) == ("fixed", "fixed-1", True)


def test_summary_of_a_silent_meeting_fails_honestly(db_url):
    from app.services.contracts import NoSpeechError

    class Silent:
        name = "silent"
        def transcribe(self, *a):
            raise NoSpeechError()

    store = open_database()
    with TestClient(create_app(settings=Settings(mode="mock"), storage=store, asr=Silent(), summarizer=Fixed(GOOD))) as c:
        sid, auth = new_meeting(c)
        assert send(c, sid, auth, 1).json()["status"] == "empty"
        c.post(f"/api/sessions/{sid}/finish", headers=auth)
        r = c.post(f"/api/sessions/{sid}/summary", headers=auth).json()
        assert (r["status"], r["error_code"]) == ("failed", "EMPTY_TRANSCRIPT")


def test_summary_without_usable_sections_is_not_stored_as_completed(db_url):
    with summary_app(Fixed("I cannot help with that."), open_database()) as c:
        sid, auth = talk_meeting(c)
        c.post(f"/api/sessions/{sid}/finish", headers=auth)
        r = c.post(f"/api/sessions/{sid}/summary", headers=auth).json()
        assert (r["status"], r["error_code"]) == ("failed", "SUMMARY_FAILED")


def test_summary_cut_off_by_a_restart_is_marked_interrupted(db_url):
    store = open_database()
    with summary_app(Fixed(GOOD), store) as c:
        sid, auth = talk_meeting(c)
        c.post(f"/api/sessions/{sid}/finish", headers=auth)
    store.begin_summary(sid)  # the process dies while generating
    with pytest.raises(Exception):
        store.begin_summary(sid)  # a second request is refused while pending
    restarted = open_database()
    assert restarted.get_summary(sid).error_code == "SUMMARY_INTERRUPTED"
    with summary_app(Fixed(GOOD), restarted) as c:
        assert c.post(f"/api/sessions/{sid}/summary", headers=auth).json()["status"] == "completed"


INVENTED = """# Meeting summary
## Overview
The meeting was about general well-being and updates on ongoing projects. The main outcome was to discuss the team's morale and plan for the upcoming week.
## Topics discussed
### Team Morale
- We need to check in with everyone and see how they're doing.
### Project Updates
- There were some concerns about delays, but we agreed to address them next week.
## Decisions
None stated.
## Action items
- John - send out a survey to check team morale [00:30:00]
- Sarah - update the project timeline [00:35:00]
## Open questions
- Any other topics that need discussion?
"""


def test_a_short_meeting_is_not_summarised(db_url):
    # Seen in the real end-to-end run: an 11-word greeting got an invented
    # summary (John, Sarah, a survey). The model is no longer asked.
    calls = []

    class Spy(Fixed):
        def _summarize_lines(self, lines):
            calls.append(lines)
            return super()._summarize_lines(lines)

    class Greeting:
        name = "greeting"
        def transcribe(self, *a):
            return TranscriptionResult("Hey, how are you? How's life going? Is everything okay?", 0, 5000)

    with TestClient(create_app(settings=Settings(mode="mock"), storage=open_database(), asr=Greeting(), summarizer=Spy(INVENTED))) as c:
        sid, auth = new_meeting(c)
        send(c, sid, auth, 1)
        c.post(f"/api/sessions/{sid}/finish", headers=auth)
        r = c.post(f"/api/sessions/{sid}/summary", headers=auth).json()
    assert (r["status"], r["error_code"]) == ("failed", "TRANSCRIPT_TOO_SHORT")
    assert calls == []


def test_statements_the_transcript_does_not_support_are_removed(db_url):
    with summary_app(Fixed(GOOD.replace("## Action items\n", "## Action items\n- John - send out a survey to check team morale [00:30:00]\n")), open_database()) as c:
        sid, auth = talk_meeting(c)
        c.post(f"/api/sessions/{sid}/finish", headers=auth)
        r = c.post(f"/api/sessions/{sid}/summary", headers=auth).json()
    assert r["status"] == "completed"
    assert r["action_items"] == ["Daniel - write the release notes - before Friday [00:10]"]
    assert "John" not in r["markdown"] and "survey" not in r["markdown"]


def test_bullets_without_content_are_dropped():
    from app.services.summary_service import ground
    fields = parse_sections(GOOD.replace("## Action items\n", "## Action items\n- No action item stated [00:25]\n"))
    kept, dropped = ground(fields, " ".join(LINES))
    assert kept["action_items"] == ["Daniel - write the release notes - before Friday [00:10]"] and dropped == 1


def test_a_summary_about_something_else_is_not_saved(db_url):
    with summary_app(Fixed(INVENTED), open_database()) as c:
        sid, auth = talk_meeting(c)
        c.post(f"/api/sessions/{sid}/finish", headers=auth)
        r = c.post(f"/api/sessions/{sid}/summary", headers=auth).json()
    assert (r["status"], r["error_code"], r["overview"], r["action_items"]) == ("failed", "SUMMARY_UNGROUNDED", None, [])


def test_parse_sections_and_english_input():
    fields = parse_sections(GOOD.replace("### Release\n", ""))
    assert [(k.title, k.points) for k in fields["key_points"]] == [("Topics", ["Ship on Friday [00:04]"])]
    mixed = parse_sections(GOOD.replace("### Release\n", "- Intro\n### Release\n"))
    assert [(k.title, k.points) for k in mixed["key_points"]] == [("Topics", ["Intro"]), ("Release", ["Ship on Friday [00:04]"])]
    assert parse_sections(GOOD)["open_questions"] == []

    class Seg:
        def __init__(self, status, original, translated, start=0):
            self.status, self.original_text, self.translated_text, self.start_ms = status, original, translated, start

    segs = [Seg("completed", "Merhaba", "Hello"), Seg("empty", "", ""), Seg("failed", "Cuma", "", 5000)]
    assert summary_input(segs, "tr", "en") == [{"start_ms": 0, "text": "Hello"}, {"start_ms": 5000, "text": "Cuma"}]
    assert summary_input(segs, "en", "tr")[0]["text"] == "Merhaba"


def test_parse_sections_with_glued_or_single_hash_headings():
    # Real output of the offline model (7 Dec 2026 run): the next heading was
    # glued to the last bullet and written with one "#", so action items and
    # the heading text ended up under Decisions.
    raw = (
        "# Meeting summary\n\n## Overview\nThe team agreed to release on Friday.\n\n"
        "## Decisions\n- Release version 2 on Friday.\n"
        "- The marketing email goes out on Monday. # Action items\n"
        "- Daniel - write release notes by Thursday [00:15]\n"
        "- Maria - check Android build tomorrow [00:25] # Open questions\n"
        "None stated.\n"
    )
    fields = parse_sections(raw)
    assert fields["decisions"] == ["Release version 2 on Friday.", "The marketing email goes out on Monday."]
    assert fields["action_items"] == ["Daniel - write release notes by Thursday [00:15]", "Maria - check Android build tomorrow [00:25]"]
    assert fields["open_questions"] == []
    assert fields["overview"] == "The team agreed to release on Friday."

    single = parse_sections("# Overview\nShip it.\n# Decisions\n- Ship on Friday\n### Action items:\n- Daniel writes notes\n")
    assert (single["overview"], single["decisions"], single["action_items"]) == ("Ship it.", ["Ship on Friday"], ["Daniel writes notes"])
    # A "#" that is not one of the five headings stays part of the text.
    assert parse_sections("## Decisions\n- Use channel #general for updates\n")["decisions"] == ["Use channel #general for updates"]


def test_offline_summarizer_missing_model_and_fallback(tmp_path):
    missing = LocalSummarizer(model_dir=tmp_path / "none")
    assert not missing.available()
    with pytest.raises(SummaryError) as err:
        missing.summarize("[00:00] hello")
    assert err.value.code == SummaryErrorCode.SUMMARY_UNAVAILABLE
    fb = FallbackSummarizer(Failing(SummaryErrorCode.SUMMARY_AUTH_FAILED), Fixed(GOOD))
    assert fb.summarize("[00:00] hello").provider == "fixed"
    assert isinstance(get_summarizer("mock", fallback="local"), FallbackSummarizer)
    assert get_summarizer("mock", fallback="").name == "mock"


def test_health_reports_where_processing_happens(db_url, monkeypatch):
    for var in ("ASR_PROVIDER", "MT_PROVIDER", "SUMMARY_PROVIDER", "ASR_FALLBACK", "MT_FALLBACK", "SUMMARY_FALLBACK"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ASR_PROVIDER", "local")
    monkeypatch.setenv("MT_PROVIDER", "groq")
    with live() as c:
        body = c.get("/health").json()
        assert body["session_token_required"] is True
        assert body["providers"]["cloud"] is True and body["providers"]["mt_provider"] == "groq"
    monkeypatch.setenv("MT_PROVIDER", "local")
    with live() as c:
        assert c.get("/health").json()["providers"]["cloud"] is False
