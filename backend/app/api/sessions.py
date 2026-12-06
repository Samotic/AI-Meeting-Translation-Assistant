"""Session and transcript segment API routes with ownership and input guards."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.responses import StreamingResponse

from app.api.dependencies import get_app_settings, require_session_owner
from app.core.config import Settings
from app.db.dependencies import get_segment_repository, get_session_repository
from app.models import MeetingSession, SegmentStatus
from app.repositories import SegmentRepository, SessionRepository
from app.schemas import (
    SegmentResponse,
    SessionCreateRequest,
    SessionCreateResponse,
    SessionResponse,
    TranscriptResponse,
)
from app.security import (
    InputValidationError,
    validate_audio_upload,
    validate_language_pair,
)
from app.services.export import (
    EXPORT_MEDIA_TYPES,
    ExportFormat,
    SrtTrack,
    build_safe_export_filename,
    iter_transcript_export,
)
from app.services.storage import in_memory_audio_buffer

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


@router.post(
    "",
    response_model=SessionCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new meeting translation session and return its ownership token",
)
def create_session(
    payload: SessionCreateRequest,
    session_repo: SessionRepository = Depends(get_session_repository),
    settings: Settings = Depends(get_app_settings),
) -> SessionCreateResponse:
    """Validate allowed languages, create a session, and return session_token once."""
    src, tgt = validate_language_pair(
        payload.source_language,
        payload.target_language,
        settings.allowed_languages,
    )
    meeting, raw_token = session_repo.create_session_with_token(
        source_language=src,
        target_language=tgt,
    )
    logger.info("HTTP create session_id=%s status=%s", meeting.id, meeting.status.value)
    return SessionCreateResponse(
        session_id=meeting.id,
        source_language=meeting.source_language,
        target_language=meeting.target_language,
        status=meeting.status,
        created_at=meeting.created_at,
        ended_at=meeting.ended_at,
        session_token=raw_token,
    )


@router.get(
    "/{session_id}",
    response_model=SessionResponse,
    summary="Get metadata for an owned meeting session",
)
def get_session(
    meeting: MeetingSession = Depends(require_session_owner),
) -> SessionResponse:
    """Return session metadata after verifying X-Session-Token ownership."""
    return SessionResponse.model_validate(meeting)


@router.get(
    "/{session_id}/transcript",
    response_model=TranscriptResponse,
    summary="Get ordered transcript segments for an owned meeting session",
)
def get_transcript(
    meeting: MeetingSession = Depends(require_session_owner),
    segment_repo: SegmentRepository = Depends(get_segment_repository),
) -> TranscriptResponse:
    """Return all segments ordered by sequence_number for the owned session."""
    segments = segment_repo.get_transcript(meeting.id)
    return TranscriptResponse.from_models(meeting, segments)


@router.get(
    "/{session_id}/export",
    summary="Stream transcript export as txt, json, srt, or md without disk storage",
    responses={
        200: {"description": "Streaming file download with Content-Disposition attachment."},
        403: {"description": "Missing or invalid X-Session-Token."},
        404: {"description": "Session not found."},
        422: {"description": "Unsupported export format or srt_track option."},
    },
)
def export_transcript(
    meeting: MeetingSession = Depends(require_session_owner),
    format: str = Query(default="txt", alias="format"),
    srt_track: str = Query(default="both", alias="srt_track"),
    segment_repo: SegmentRepository = Depends(get_segment_repository),
) -> StreamingResponse:
    """Stream an in-memory transcript export without persisting any file on the server."""
    try:
        export_format = ExportFormat(format.strip().lower())
    except ValueError as exc:
        raise InputValidationError(
            "Unsupported export format. Allowed formats: txt, json, srt, md.",
            status_code=422,
            error_code="UNSUPPORTED_EXPORT_FORMAT",
        ) from exc

    try:
        resolved_track = SrtTrack(srt_track.strip().lower())
    except ValueError as exc:
        raise InputValidationError(
            "Invalid srt_track. Allowed options: both, original, translated.",
            status_code=422,
            error_code="INVALID_SRT_TRACK",
        ) from exc

    segments = segment_repo.get_transcript(meeting.id)
    safe_filename = build_safe_export_filename(
        meeting.id, export_format, resolved_track
    )

    logger.info(
        "HTTP export session_id=%s format=%s srt_track=%s segment_count=%d",
        meeting.id,
        export_format.value,
        resolved_track.value,
        len(segments),
    )

    return StreamingResponse(
        iter_transcript_export(
            meeting,
            segments,
            export_format=export_format,
            srt_track=resolved_track,
        ),
        media_type=EXPORT_MEDIA_TYPES[export_format],
        headers={
            "Content-Disposition": f'attachment; filename="{safe_filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/{session_id}/segments",
    response_model=SegmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Validate audio upload and append a transcript segment",
)
async def add_segment(
    meeting: MeetingSession = Depends(require_session_owner),
    audio: UploadFile = File(...),
    start_ms: int = Form(...),
    end_ms: int = Form(...),
    original_text: str | None = Form(default=None),
    translated_text: str | None = Form(default=None),
    segment_repo: SegmentRepository = Depends(get_segment_repository),
    settings: Settings = Depends(get_app_settings),
) -> SegmentResponse:
    """Validate audio upload limits/MIME and persist segment metadata without storing audio."""
    try:
        # Read at most max_upload_bytes + 1 so oversized uploads fail without OOM.
        payload = await audio.read(settings.max_upload_bytes + 1)
    finally:
        await audio.close()

    validate_audio_upload(
        content_type=audio.content_type,
        size_bytes=len(payload),
        start_ms=start_ms,
        end_ms=end_ms,
        max_upload_bytes=settings.max_upload_bytes,
        max_duration_ms=settings.max_segment_duration_ms,
        allowed_mime_types=settings.allowed_audio_mime_types,
    )

    segment_status = (
        SegmentStatus.SUCCESS
        if (original_text is not None or translated_text is not None)
        else SegmentStatus.PENDING
    )

    # Raw audio is strictly handled in-memory and discarded at block exit.
    with in_memory_audio_buffer(payload):
        segment = segment_repo.add_segment(
            meeting.id,
            start_ms=start_ms,
            end_ms=end_ms,
            original_text=original_text,
            translated_text=translated_text,
            status=segment_status,
        )

    logger.info(
        "HTTP add segment session_id=%s segment_id=%s sequence_number=%d duration_ms=%d",
        meeting.id,
        segment.id,
        segment.sequence_number,
        end_ms - start_ms,
    )
    return SegmentResponse.from_model(segment, session=meeting)


@router.post(
    "/{session_id}/finish",
    response_model=SessionResponse,
    summary="Finish an owned meeting session",
)
def finish_session(
    meeting: MeetingSession = Depends(require_session_owner),
    session_repo: SessionRepository = Depends(get_session_repository),
) -> SessionResponse:
    """Transition an owned session to finished status."""
    finished = session_repo.finish_session(meeting.id)
    logger.info("HTTP finish session_id=%s status=%s", finished.id, finished.status.value)
    return SessionResponse.model_validate(finished)


@router.delete(
    "/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Hard-delete an owned meeting session and all its transcript segments",
    responses={
        204: {"description": "Session and associated segments permanently deleted."},
        403: {"description": "Missing or invalid X-Session-Token."},
        404: {"description": "Session not found (never existed or already deleted)."},
    },
)
def delete_session(
    meeting: MeetingSession = Depends(require_session_owner),
    session_repo: SessionRepository = Depends(get_session_repository),
) -> Response:
    """Hard-delete an owned session and its segments; repeat calls return 404."""
    session_repo.delete_session(meeting.id)
    logger.info("HTTP delete completed session_id=%s", meeting.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
