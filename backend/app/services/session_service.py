from datetime import datetime, timezone
from uuid import uuid4
from app.exceptions import ApiError
from app.models.schemas import CreatedSession, MeetingSession
from app.security.tokens import generate_session_token, hash_session_token, verify_session_token
from app.services.storage import missing

LANGUAGES = ("en", "tr")  # default; the live app adds "fa" when it can translate Persian


def forbidden():
    return ApiError("SESSION_FORBIDDEN", "This browser has no access to the meeting session.", 403)


class SessionService:
    def __init__(self, storage, require_token: bool = False, languages=LANGUAGES):
        self.storage, self.require_token = storage, require_token
        self.languages = tuple(languages)

    def create(self, request) -> CreatedSession:
        src, tgt = request.source_language, request.target_language
        if src not in self.languages or tgt not in self.languages:
            raise ApiError("UNSUPPORTED_LANGUAGE", f"Supported languages are {', '.join(self.languages)}.", 422)
        if src == tgt:
            raise ApiError("INVALID_LANGUAGE_PAIR", "Source and target languages must differ.", 422)
        if "en" not in (src, tgt):  # summaries, questions and reports read the English side
            raise ApiError("INVALID_LANGUAGE_PAIR", "One of the two languages must be English.", 422)
        now = datetime.now(timezone.utc)
        title = " ".join((request.title or "").split()) or None
        session = MeetingSession(session_id=str(uuid4()), created_at=now, started_at=now, source_language=request.source_language, target_language=request.target_language, status="active", title=title)
        token = generate_session_token()
        self.storage.create(session, token_hash=hash_session_token(token))  # only the hash is stored
        return CreatedSession(**session.model_dump(), session_token=token)

    def get(self, session_id):
        session = self.storage.get(session_id)
        if session is None: raise missing()
        return session

    def authorize(self, session_id: str, token: str | None) -> None:
        """Raise 404 for an unknown meeting and 403 for a missing or wrong token."""
        stored = self.storage.token_hash(session_id)
        if self.require_token and not verify_session_token(token, stored):
            raise forbidden()

    def lookup(self, credentials) -> list[MeetingSession]:
        """The meetings whose tokens are valid; others are skipped silently."""
        found = []
        for c in credentials:
            try:
                if verify_session_token(c.session_token, self.storage.token_hash(c.session_id)):
                    found.append(self.storage.get(c.session_id))
            except ApiError:
                continue
        return sorted((s for s in found if s is not None), key=lambda s: s.created_at, reverse=True)
