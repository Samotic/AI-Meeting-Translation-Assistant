"""Pure in-memory streaming exporters for TXT, Markdown, JSON, and SRT."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Sequence
from enum import Enum

from app.models import MeetingSession, SegmentStatus, TranscriptSegment
from app.schemas import TranscriptResponse

FAILED_SEGMENT_MARKER = "[çeviri başarısız]"
PENDING_SEGMENT_MARKER = "[işleniyor]"


class ExportFormat(str, Enum):
    """Supported transcript download formats."""

    TXT = "txt"
    MD = "md"
    JSON = "json"
    SRT = "srt"


class SrtTrack(str, Enum):
    """Subtitle text track options for SRT exports."""

    BOTH = "both"
    ORIGINAL = "original"
    TRANSLATED = "translated"


EXPORT_MEDIA_TYPES: dict[ExportFormat, str] = {
    ExportFormat.TXT: "text/plain; charset=utf-8",
    ExportFormat.MD: "text/markdown; charset=utf-8",
    ExportFormat.JSON: "application/json; charset=utf-8",
    ExportFormat.SRT: "application/x-subrip; charset=utf-8",
}


def _format_timestamp(ms: int, ms_sep: str) -> str:
    clamped = max(0, ms)
    hours, rem = divmod(clamped, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}{ms_sep}{millis:03d}"


def format_timestamp_readable(ms: int) -> str:
    """Format milliseconds as ``HH:MM:SS.mmm`` for TXT/Markdown exports."""
    return _format_timestamp(ms, ".")


def format_timestamp_srt(ms: int) -> str:
    """Format milliseconds as ``HH:MM:SS,mmm`` for SubRip (.srt) exports."""
    return _format_timestamp(ms, ",")


def build_safe_export_filename(
    session_id: str,
    export_format: ExportFormat,
    srt_track: SrtTrack = SrtTrack.BOTH,
) -> str:
    """Build an ASCII attachment filename derived solely from sanitized server IDs."""
    safe_id = re.sub(r"[^a-zA-Z0-9-]", "", session_id) or "session"
    if export_format == ExportFormat.SRT and srt_track != SrtTrack.BOTH:
        return f"transcript-{safe_id}-{srt_track.value}.srt"
    return f"transcript-{safe_id}.{export_format.value}"


def _failed_label(segment: TranscriptSegment) -> str:
    if segment.error_code:
        return f"{FAILED_SEGMENT_MARKER} ({segment.error_code})"
    return FAILED_SEGMENT_MARKER


def _render_original(segment: TranscriptSegment) -> str:
    if segment.status == SegmentStatus.FAILED:
        if segment.original_text and segment.original_text.strip():
            return f"{segment.original_text} {_failed_label(segment)}"
        return _failed_label(segment)
    if segment.original_text is not None:
        return segment.original_text
    if segment.status == SegmentStatus.PENDING:
        return PENDING_SEGMENT_MARKER
    return ""


def _render_translated(segment: TranscriptSegment) -> str:
    if segment.status == SegmentStatus.FAILED:
        return _failed_label(segment)
    if segment.translated_text is not None:
        return segment.translated_text
    if segment.status == SegmentStatus.PENDING:
        return PENDING_SEGMENT_MARKER
    return ""


def iter_export_txt(
    session: MeetingSession,
    segments: Sequence[TranscriptSegment],
) -> Iterator[bytes]:
    """Stream a readable plain-text transcript as UTF-8 bytes."""
    ended = session.ended_at.isoformat() if session.ended_at else "-"
    header = (
        f"Meeting Transcript\n"
        f"Session ID: {session.id}\n"
        f"Languages: {session.source_language} -> {session.target_language}\n"
        f"Status: {session.status.value}\n"
        f"Created At: {session.created_at.isoformat()}\n"
        f"Ended At: {ended}\n"
        f"{'-' * 60}\n\n"
    )
    yield header.encode("utf-8")

    if not segments:
        yield "(No transcript segments)\n".encode("utf-8")
        return

    for seg in segments:
        start = format_timestamp_readable(seg.start_ms)
        end = format_timestamp_readable(seg.end_ms)
        orig = _render_original(seg)
        trans = _render_translated(seg)
        block = (
            f"#{seg.sequence_number} [{start} - {end}] ({seg.status.value})\n"
            f"  [{session.source_language}] {orig}\n"
            f"  [{session.target_language}] {trans}\n\n"
        )
        yield block.encode("utf-8")


def iter_export_md(
    session: MeetingSession,
    segments: Sequence[TranscriptSegment],
) -> Iterator[bytes]:
    """Stream a Markdown transcript as UTF-8 bytes."""
    ended = session.ended_at.isoformat() if session.ended_at else "-"
    header = (
        f"# Meeting Transcript\n\n"
        f"- **Session ID:** `{session.id}`\n"
        f"- **Languages:** `{session.source_language}` -> `{session.target_language}`\n"
        f"- **Status:** `{session.status.value}`\n"
        f"- **Created At:** `{session.created_at.isoformat()}`\n"
        f"- **Ended At:** `{ended}`\n\n"
        f"## Segments\n\n"
    )
    yield header.encode("utf-8")

    if not segments:
        yield "_No transcript segments._\n".encode("utf-8")
        return

    for seg in segments:
        start = format_timestamp_readable(seg.start_ms)
        end = format_timestamp_readable(seg.end_ms)
        orig = _render_original(seg)
        trans = _render_translated(seg)
        status_badge = (
            f"**{seg.status.value.upper()}** — `{FAILED_SEGMENT_MARKER}`"
            if seg.status == SegmentStatus.FAILED
            else f"`{seg.status.value}`"
        )
        block = (
            f"### #{seg.sequence_number} `{start} - {end}` ({status_badge})\n\n"
            f"- **{session.source_language}:** {orig}\n"
            f"- **{session.target_language}:** {trans}\n\n"
        )
        yield block.encode("utf-8")


def iter_export_json(
    session: MeetingSession,
    segments: Sequence[TranscriptSegment],
) -> Iterator[bytes]:
    """Stream a full JSON transcript compatible with TranscriptResponse."""
    payload = TranscriptResponse.from_models(session, segments).model_dump(mode="json")
    for seg_dict in payload["segments"]:
        if seg_dict["status"] == SegmentStatus.FAILED.value:
            seg_dict["display_warning"] = FAILED_SEGMENT_MARKER
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    yield serialized.encode("utf-8")


def iter_export_srt(
    session: MeetingSession,
    segments: Sequence[TranscriptSegment],
    *,
    track: SrtTrack = SrtTrack.BOTH,
) -> Iterator[bytes]:
    """Stream SubRip (.srt) subtitle cues for original, translated, or both tracks."""
    if not segments:
        return

    for cue_index, seg in enumerate(segments, start=1):
        start = format_timestamp_srt(seg.start_ms)
        end = format_timestamp_srt(seg.end_ms)
        if track == SrtTrack.ORIGINAL:
            lines = [_render_original(seg)]
        elif track == SrtTrack.TRANSLATED:
            lines = [_render_translated(seg)]
        else:
            lines = [
                f"[{session.source_language}] {_render_original(seg)}",
                f"[{session.target_language}] {_render_translated(seg)}",
            ]
        cue = f"{cue_index}\n{start} --> {end}\n" + "\n".join(lines) + "\n\n"
        yield cue.encode("utf-8")


def iter_transcript_export(
    session: MeetingSession,
    segments: Sequence[TranscriptSegment],
    *,
    export_format: ExportFormat,
    srt_track: SrtTrack = SrtTrack.BOTH,
) -> Iterator[bytes]:
    """Dispatch to the requested in-memory streaming exporter."""
    if export_format == ExportFormat.TXT:
        return iter_export_txt(session, segments)
    if export_format == ExportFormat.MD:
        return iter_export_md(session, segments)
    if export_format == ExportFormat.JSON:
        return iter_export_json(session, segments)
    if export_format == ExportFormat.SRT:
        return iter_export_srt(session, segments, track=srt_track)
    raise ValueError(f"Unsupported export format: {export_format!r}")
