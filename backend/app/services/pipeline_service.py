import asyncio
import functools
import logging
from datetime import datetime, timezone
from uuid import uuid4
from app.exceptions import ApiError
from app.models.schemas import TranscriptSegment
from app.services.contracts import InvalidAudioError, NoSpeechError, ServiceError

log = logging.getLogger(__name__)

FORMATS = {"audio/webm", "audio/ogg", "audio/mp4", "audio/x-m4a", "audio/mpeg", "audio/wav", "audio/x-wav", "audio/flac", "audio/x-flac"}


class Pipeline:
    """One audio part: speech recognition, then translation, then storage.

    Outcomes (status codes are the HTTP answer):
      201 completed  text and translation stored
      201 empty      silence (error_code NO_SPEECH), shown quietly
      201 failed     speech was recognised but translation failed (error_code
                     MT_FAILED): the original text is kept so nothing that was
                     said is lost; sending the part again replaces it
      4xx/5xx        recognition failed; nothing is stored, the part can be resent
    """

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
                call = functools.partial(self.asr.transcribe, data, session.source_language, start, duration)
                previous = self._previous_text(session_id, sequence)
                if previous and getattr(self.asr, "accepts_prompt", False):
                    call = functools.partial(call, prompt=previous)
                result = await asyncio.wait_for(asyncio.to_thread(call), self.settings.timeout)
            except TimeoutError: raise ApiError("ASR_TIMEOUT", "Speech recognition timed out.", 504)
            except InvalidAudioError: raise ApiError("INVALID_AUDIO", "The audio could not be decoded.", 422)
            except NoSpeechError: return self._silent(session, session_id, sequence, start, duration)
            except ServiceError as exc: raise ApiError(exc.code, exc.message, exc.status)
            except Exception: raise ApiError("ASR_FAILED", "Speech recognition failed.", 502)
            if not result.text or not result.text.strip(): raise ApiError("EMPTY_RECOGNIZED_TEXT", "No speech was recognized.", 422)
            if result.start_ms < 0 or result.end_ms < result.start_ms: raise ApiError("ASR_FAILED", "Speech recognition returned invalid timestamps.", 502)
            asr_provider = getattr(result, "provider", None) or getattr(self.asr, "name", None)
            translation, mt_provider = None, getattr(self.translator, "name", None)
            try:
                translate = functools.partial(self.translator.translate, result.text, session.source_language, session.target_language)
                if getattr(self.translator, "accepts_context", False) and previous:
                    translate = functools.partial(translate, context=previous)
                output = await asyncio.wait_for(asyncio.to_thread(translate), self.settings.timeout)
                translation = output if isinstance(output, str) else getattr(output, "text", None)
                mt_provider = getattr(output, "provider", None) or mt_provider
            except TimeoutError:
                log.warning("Translation timed out for part %s", sequence)
            except Exception as exc:
                log.warning("Translation failed for part %s (%s)", sequence, type(exc).__name__)
            failed = not isinstance(translation, str) or not translation.strip()
            segment = TranscriptSegment(
                segment_id=str(uuid4()), session_id=session_id, sequence_number=sequence,
                start_ms=result.start_ms, end_ms=result.end_ms,
                source_language=session.source_language, target_language=session.target_language,
                original_text=result.text, translated_text="" if failed else translation,
                status="failed" if failed else "completed", error_code="MT_FAILED" if failed else None,
                created_at=datetime.now(timezone.utc), provider=self.settings.mode,
                asr_provider=asr_provider, mt_provider=None if failed else mt_provider,
            )
            self.storage.save(segment)
            return segment
        finally:
            self.storage.release(session_id, sequence)
            await upload.close()

    def _previous_text(self, session_id, sequence):
        """Recognised text of the part just before this one, if it is stored.

        Speech recognisers that accept it (T04's adapters) get it as context.
        Without it, Whisper on Groq dropped the half-sentence at the start of
        a part (measured 10 Dec 2026: "build is ready. Maria will check the
        Android build tomorrow." was missing). Parts are sent one after the
        other, so the previous one is usually stored; if not, none is sent.
        """
        try:
            for seg in self.storage.transcript(session_id):
                if seg.sequence_number == sequence - 1:
                    return seg.original_text.strip() or None
        except Exception:
            log.warning("Previous part of %s could not be read for context", session_id)
        return None

    def _silent(self, session, session_id, sequence, start, duration):
        """A silent chunk is a normal outcome: the frontend shows it quietly."""
        segment = TranscriptSegment(segment_id=str(uuid4()), session_id=session_id, sequence_number=sequence, start_ms=start, end_ms=start + duration, source_language=session.source_language, target_language=session.target_language, original_text="", translated_text="", status="empty", error_code="NO_SPEECH", created_at=datetime.now(timezone.utc), provider=self.settings.mode, asr_provider=getattr(self.asr, "name", None))
        self.storage.save(segment)
        return segment
