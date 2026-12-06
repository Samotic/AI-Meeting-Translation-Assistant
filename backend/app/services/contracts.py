from dataclasses import dataclass
from typing import Protocol
from app.models.schemas import MeetingSession, TranscriptSegment

@dataclass
class TranscriptionResult:
    text: str
    start_ms: int
    end_ms: int

class ASR(Protocol):
    # In real mode the adapter must decode/validate the audio before returning.
    validates_audio: bool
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

class Translator(Protocol):
    def translate(self, text: str, source_language: str, target_language: str) -> str: ...

class Storage(Protocol):
    # Implementations must atomically enforce uniqueness and active status on save.
    def create(self, session: MeetingSession) -> None: ...
    def get(self, session_id: str) -> MeetingSession | None: ...
    def list_sessions(self) -> list[MeetingSession]: ...
    def finish(self, session_id: str) -> MeetingSession: ...
    def delete(self, session_id: str) -> None: ...
    def reserve(self, session_id: str, sequence: int) -> MeetingSession: ...
    def release(self, session_id: str, sequence: int) -> None: ...
    def save(self, segment: TranscriptSegment) -> None: ...
    def transcript(self, session_id: str) -> list[TranscriptSegment]: ...
