"""Database URL and retention policy resolution from environment variables."""

from __future__ import annotations

import os

from dotenv import load_dotenv

DEFAULT_DATABASE_URL = "sqlite:///./meeting_assistant.db"
DEFAULT_RETENTION_DAYS = 7


def get_database_url() -> str:
    """Resolve the database URL from ``DATABASE_URL`` or fall back to SQLite."""
    load_dotenv(override=False)
    configured = (os.getenv("DATABASE_URL") or "").strip()
    return configured or DEFAULT_DATABASE_URL


def get_retention_days() -> int:
    """Resolve finished-session retention days from ``RETENTION_DAYS`` (default 7)."""
    load_dotenv(override=False)
    raw = (os.getenv("RETENTION_DAYS") or "").strip()
    if not raw:
        return DEFAULT_RETENTION_DAYS
    try:
        days = int(raw)
    except ValueError as exc:
        raise ValueError(
            f"RETENTION_DAYS must be a non-negative integer, got {raw!r}."
        ) from exc
    if days < 0:
        raise ValueError(
            f"RETENTION_DAYS must be a non-negative integer, got {days}."
        )
    return days
