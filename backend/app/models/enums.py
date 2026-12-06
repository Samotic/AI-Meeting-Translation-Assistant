"""Domain status enumerations for meeting sessions and transcript segments."""

from __future__ import annotations

from enum import Enum


class SessionStatus(str, Enum):
    """Lifecycle states for a translation meeting session."""

    CREATED = "created"
    ACTIVE = "active"
    FINISHED = "finished"
    DELETED = "deleted"


class SegmentStatus(str, Enum):
    """Processing states for an individual ASR/MT transcript segment."""

    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"
    EMPTY = "empty"  # valid audio without speech (error_code NO_SPEECH)


class SummaryStatus(str, Enum):
    """Generation states for an end-of-meeting AI summary."""

    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
