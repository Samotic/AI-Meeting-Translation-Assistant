"""End-of-meeting summary for the session API.

POST /api/sessions/{id}/summary runs the configured summarizer (T04 Groq,
the offline model, or the labelled mock) on the stored transcript and stores
the result, or the failure with its error code, so it can be retried. The
summary is built only from the transcript; when the model writes "None
stated." for a section, the section is stored as empty.
"""

from __future__ import annotations

import asyncio
import logging
import re

from app.exceptions import ApiError
from app.models.schemas import KeyPoint, MeetingSummary
from app.services.storage import missing

log = logging.getLogger(__name__)

_MESSAGES = {
    "EMPTY_TRANSCRIPT": "The meeting has no recognised speech to summarise.",
    "SUMMARY_TIMEOUT": "The summary took too long. Try again.",
    "SUMMARY_RATE_LIMITED": "The summary service is busy. Try again in a minute.",
    "SUMMARY_AUTH_FAILED": "The summary service is not configured on the server.",
    "SUMMARY_UNAVAILABLE": "The summary service is unavailable.",
    "SUMMARY_FAILED": "The summary could not be generated.",
    "SUMMARY_NOT_CONFIGURED": "No summary service is configured on the server.",
    "SUMMARY_INTERRUPTED": "The summary was interrupted (the server restarted). Try again.",
    "TRANSCRIPT_TOO_SHORT": "The meeting is too short to summarise: too few words were recognised.",
    "SUMMARY_UNGROUNDED": "The model's summary was not supported by the transcript, so it was not saved. Try again.",
}

#: Below this many recognised words a summary would be mostly invented.
MIN_WORDS = 25
#: Share of a bullet's content words that must occur in the transcript.
MIN_BULLET_SUPPORT = 0.5
MIN_OVERVIEW_SUPPORT = 0.34

# Words that say nothing about the content: summary vocabulary and common English.
_GENERIC = set("""
about above after again against also among another anyone anything around because been before being below
between both could did does doing done down during each either else even every first from further have
having here into just like make made many more most much must need needs next none only other others over
same should since some still such than that their them then there these they this those through under
until upon very want were what when where which while whom whose will with within without would your yours
meeting meetings discussed discussion discuss discussing talked talk talking about agreed agree mentioned
mention topic topics summary overview main outcome outcomes group team members participants speaker speakers
people person everyone someone stated owner date items item action actions decision decisions question
questions open point points update updates note notes general various several also part parts time today
""".split())
_WORD = re.compile(r"[a-zçğıöşü]+(?:'[a-z]+)?")
_STAMP = re.compile(r"\[\d{1,2}:\d{2}(?::\d{2})?\]")
_NONE = re.compile(r"^\s*(none stated\.?|none\.?|-?\s*none stated\.?)\s*$", re.I)
_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")


def message_for(code: str | None) -> str | None:
    return _MESSAGES.get(code or "", "The summary could not be generated.") if code else None


def _bullets(body: str) -> list[str]:
    items: list[str] = []
    for line in body.splitlines():
        if not line.strip() or _NONE.match(line):
            continue
        m = _BULLET.match(line)
        if m:
            items.append(m.group(1).strip())
        elif items:
            items[-1] += " " + line.strip()  # wrapped bullet
        else:
            items.append(line.strip())
    return [i for i in items if i and not _NONE.match(i)]


#: The sections T04's prompt asks for.
_KNOWN = r"(overview|topics discussed|decisions|action items|open questions)"
#: Small models sometimes glue the next heading to the end of a bullet
#: ("... on Monday. # Action items") or use "#" instead of "##".
_INLINE_HEADING = re.compile(rf"[ \t]+#{{1,3}}[ \t]*{_KNOWN}[ \t]*:?[ \t]*$", re.IGNORECASE | re.MULTILINE)
_KNOWN_HEADING = re.compile(rf"^#{{1,3}}[ \t]*{_KNOWN}[ \t]*:?[ \t]*$", re.IGNORECASE)


