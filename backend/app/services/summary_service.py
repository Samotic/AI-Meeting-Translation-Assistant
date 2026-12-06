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
}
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


def parse_sections(markdown: str) -> dict:
    """Split T04's summary Markdown into the API's fields."""
    sections: dict[str, str] = {}
    current = None
    for line in markdown.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m and not line.startswith("###"):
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
    def __init__(self, storage, summarizer, timeout: float):
        self.storage, self.summarizer, self.timeout = storage, summarizer, timeout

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
        return self.storage.save_summary(MeetingSummary(
            session_id=sid, status="completed", markdown=result.markdown, provider=result.provider,
            model=result.model, ai_generated=result.provider != "mock", **fields))

    def _failed(self, session_id: str, code: str, provider: str | None = None) -> MeetingSummary:
        return self.storage.save_summary(MeetingSummary(
            session_id=session_id, status="failed", error_code=code, provider=provider, message=message_for(code)))
