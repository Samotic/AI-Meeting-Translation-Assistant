"""Logging filter preventing transcript text, tokens, secrets, or audio in logs."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence

SENSITIVE_EXTRA_KEYS = frozenset(
    {
        "original_text",
        "translated_text",
        "session_token",
        "token",
        "token_hash",
        "authorization",
        "x_session_token",
        "audio",
        "audio_bytes",
        "raw_audio",
        "api_key",
        "app_secret_key",
        "asr_api_key",
        "mt_api_key",
        "password",
    }
)

_HEADER_SECRET_RE = re.compile(
    r"(?i)(authorization\s*[:=]\s*bearer\s+|x-session-token\s*[:=]\s*)([^\s,;'\"]+)"
)
_KV_SECRET_RE = re.compile(
    r"(?i)(['\"]?(?:original_text|translated_text|session_token|token_hash|"
    r"audio_bytes|raw_audio|app_secret_key|asr_api_key|mt_api_key|"
    r"api_key|password)['\"]?\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s,}\]]+)"
)
_URL_CREDENTIALS_RE = re.compile(r"(://[^:/@\s]+:)([^@/\s]+)(@)")


def sanitize_log_text(text: str) -> str:
    """Redact sensitive key/value pairs, tokens, and URL credentials from text."""
    redacted = _HEADER_SECRET_RE.sub(r"\1[REDACTED]", text)
    redacted = _KV_SECRET_RE.sub(r"\1[REDACTED]", redacted)
    redacted = _URL_CREDENTIALS_RE.sub(r"\1***\3", redacted)
    return redacted


def _sanitize_arg(value: object) -> object:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<redacted-bytes len={len(value)}>"
    return value


class SensitiveDataFilter(logging.Filter):
    """Logging filter stripping transcript text, tokens, secrets, and raw audio."""

    def filter(self, record: logging.LogRecord) -> bool:
        for key in list(record.__dict__.keys()):
            if key.lower() in SENSITIVE_EXTRA_KEYS and record.__dict__[key] is not None:
                record.__dict__[key] = "[REDACTED]"

        if isinstance(record.args, dict):
            record.args = {
                k: (
                    "[REDACTED]"
                    if str(k).lower() in SENSITIVE_EXTRA_KEYS
                    else _sanitize_arg(v)
                )
                for k, v in record.args.items()
            }
        elif isinstance(record.args, tuple):
            record.args = tuple(_sanitize_arg(item) for item in record.args)

        if record.name.startswith("uvicorn.access") and isinstance(record.args, tuple):
            # uvicorn's AccessFormatter unpacks these args (client, method, path,
            # version, status); keep the tuple and sanitise each item instead.
            record.args = tuple(
                sanitize_log_text(item) if isinstance(item, str) else item for item in record.args
            )
            return True

        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)

        # uvicorn prints `color_message` (same format, same args) on a colour
        # terminal; render it too, or it shows "[%d]" once args are dropped.
        color_message = record.__dict__.get("color_message")
        if isinstance(color_message, str) and record.args:
            try:
                color_message = color_message % record.args
            except Exception:
                color_message = rendered
            record.__dict__["color_message"] = sanitize_log_text(color_message)

        record.msg = sanitize_log_text(rendered)
        record.args = None
        return True


def _attach_filter_if_missing(
    target: logging.Logger | logging.Handler,
    log_filter: SensitiveDataFilter,
) -> None:
    if not any(isinstance(existing, SensitiveDataFilter) for existing in target.filters):
        target.addFilter(log_filter)


def install_sensitive_data_filter(
    logger_names: Sequence[str] = ("", "app", "uvicorn", "uvicorn.access", "uvicorn.error"),
) -> SensitiveDataFilter:
    """Idempotently attach SensitiveDataFilter to loggers, handlers, and app loggers."""
    log_filter = SensitiveDataFilter()

    for name in logger_names:
        target_logger = logging.getLogger(name)
        _attach_filter_if_missing(target_logger, log_filter)
        for handler in target_logger.handlers:
            _attach_filter_if_missing(handler, log_filter)

    for existing_name, existing_obj in list(logging.Logger.manager.loggerDict.items()):
        if isinstance(existing_obj, logging.Logger) and (
            existing_name == "app" or existing_name.startswith("app.")
        ):
            _attach_filter_if_missing(existing_obj, log_filter)
            for handler in existing_obj.handlers:
                _attach_filter_if_missing(handler, log_filter)

    return log_filter