def parse_sections(markdown: str) -> dict:
    """Split T04's summary Markdown into the API's fields."""
    markdown = _INLINE_HEADING.sub(lambda m: "\n## " + m.group(1), markdown)
    sections: dict[str, str] = {}
    current = None
    for line in markdown.splitlines():
        known = _KNOWN_HEADING.match(line)
        m = known or re.match(r"^##\s+(.+?)\s*$", line)
        if m and (known or not line.startswith("###")):
            current = m.group(1).strip().lower()
            sections[current] = ""
        elif current is not None:
            sections[current] += line + "\n"
    overview = " ".join(l.strip() for l in sections.get("overview", "").splitlines() if l.strip()) or None
    if overview and _NONE.match(overview):
        overview = None
    key_points: list[KeyPoint] = []
    topics = sections.get("topics discussed", "")
    blocks = re.split(r"(?m)^###\s+", topics)
    loose = _bullets(blocks[0])  # bullets written without any ### sub-heading
    if loose:
        key_points.append(KeyPoint(title="Topics", points=loose))
    for block in blocks[1:]:
        title, _, rest = block.partition("\n")
        key_points.append(KeyPoint(title=title.strip(), points=_bullets(rest)))
    return {
        "overview": overview,
        "key_points": [k for k in key_points if k.title or k.points],
        "decisions": _bullets(sections.get("decisions", "")),
        "action_items": _bullets(sections.get("action items", "")),
        "open_questions": _bullets(sections.get("open questions", "")),
    }


def _content_words(text: str) -> list[str]:
    words = _WORD.findall(_STAMP.sub(" ", text.lower()))
    return [w for w in words if len(w) >= 4 and w not in _GENERIC]


def _stem(word: str) -> str:
    return word[:5]  # "decided"/"decision", "release"/"releasing"


def support(text: str, vocabulary: set[str]) -> float | None:
    """Share of the text's content words that occur in the transcript (None: no content words)."""
    words = _content_words(text)
    if not words:
        return None
    return sum(_stem(w) in vocabulary for w in words) / len(words)


def ground(fields: dict, transcript_text: str) -> tuple[dict, int]:
    """Drop bullets the transcript does not support; returns (fields, number dropped).

    Small models (and sometimes large ones) invent owners, tasks and topics,
    especially for short meetings. This check is lexical, so it cannot prove
    a statement true; it removes statements whose words never occur in the
    meeting.
    """
    vocabulary = {_stem(w) for w in _content_words(transcript_text)}
    dropped = 0

    def keep(item: str) -> bool:
        nonlocal dropped
        score = support(item, vocabulary)
        # No content words at all ("No action item stated [00:25]") says nothing: drop it too.
        ok = score is not None and score >= MIN_BULLET_SUPPORT
        dropped += not ok
        return ok

    out = dict(fields)
    for key in ("decisions", "action_items", "open_questions"):
        out[key] = [i for i in fields[key] if keep(i)]
    points = []
    for kp in fields["key_points"]:
        kept = [p for p in kp.points if keep(p)]
        if kept:
            points.append(KeyPoint(title=kp.title, points=kept))
    out["key_points"] = points
    overview = fields["overview"]
    if overview is not None:
        score = support(overview, vocabulary)
        if score is not None and score < MIN_OVERVIEW_SUPPORT:
            out["overview"] = None
            dropped += 1
    return out, dropped


def render_markdown(fields: dict) -> str:
    """The stored Markdown, rebuilt from the checked sections (T04's headings)."""
    def bullets(items: list[str]) -> str:
        return "\n".join(f"- {i}" for i in items) if items else "None stated."
    topics = "\n\n".join(
        (f"### {k.title}\n" if k.title and k.title != "Topics" else "") + bullets(k.points) for k in fields["key_points"]
    ) or "None stated."
    return (
        "# Meeting summary\n\n"
        f"## Overview\n{fields['overview'] or 'None stated.'}\n\n"
        f"## Topics discussed\n{topics}\n\n"
        f"## Decisions\n{bullets(fields['decisions'])}\n\n"
        f"## Action items\n{bullets(fields['action_items'])}\n\n"
        f"## Open questions\n{bullets(fields['open_questions'])}\n"
    )


def summary_input(segments, source_language: str, target_language: str) -> list[dict]:
    """The transcript the summarizer reads. The prompts are English, so an
    English translation is used when the meeting itself was not in English."""
    use_translation = source_language != "en" and target_language == "en"
    rows = []
    for s in segments:
        if s.status == "empty" or not s.original_text.strip():
            continue
        text = s.translated_text if use_translation and s.translated_text.strip() else s.original_text
        rows.append({"start_ms": s.start_ms, "text": text})
    return rows


