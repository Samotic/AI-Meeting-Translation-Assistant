import asyncio
from datetime import datetime, timezone
from uuid import uuid4
from app.exceptions import ApiError
from app.models.schemas import TranscriptSegment
from app.services.contracts import InvalidAudioError, NoSpeechError, ServiceError

FORMATS = {"audio/webm", "audio/ogg", "audio/mp4", "audio/x-m4a", "audio/mpeg", "audio/wav", "audio/x-wav", "audio/flac", "audio/x-flac"}

class Pipeline:
    def __init__(self, storage, asr, translator, settings):
        self.storage, self.asr, self.translator, self.settings = storage, asr, translator, settings

    async def process(self, session_id, sequence, start, duration, upload):
        session = self.storage.reserve(session_id, sequence)
        try:
            if upload.content_type is None or upload.content_type.split(";")[0].lower() not in FORMATS:
                raise ApiError("UNSUPPORTED_AUDIO_FORMAT", "Unsupported audio format.", 415)
            data = await upload.read(self.settings.max_audio_bytes + 1)
            if len(data) > self.settings.max_audio_bytes: raise ApiError("AUDIO_TOO_LARGE", "Audio exceeds the upload limit.", 413)
            if not data: raise ApiError("EMPTY_AUDIO", "Audio is empty.", 400)
            if self.asr is None or self.translator is None:
                raise ApiError("SERVICE_UNAVAILABLE", "Speech recognition or translation is not configured.", 503)
            try:
                result = await asyncio.wait_for(asyncio.to_thread(self.asr.transcribe, data, session.source_language, start, duration), self.settings.timeout)
            except TimeoutError: raise ApiError("ASR_TIMEOUT", "Speech recognition timed out.", 504)
            except InvalidAudioError: raise ApiError("INVALID_AUDIO", "The audio could not be decoded.", 422)
            except NoSpeechError: return self._silent(session, session_id, sequence, start, duration)
            except ServiceError as exc: raise ApiError(exc.code, exc.message, exc.status)
            except Exception: raise ApiError("ASR_FAILED", "Speech recognition failed.", 502)
            if not result.text or not result.text.strip(): raise ApiError("EMPTY_RECOGNIZED_TEXT", "No speech was recognized.", 422)
            if result.start_ms < 0 or result.end_ms < result.start_ms: raise ApiError("ASR_FAILED", "Speech recognition returned invalid timestamps.", 502)
            try:
                translation = await asyncio.wait_for(asyncio.to_thread(self.translator.translate, result.text, session.source_language, session.target_language), self.settings.timeout)
            except TimeoutError: raise ApiError("MT_FAILED", "Translation timed out.", 504)
            except ServiceError as exc: raise ApiError(exc.code, exc.message, exc.status)
            except Exception: raise ApiError("MT_FAILED", "Translation failed.", 502)
            if not isinstance(translation, str) or not translation.strip(): raise ApiError("MT_FAILED", "Translation failed.", 502)
            segment = TranscriptSegment(segment_id=str(uuid4()), session_id=session_id, sequence_number=sequence, start_ms=result.start_ms, end_ms=result.end_ms, source_language=session.source_language, target_language=session.target_language, original_text=result.text, translated_text=translation, created_at=datetime.now(timezone.utc), provider=self.settings.mode)
            self.storage.save(segment)
            return segment
        finally:
            self.storage.release(session_id, sequence)
            await upload.close()

    def _silent(self, session, session_id, sequence, start, duration):
        """A silent chunk is a normal outcome: the frontend shows it quietly."""
        segment = TranscriptSegment(segment_id=str(uuid4()), session_id=session_id, sequence_number=sequence, start_ms=start, end_ms=start + duration, source_language=session.source_language, target_language=session.target_language, original_text="", translated_text="", status="empty", error_code="NO_SPEECH", created_at=datetime.now(timezone.utc), provider=self.settings.mode)
        self.storage.save(segment)
        return segment
