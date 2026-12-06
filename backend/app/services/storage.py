from threading import RLock
from datetime import datetime, timezone
from app.exceptions import ApiError

def missing():
    return ApiError("SESSION_NOT_FOUND", "The requested meeting session does not exist.", 404)

def finished():
    return ApiError("SESSION_FINISHED", "The meeting session has finished.", 409)

class MemoryStorage:
    """Process-local development storage; no data survives restart."""
    def __init__(self):
        self.lock = RLock()
        self.sessions = {}
        self.segments = {}
        self.pending = set()

    def create(self, session):
        with self.lock:
            self.sessions[session.session_id] = session
            self.segments[session.session_id] = {}

    def get(self, session_id):
        with self.lock:
            return self.sessions.get(session_id)

    def list_sessions(self):
        with self.lock:
            return list(self.sessions.values())

    def finish(self, session_id):
        with self.lock:
            session = self.sessions.get(session_id)
            if session is None: raise missing()
            if session.status == "active":
                session = session.model_copy(update={"status": "finished", "ended_at": datetime.now(timezone.utc)})
                self.sessions[session_id] = session
            return session

    def delete(self, session_id):
        with self.lock:
            if session_id not in self.sessions: raise missing()
            del self.sessions[session_id]
            del self.segments[session_id]

    def reserve(self, session_id, sequence):
        with self.lock:
            session = self.sessions.get(session_id)
            if session is None: raise missing()
            if session.status != "active": raise finished()
            key = (session_id, sequence)
            if sequence in self.segments[session_id] or key in self.pending:
                raise ApiError("DUPLICATE_SEQUENCE", "The sequence number is already in use.", 409)
            self.pending.add(key)
            return session

    def release(self, session_id, sequence):
        with self.lock: self.pending.discard((session_id, sequence))

    def save(self, segment):
        with self.lock:
            session = self.sessions.get(segment.session_id)
            if session is None: raise missing()
            if session.status != "active": raise finished()
            if segment.sequence_number in self.segments[segment.session_id]:
                raise ApiError("DUPLICATE_SEQUENCE", "The sequence number is already in use.", 409)
            self.segments[segment.session_id][segment.sequence_number] = segment

    def transcript(self, session_id):
        with self.lock:
            if session_id not in self.sessions: raise missing()
            return [v for _, v in sorted(self.segments[session_id].items())]

class SafeStorage:
    """Translate infrastructure failures without leaking their details."""
    def __init__(self, delegate): self.delegate = delegate
    def __getattr__(self, name):
        operation = getattr(self.delegate, name)
        def call(*args, **kwargs):
            try:
                return operation(*args, **kwargs)
            except ApiError:
                raise
            except Exception as exc:
                raise ApiError("STORAGE_FAILURE", "Storage operation failed.", 500) from exc
        return call
