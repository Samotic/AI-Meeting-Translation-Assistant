"""Session storage shared by the API layer.

MemoryStorage keeps everything in process memory (tests, BACKEND_MODE=mock).
The running app uses DatabaseStorage (db_store.py), which implements the same
methods on the T06 database. SafeStorage hides infrastructure errors.
"""

from threading import RLock
from datetime import datetime, timezone
from app.exceptions import ApiError


def missing():
    return ApiError("SESSION_NOT_FOUND", "The requested meeting session does not exist.", 404)


def finished():
    return ApiError("SESSION_FINISHED", "The meeting session has finished.", 409)


def duplicate():
    return ApiError("DUPLICATE_SEQUENCE", "The sequence number is already in use.", 409)


def summary_busy():
    return ApiError("SUMMARY_IN_PROGRESS", "A summary is already being generated for this meeting.", 409)


def meeting_duration_ms(session, segments) -> int | None:
    """Recorded length: end of the last part, else wall-clock time."""
    ends = [s.end_ms for s in segments]
    if ends:
        return max(ends)
    if session.ended_at and session.created_at:
        return max(0, int((session.ended_at - session.created_at).total_seconds() * 1000))
    return None


class MemoryStorage:
    """Process-local development storage; no data survives restart."""
    def __init__(self):
        self.lock = RLock()
        self.sessions = {}
        self.segments = {}
        self.pending = set()
        self.tokens = {}
        self.summaries = {}

    def create(self, session, token_hash=None):
        with self.lock:
            self.sessions[session.session_id] = session
            self.segments[session.session_id] = {}
            self.tokens[session.session_id] = token_hash

    def token_hash(self, session_id):
        with self.lock:
            if session_id not in self.sessions: raise missing()
            return self.tokens.get(session_id)

    def _with_summary(self, session):
        summary = self.summaries.get(session.session_id)
        return session.model_copy(update={"summary_status": summary.status if summary else None})

    def get(self, session_id):
        with self.lock:
            session = self.sessions.get(session_id)
            return self._with_summary(session) if session else None

    def list_sessions(self):
        with self.lock:
            return sorted((self._with_summary(s) for s in self.sessions.values()), key=lambda s: s.created_at, reverse=True)

    def finish(self, session_id):
        with self.lock:
            session = self.sessions.get(session_id)
            if session is None: raise missing()
            if session.status == "active":
                ended = datetime.now(timezone.utc)
                session = session.model_copy(update={"status": "finished", "ended_at": ended})
                session = session.model_copy(update={"duration_ms": meeting_duration_ms(session, self.segments[session_id].values())})
                self.sessions[session_id] = session
            return self._with_summary(session)

    def delete(self, session_id):
        with self.lock:
            if session_id not in self.sessions: raise missing()
            del self.sessions[session_id]
            del self.segments[session_id]
            self.tokens.pop(session_id, None)
            self.summaries.pop(session_id, None)

    def reserve(self, session_id, sequence):
        with self.lock:
            session = self.sessions.get(session_id)
            if session is None: raise missing()
            if session.status != "active": raise finished()
            key = (session_id, sequence)
            existing = self.segments[session_id].get(sequence)
            if (existing is not None and existing.status != "failed") or key in self.pending:
                raise duplicate()
            self.pending.add(key)
            return session

    def release(self, session_id, sequence):
        with self.lock: self.pending.discard((session_id, sequence))

    def save(self, segment):
        with self.lock:
            session = self.sessions.get(segment.session_id)
            if session is None: raise missing()
            if session.status != "active": raise finished()
            existing = self.segments[segment.session_id].get(segment.sequence_number)
            if existing is not None and existing.status != "failed":
                raise duplicate()
            self.segments[segment.session_id][segment.sequence_number] = segment

    def transcript(self, session_id):
        with self.lock:
            if session_id not in self.sessions: raise missing()
            return [v for _, v in sorted(self.segments[session_id].items())]

    def get_summary(self, session_id):
        with self.lock:
            if session_id not in self.sessions: raise missing()
            return self.summaries.get(session_id)

    def begin_summary(self, session_id):
        from app.models.schemas import MeetingSummary
        with self.lock:
            if session_id not in self.sessions: raise missing()
            current = self.summaries.get(session_id)
            if current is not None and current.status == "pending": raise summary_busy()
            now = datetime.now(timezone.utc)
            self.summaries[session_id] = MeetingSummary(session_id=session_id, status="pending", created_at=now, updated_at=now)

    def save_summary(self, summary):
        with self.lock:
            if summary.session_id not in self.sessions: raise missing()
            previous = self.summaries.get(summary.session_id)
            now = datetime.now(timezone.utc)
            summary = summary.model_copy(update={"created_at": previous.created_at if previous else now, "updated_at": now})
            self.summaries[summary.session_id] = summary
            return summary


class SafeStorage:
    """Translate infrastructure failures without leaking their details."""
    def __init__(self, delegate): self.delegate = delegate
    def __getattr__(self, name):
        operation = getattr(self.delegate, name)
        if not callable(operation):
            return operation
        def call(*args, **kwargs):
            try:
                return operation(*args, **kwargs)
            except ApiError:
                raise
            except Exception as exc:
                raise ApiError("STORAGE_FAILURE", "Storage operation failed.", 500) from exc
        return call
