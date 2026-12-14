import asyncio
import re
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, Response
from app.dependencies import authorized, intelligence, sessions, pipeline, storage, summaries
from app.exceptions import ApiError
from app.models.schemas import AskAnswer, AskRequest, CreateSession, CreatedSession, MeetingSession, MeetingSummary, SessionLookup, TranscriptSegment

router = APIRouter(prefix="/api/sessions", tags=["sessions"])
Authorized = Annotated[str, Depends(authorized)]

@router.post("", response_model=CreatedSession, status_code=201)
def create(body: CreateSession, service=Depends(sessions)): return service.create(body)

@router.get("", response_model=list[MeetingSession])
def list_sessions(request: Request, store=Depends(storage)):
    if request.app.state.settings.require_session_token:
        raise ApiError("LISTING_DISABLED", "Use POST /api/sessions/lookup with the meetings this browser holds.", 403)
    return store.list_sessions()

@router.post("/lookup", response_model=list[MeetingSession])
def lookup(body: SessionLookup, service=Depends(sessions)): return service.lookup(body.sessions)

@router.get("/{session_id}", response_model=MeetingSession)
def get(session_id: Authorized, service=Depends(sessions)): return service.get(session_id)

@router.get("/{session_id}/transcript", response_model=list[TranscriptSegment])
def transcript(session_id: Authorized, store=Depends(storage)): return store.transcript(session_id)

@router.post("/{session_id}/finish", response_model=MeetingSession)
def finish(session_id: Authorized, store=Depends(storage)): return store.finish(session_id)

@router.delete("/{session_id}", status_code=204)
def delete(session_id: Authorized, store=Depends(storage)):
    store.delete(session_id)
    return Response(status_code=204)

@router.post("/{session_id}/segments", response_model=TranscriptSegment, status_code=201)
async def segment(session_id: Authorized, audio: Annotated[UploadFile, File()], sequence_number: Annotated[int, Form(ge=1)], chunk_start_ms: Annotated[int, Form(ge=0)] = 0, duration_ms: Annotated[int, Form(ge=0)] = 0, service=Depends(pipeline)):
    return await service.process(session_id, sequence_number, chunk_start_ms, duration_ms, audio)

Language = Literal["en", "tr", "fa"]


@router.get("/{session_id}/summary", response_model=MeetingSummary)
async def get_summary(session_id: Authorized, language: Language | None = None, service=Depends(summaries),
                      ai=Depends(intelligence)):
    """The stored summary (English), or ?language=tr|fa: machine-translated."""
    summary = service.get(session_id)
    if summary is None:
        raise ApiError("SUMMARY_NOT_FOUND", "No summary has been generated for this meeting yet.", 404)
    if language and language != summary.language and summary.status == "completed":
        summary = await ai.localized(session_id, summary, language)
    return summary

@router.post("/{session_id}/summary", response_model=MeetingSummary)
async def generate_summary(session_id: Authorized, service=Depends(summaries)):
    return await service.generate(session_id)


@router.post("/{session_id}/ask", response_model=AskAnswer)
async def ask(session_id: Authorized, body: AskRequest, ai=Depends(intelligence)):
    """Answer a question from this meeting's transcript only (with cited parts)."""
    return await ai.ask(session_id, body)


@router.get("/{session_id}/report.pdf")
async def report(session_id: Authorized, language: Language = "en", transcript: bool = Query(False),
                 ai=Depends(intelligence)):
    """The meeting report as a PDF, in the meeting's language of choice."""
    pdf = await ai.report(session_id, language, transcript)
    safe = re.sub(r"[^a-zA-Z0-9-]", "", session_id) or "meeting"
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="meeting-report-{safe}-{language}.pdf"',
                             "Cache-Control": "no-store"})
