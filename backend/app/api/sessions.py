from typing import Annotated
from fastapi import APIRouter, Depends, File, Form, UploadFile, Response
from app.dependencies import sessions, pipeline, storage
from app.models.schemas import CreateSession, MeetingSession, TranscriptSegment

router = APIRouter(prefix="/api/sessions", tags=["sessions"])

@router.post("", response_model=MeetingSession, status_code=201)
def create(body: CreateSession, service=Depends(sessions)): return service.create(body)

@router.get("", response_model=list[MeetingSession])
def list_sessions(store=Depends(storage)): return store.list_sessions()

@router.get("/{session_id}", response_model=MeetingSession)
def get(session_id: str, service=Depends(sessions)): return service.get(session_id)

@router.get("/{session_id}/transcript", response_model=list[TranscriptSegment])
def transcript(session_id: str, store=Depends(storage)): return store.transcript(session_id)

@router.post("/{session_id}/finish", response_model=MeetingSession)
def finish(session_id: str, store=Depends(storage)): return store.finish(session_id)

@router.delete("/{session_id}", status_code=204)
def delete(session_id: str, store=Depends(storage)):
    store.delete(session_id)
    return Response(status_code=204)

@router.post("/{session_id}/segments", response_model=TranscriptSegment, status_code=201)
async def segment(session_id: str, audio: Annotated[UploadFile, File()], sequence_number: Annotated[int, Form(ge=1)], chunk_start_ms: Annotated[int, Form(ge=0)] = 0, duration_ms: Annotated[int, Form(ge=0)] = 0, service=Depends(pipeline)):
    return await service.process(session_id, sequence_number, chunk_start_ms, duration_ms, audio)
