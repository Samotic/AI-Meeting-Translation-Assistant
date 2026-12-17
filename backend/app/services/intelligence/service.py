"""What the API routes call: questions, translated summaries and the PDF report.

Each call reads only the meeting in the URL, after api/sessions.py checked
its token. Model calls run in a worker thread with a time limit, and each
meeting may make at most ``per_minute`` of these requests a minute, so one
browser cannot use up the provider's quota.
"""

from __future__ import annotations

import asyncio
import logging

from app.exceptions import ApiError
from app.models.schemas import AskAnswer, AskRequest, MeetingSummary
from app.services.storage import missing

from . import qa
from .evidence import lines_of
from .llm import ChatModel, LLMError
from .localize import Localizer

log = logging.getLogger(__name__)

_STATUS = {"AI_RATE_LIMITED": 429, "AI_TIMEOUT": 504, "AI_UNAVAILABLE": 503, "AI_AUTH_FAILED": 503, "AI_FAILED": 502}
_MESSAGES = {
    "AI_RATE_LIMITED": "The AI service is busy. Try again in a minute.",
    "AI_TIMEOUT": "The AI service took too long. Try again.",
    "AI_UNAVAILABLE": "The AI service is unavailable.",
    "AI_AUTH_FAILED": "The AI service is not configured on the server.",
    "AI_FAILED": "The AI service could not answer. Try again.",
}


class IntelligenceService:
    def __init__(self, storage, chat: ChatModel | None, translator, timeout: float, per_minute: int = 20):
        self.storage, self.chat, self.timeout = storage, chat, timeout
        self.localizer = Localizer(chat, translator)
        self.limiter = None
        if per_minute > 0:
            from app.security.rate_limit import SlidingWindowRateLimiter
            self.limiter = SlidingWindowRateLimiter(max_requests=per_minute, window_seconds=60)

    def _limit(self, session_id: str) -> None:
        if self.limiter is None:
            return
        allowed, retry_after = self.limiter.check(session_id)
        if not allowed:
            raise ApiError("AI_REQUEST_LIMIT", f"Too many AI requests for this meeting. Try again in {retry_after} s.", 429)

    def _session(self, session_id: str):
        session = self.storage.get(session_id)
        if session is None:
            raise missing()
        return session

    async def _run(self, fn, *args):
        try:
            return await asyncio.wait_for(asyncio.to_thread(fn, *args), self.timeout)
        except TimeoutError:
            raise ApiError("AI_TIMEOUT", _MESSAGES["AI_TIMEOUT"], 504)
        except LLMError as err:
            log.warning("AI request failed: %s", err.code)
            raise ApiError(err.code, _MESSAGES.get(err.code, _MESSAGES["AI_FAILED"]), _STATUS.get(err.code, 502))

    async def ask(self, session_id: str, request: AskRequest) -> AskAnswer:
        session = self._session(session_id)
        if self.chat is None:
            raise ApiError("AI_NOT_CONFIGURED", "No AI model is configured on the server for questions.", 503)
        lines = lines_of(self.storage.transcript(session_id), session.source_language)
        if not lines:
            raise ApiError("EMPTY_TRANSCRIPT", "The meeting has no recognised speech to ask about yet.", 409)
        self._limit(session_id)
        return await self._run(qa.ask, self.chat, lines, request)

    async def localized(self, session_id: str, summary: MeetingSummary, language: str) -> MeetingSummary:
        session = self._session(session_id)
        if language not in ("en", session.source_language, session.target_language):
            raise ApiError("LANGUAGE_NOT_IN_MEETING", "Choose one of the meeting's two languages.", 422)
        self._limit(session_id)
        return await self._run(self.localizer.localize, summary, language)

    async def report(self, session_id: str, language: str, include_transcript: bool) -> bytes:
        from .report import build_report

        session = self._session(session_id)
        if language not in ("en", session.source_language, session.target_language):
            raise ApiError("LANGUAGE_NOT_IN_MEETING", "Choose one of the meeting's two languages.", 422)
        summary = self.storage.get_summary(session_id)
        if summary is not None and summary.status == "completed" and language != summary.language:
            summary = await self.localized(session_id, summary, language)
        else:
            self._limit(session_id)
        segments = self.storage.transcript(session_id)
        return await self._run(build_report, session, summary, segments, language, include_transcript)