class SummaryService:
    def __init__(self, storage, summarizer, timeout: float, chat=None):
        self.storage, self.summarizer, self.timeout, self.chat = storage, summarizer, timeout, chat

    def get(self, session_id: str) -> MeetingSummary | None:
        summary = self.storage.get_summary(session_id)
        if summary is not None and summary.status == "failed":
            summary = summary.model_copy(update={"message": message_for(summary.error_code)})
        return summary

    async def generate(self, session_id: str) -> MeetingSummary:
        session = self.storage.get(session_id)
        if session is None:
            raise missing()
        if session.status != "finished":
            raise ApiError("SESSION_ACTIVE", "End the meeting before generating its summary.", 409)
        self.storage.begin_summary(session_id)  # 409 SUMMARY_IN_PROGRESS when one is running
        try:
            return await self._run(session)
        except BaseException:
            # Never leave a summary stuck in "pending" (e.g. client gone, cancelled).
            current = self.storage.get_summary(session_id)
            if current is not None and current.status == "pending":
                self._failed(session_id, "SUMMARY_FAILED")
            raise

    async def _run(self, session) -> MeetingSummary:
        sid = session.session_id
        if self.summarizer is None:
            return self._failed(sid, "SUMMARY_NOT_CONFIGURED")
        rows = summary_input(self.storage.transcript(sid), session.source_language, session.target_language)
        if not rows:
            return self._failed(sid, "EMPTY_TRANSCRIPT")
        transcript_text = " ".join(r["text"] for r in rows)
        if len(_WORD.findall(transcript_text.lower())) < MIN_WORDS:
            return self._failed(sid, "TRANSCRIPT_TOO_SHORT")
        from app.services.summary import SummaryError
        try:
            result = await asyncio.wait_for(self.summarizer.asummarize(rows), self.timeout)
        except TimeoutError:
            return self._failed(sid, "SUMMARY_TIMEOUT")
        except SummaryError as err:
            log.warning("Summary failed: %s (%s)", err.code.value, err.provider)
            return self._failed(sid, err.code.value, provider=err.provider)
        except Exception as exc:
            log.warning("Summary failed: %s", type(exc).__name__)
            return self._failed(sid, "SUMMARY_FAILED")
        fields = parse_sections(result.markdown)
        if not fields["overview"] and not fields["key_points"]:
            log.warning("Summary from %s had no usable sections", result.provider)
            return self._failed(sid, "SUMMARY_FAILED", provider=result.provider)
        if result.provider != "mock":  # the mock copies transcript lines and is labelled as fake
            fields, dropped = ground(fields, transcript_text)
            if dropped:
                log.warning("Summary from %s: removed %d statements not supported by the transcript", result.provider, dropped)
            if not fields["overview"]:
                return self._failed(sid, "SUMMARY_UNGROUNDED", provider=result.provider)
        markdown = result.markdown if result.provider == "mock" else render_markdown(fields)
        insights, insights_error = None, None
        if result.provider != "mock":
            insights, insights_error = await self._insights(session)
        return self.storage.save_summary(MeetingSummary(
            session_id=sid, status="completed", markdown=markdown, provider=result.provider,
            model=result.model, ai_generated=result.provider != "mock", insights=insights,
            insights_error=insights_error, **fields))

    async def _insights(self, session):
        """Decisions, action items, dates... with sources (intelligence/extraction.py).
        A failure here keeps the summary and records why insights are missing."""
        from app.services.intelligence import extraction
        from app.services.intelligence.evidence import lines_of

        lines = lines_of(self.storage.transcript(session.session_id), session.source_language)
        try:
            insights, error = await asyncio.wait_for(asyncio.to_thread(extraction.run, self.chat, lines), self.timeout)
        except TimeoutError:
            return None, "AI_TIMEOUT"
        if insights is not None and insights.removed:
            log.warning("Insights: removed %d items not supported by the transcript", insights.removed)
        return insights, error

    def _failed(self, session_id: str, code: str, provider: str | None = None) -> MeetingSummary:
        return self.storage.save_summary(MeetingSummary(
            session_id=session_id, status="failed", error_code=code, provider=provider, message=message_for(code)))
