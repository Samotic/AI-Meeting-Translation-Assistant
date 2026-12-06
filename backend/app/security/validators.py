"""Strict input validation helpers for languages and uploaded audio segments."""

from __future__ import annotations

from collections.abc import Collection

from app.security.exceptions import InputValidationError

DEFAULT_ALLOWED_LANGUAGES: tuple[str, ...] = ("en", "tr")
DEFAULT_ALLOWED_AUDIO_MIME_TYPES: tuple[str, ...] = (
    "audio/wav",
    "audio/x-wav",
    "audio/mpeg",
    "audio/mp3",
    "audio/webm",
    "audio/ogg",
    "audio/mp4",
    "audio/x-m4a",
    "audio/flac",
)


def validate_language_pair(
    source_language: str,
    target_language: str,
    allowed_languages: Collection[str] = DEFAULT_ALLOWED_LANGUAGES,
) -> tuple[str, str]:
    """Validate source/target language codes against the configured allowlist."""
    allowed = {lang.strip().lower() for lang in allowed_languages if lang.strip()}
    src = source_language.strip().lower()
    tgt = target_language.strip().lower()

    if src not in allowed or tgt not in allowed:
        raise InputValidationError(
            "Unsupported language code. Allowed languages: "
            + ", ".join(sorted(allowed))
            + ".",
            status_code=422,
            error_code="INVALID_LANGUAGE",
        )
    if src == tgt:
        raise InputValidationError(
            "source_language and target_language must be different.",
            status_code=422,
            error_code="INVALID_LANGUAGE",
        )
    return src, tgt


def validate_audio_upload(
    *,
    content_type: str | None,
    size_bytes: int,
    start_ms: int,
    end_ms: int,
    max_upload_bytes: int,
    max_duration_ms: int,
    allowed_mime_types: Collection[str] = DEFAULT_ALLOWED_AUDIO_MIME_TYPES,
) -> str:
    """Validate audio MIME type, payload size (non-empty and bounded), and duration."""
    normalized_mime = (content_type or "").split(";", 1)[0].strip().lower()
    allowed_mimes = {m.strip().lower() for m in allowed_mime_types if m.strip()}
    if not normalized_mime or normalized_mime not in allowed_mimes:
        raise InputValidationError(
            "Unsupported audio MIME type.",
            status_code=415,
            error_code="UNSUPPORTED_AUDIO_MIME_TYPE",
        )

    if size_bytes <= 0:
        raise InputValidationError(
            "Uploaded audio payload must not be empty.",
            status_code=400,
            error_code="EMPTY_AUDIO_UPLOAD",
        )

    if size_bytes > max_upload_bytes:
        raise InputValidationError(
            f"Uploaded audio exceeds maximum allowed size of {max_upload_bytes} bytes.",
            status_code=413,
            error_code="AUDIO_FILE_TOO_LARGE",
        )

    if start_ms < 0 or end_ms < start_ms:
        raise InputValidationError(
            "Segment timestamps must satisfy 0 <= start_ms <= end_ms.",
            status_code=422,
            error_code="INVALID_SEGMENT_DURATION",
        )

    if (end_ms - start_ms) > max_duration_ms:
        raise InputValidationError(
            f"Segment duration exceeds maximum allowed limit of {max_duration_ms} ms.",
            status_code=422,
            error_code="SEGMENT_DURATION_EXCEEDED",
        )

    return normalized_mime
