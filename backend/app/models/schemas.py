from datetime import datetime
from typing import Literal
from pydantic import BaseModel

class CreateSession(BaseModel):
    source_language: str
    target_language: str

class MeetingSession(BaseModel):
    session_id: str
    created_at: datetime
    ended_at: datetime | None = None
    source_language: str
    target_language: str
    status: Literal["active", "finished"]

class TranscriptSegment(BaseModel):
    segment_id: str
    session_id: str
    sequence_number: int
    start_ms: int
    end_ms: int
    source_language: str
    target_language: str
    original_text: str
    translated_text: str
    status: Literal["completed", "empty"] = "completed"
    error_code: str | None = None
    created_at: datetime
    provider: str
