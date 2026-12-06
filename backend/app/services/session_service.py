from datetime import datetime, timezone
from uuid import uuid4
from app.exceptions import ApiError
from app.models.schemas import MeetingSession
from app.services.storage import missing

class SessionService:
    def __init__(self, storage): self.storage = storage
    def create(self, request):
        if request.source_language not in {"en", "tr"} or request.target_language not in {"en", "tr"}:
            raise ApiError("UNSUPPORTED_LANGUAGE", "Supported languages are en and tr.", 422)
        if request.source_language == request.target_language:
            raise ApiError("INVALID_LANGUAGE_PAIR", "Source and target languages must differ.", 422)
        session = MeetingSession(session_id=str(uuid4()), created_at=datetime.now(timezone.utc), source_language=request.source_language, target_language=request.target_language, status="active")
        self.storage.create(session)
        return session
    def get(self, session_id):
        session = self.storage.get(session_id)
        if session is None: raise missing()
        return session
