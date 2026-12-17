"""Connect T04 speech recognition and T05 translation to the session API.

The member 3 pipeline (pipeline_service.py) talks to two small contracts
(contracts.ASR, contracts.Translator). This module wraps the real services
in those contracts and translates their errors into codes the frontend
already understands (frontend/src/lib/segments.ts):

    T04 NO_SPEECH          -> quiet "empty" segment (not an error)
    T04 INVALID_AUDIO      -> 422 INVALID_AUDIO
    T04 EMPTY_AUDIO        -> 400 EMPTY_AUDIO
    T04 ASR_RATE_LIMITED   -> 429 ASR_RATE_LIMITED   (retry offered)
    T04 ASR_TIMEOUT        -> 504 ASR_TIMEOUT        (retry offered)
    T04 ASR_UNAVAILABLE    -> 503 ASR_UNAVAILABLE    (retry offered)
    T04 ASR_AUTH_FAILED    -> 503 ASR_AUTH_FAILED
    T04 ASR_FAILED         -> 502 ASR_FAILED
    T05 any failure        -> MT_FAILED              (retry offered)

Provider choice (environment, read at start-up):

    ASR_PROVIDER / ASR_FALLBACK   see app.services.asr
    MT_PROVIDER  / MT_FALLBACK    see app.services.translation
    When a provider is not set: groq + local fallback if GROQ_API_KEY is set,
    otherwise local only, so the app also runs offline without a key.
"""

from __future__ import annotations

import logging
import os

from app.services.contracts import InvalidAudioError, NoSpeechError, ServiceError, TranscriptionResult, TranslationOutput

logger = logging.getLogger(__name__)

_ASR_STATUS = {
    "EMPTY_AUDIO": 400,
    "ASR_RATE_LIMITED": 429,
    "ASR_TIMEOUT": 504,
    "ASR_UNAVAILABLE": 503,
    "ASR_AUTH_FAILED": 503,
    "ASR_FAILED": 502,
}
_MT_STATUS = {"MT_RATE_LIMITED": 429, "MT_TIMEOUT": 504, "MT_UNAVAILABLE": 503, "MT_AUTH_FAILED": 503}


class SpeechRecognizer:
    """contracts.ASR backed by the T04 service (app.services.asr)."""

    validates_audio = True  # T04 decodes every chunk with PyAV and rejects bad audio
    accepts_prompt = True  # the previous part's text, as context across part borders

    def __init__(self, adapter):
        self.adapter = adapter
        self.name = f"{adapter.name}:{adapter.model}" if getattr(adapter, "model", "") else adapter.name

    def transcribe(self, audio: bytes, language: str, offset_ms: int, duration_ms: int, prompt: str | None = None) -> TranscriptionResult:
        from app.services.asr import ASRError

        try:
            result = self.adapter.transcribe(audio, language=language, offset_ms=offset_ms, prompt=prompt)
        except ASRError as err:
            code = err.code.value
            if code == "NO_SPEECH":
                raise NoSpeechError() from err
            if code == "INVALID_AUDIO":
                raise InvalidAudioError() from err
            logger.warning("ASR failed: %s (%s)", code, err.provider)
            raise ServiceError(code, _public_message(code), _ASR_STATUS.get(code, 502)) from err
        return TranscriptionResult(result.text, result.offset_ms, result.end_ms, provider=_label(result))


class TextTranslator:
    """contracts.Translator backed by the T05 service (app.services.translation)."""

    accepts_context = True  # the previous part's text keeps names and terms consistent (Groq uses it)

    def __init__(self, translator):
        self.translator = translator
        self.name = translator.name

    def translate(self, text: str, source_language: str, target_language: str,
                  context: str | None = None) -> TranslationOutput:
        from app.services.translation import TranslationError

        try:
            result = self.translator.translate(text, source_language, target_language, context)
            return TranslationOutput(result.text, _label(result))
        except TranslationError as err:
            logger.warning("Translation failed: %s (%s)", err.code.value, err.provider)
            raise ServiceError("MT_FAILED", "Translation failed.", _MT_STATUS.get(err.code.value, 502)) from err


