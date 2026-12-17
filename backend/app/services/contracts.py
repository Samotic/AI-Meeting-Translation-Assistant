from dataclasses import dataclass
from typing import Protocol
from app.models.schemas import MeetingSession, MeetingSummary, TranscriptSegment

@dataclass
class TranscriptionResult:
    text: str
    start_ms: int
    end_ms: int
    provider: str | None = None  # e.g. "local:base.en"; shown with the segment

class ASR(Protocol):
    # In real mode the adapter must decode/validate the audio before returning.
    validates_audio: bool
    # Optional: an ASR with `accepts_prompt = True` also receives prompt=<previous part's text>.
    def transcribe(self, audio: bytes, language: str, offset_ms: int, duration_ms: int) -> TranscriptionResult: ...

class InvalidAudioError(Exception):
    """Adapter rejected audio that could not be decoded."""

class NoSpeechError(Exception):
    """Audio was valid but silent: stored as a quiet "empty" segment, not a failure."""

class ServiceError(Exception):
    """Adapter failure with a stable error code and HTTP status for the client."""
    def __init__(self, code: str, message: str, status: int = 502):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status

@dataclass
class TranslationOutput:
    """What a translator may return instead of a plain str, to name the provider that answered."""
    text: str
    provider: str | None = None

class Translator(Protocol):
    # Optional: a translator with `accepts_context = True` also receives context=<previous part's text>.
    def translate(self, text: str, source_language: str, target_language: str) -> "str | TranslationOutput": ...

class Storage(Protocol):
    # Implementations must atomically enforce uniqueness and active status on save.
    # A stored segment with status "failed" may be replaced by a retry.
    def create(self, session: MeetingSession, token_hash: str | None = None) -> None: ...
    def token_hash(self, session_id: str) -> str | None: ...
    def get_summary(self, session_id: str) -> MeetingSummary | None: ...
    def begin_summary(self, session_id: str) -> None: ...
    def save_summary(self, summary: MeetingSummary) -> MeetingSummary: ...
    def get(self, session_id: str) -> MeetingSession | None: ...
    def list_sessions(self) -> list[MeetingSession]: ...
    def finish(self, session_id: str) -> MeetingSession: ...
    def delete(self, session_id: str) -> None: ...
    def reserve(self, session_id: str, sequence: int) -> MeetingSession: ...
    def release(self, session_id: str, sequence: int) -> None: ...
    def save(self, segment: TranscriptSegment) -> None: ...
    def transcript(self, session_id: str) -> list[TranscriptSegment]: ...