def _label(result) -> str:
    """The provider that actually answered, e.g. "local:base.en" (a fallback names itself)."""
    model = getattr(result, "model", "")
    return f"{result.provider}:{model}" if model else result.provider


def _public_message(code: str) -> str:
    return {
        "EMPTY_AUDIO": "Audio is empty.",
        "ASR_RATE_LIMITED": "Speech recognition is busy. Please retry shortly.",
        "ASR_TIMEOUT": "Speech recognition timed out.",
        "ASR_UNAVAILABLE": "Speech recognition is unavailable.",
        "ASR_AUTH_FAILED": "Speech recognition is not configured on the server.",
    }.get(code, "Speech recognition failed.")


def default_provider_env() -> None:
    """Fill ASR/MT provider settings that are not set: Groq with an offline
    fallback when a key exists, otherwise offline only."""
    has_key = bool(os.getenv("GROQ_API_KEY", "").strip())
    for kind in ("ASR", "MT"):
        if not os.getenv(f"{kind}_PROVIDER"):
            os.environ[f"{kind}_PROVIDER"] = "groq" if has_key else "local"
            if has_key and not os.getenv(f"{kind}_FALLBACK"):
                os.environ[f"{kind}_FALLBACK"] = "local"


def available_languages() -> list[str]:
    """Languages a new meeting may use. English and Turkish always work (offline
    models exist). Persian needs a chat-model translator: offered only when Groq
    is the translator or its fallback and a key is set. Every meeting pairs
    English with one other language."""
    languages = ["en", "tr"]
    has_key = bool(os.getenv("GROQ_API_KEY", "").strip())
    mt = {(os.getenv(k, "") or "").split(":")[0].strip().lower() for k in ("MT_PROVIDER", "MT_FALLBACK")}
    if has_key and "groq" in mt:
        languages.append("fa")
    return languages


def build_summarizer():
    """The end-of-meeting summarizer. Not set: Groq with the offline model as
    fallback when GROQ_API_KEY is set, otherwise the offline model only.
    Returns None (summary reported as not configured) if none can be made."""
    from app.services.summary import get_summarizer
    from app.services.summary.local_summarizer import LocalSummarizer

    has_key = bool(os.getenv("GROQ_API_KEY", "").strip())
    local_ready = LocalSummarizer().available()
    if not os.getenv("SUMMARY_PROVIDER"):
        if has_key:
            os.environ["SUMMARY_PROVIDER"] = "groq"
            if local_ready and not os.getenv("SUMMARY_FALLBACK"):
                os.environ["SUMMARY_FALLBACK"] = "local"
        else:
            os.environ["SUMMARY_PROVIDER"] = "local"
    if not local_ready and "local" in (os.getenv("SUMMARY_PROVIDER", ""), os.getenv("SUMMARY_FALLBACK", "")):
        logger.warning("Offline summary model missing: run scripts/summary/prepare_local_model.py")
    try:
        return get_summarizer()
    except ValueError as exc:
        logger.warning("No summarizer: %s", exc)
        return None


def build_live_adapters(warm_up: bool = True) -> tuple[SpeechRecognizer, TextTranslator]:
    """Create the real adapters from the environment (and load local models)."""
    from app.services.asr import get_asr_adapter
    from app.services.translation import get_translator

    default_provider_env()
    asr = get_asr_adapter()
    mt = get_translator()
    if warm_up:
        for service in (asr, getattr(asr, "primary", None), mt):
            warm = getattr(service, "warm_up", None)
            if callable(warm) and getattr(service, "name", "") == "local":
                try:
                    warm()
                except Exception as exc:  # the first request reports the real error
                    logger.warning("Could not preload %s model: %s", type(service).__name__, exc)
    logger.info("Live pipeline: ASR=%s/%s MT=%s/%s", os.getenv("ASR_PROVIDER"), os.getenv("ASR_FALLBACK", "none"),
                os.getenv("MT_PROVIDER"), os.getenv("MT_FALLBACK", "none"))
    return SpeechRecognizer(asr), TextTranslator(mt)
