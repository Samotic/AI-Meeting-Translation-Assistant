"""Local faster-whisper adapter (offline fallback).

Runs Whisper on the CPU of the machine that hosts the backend, so it works
without internet or an API key. The model is downloaded from Hugging Face on
first use (base.en is about 145 MB) and then cached; it is loaded once per
process and shared between requests.

Owner: T04. Ask T04 before editing.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any, Optional

from .base import ASRAdapter, ASRError, ASRResult, ErrorCode, build_result, is_probable_hallucination
from .preprocess import PreparedAudio
from .segmenting import split_sentences

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "base.en"

_MODELS: dict[tuple[str, str, str], Any] = {}
_LOAD_LOCK = threading.Lock()
_RUN_LOCK = threading.Lock()  # one CPU transcription at a time per process


def _load_model(model: str, device: str, compute_type: str) -> Any:
    key = (model, device, compute_type)
    with _LOAD_LOCK:
        if key not in _MODELS:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise ASRError(
                    ErrorCode.ASR_UNAVAILABLE,
                    "faster-whisper is not installed (pip install -r backend/requirements-asr.txt).",
                    provider="local",
                ) from exc
            logger.info("Loading local Whisper model %s (%s, %s)", model, device, compute_type)
            try:
                _MODELS[key] = WhisperModel(
                    model,
                    device=device,
                    compute_type=compute_type,
                    download_root=os.getenv("ASR_LOCAL_MODEL_DIR") or None,
                )
            except Exception as exc:
                raise ASRError(
                    ErrorCode.ASR_UNAVAILABLE,
                    f"Could not load local model '{model}' ({type(exc).__name__}: {exc}). "
                    "The first run needs internet to download it.",
                    provider="local",
                ) from exc
        return _MODELS[key]


class LocalWhisperAdapter(ASRAdapter):
    name = "local"

    def __init__(
        self,
        model: Optional[str] = None,
        device: Optional[str] = None,
        compute_type: Optional[str] = None,
        beam_size: int = 5,
    ) -> None:
        self.model = model or os.getenv("ASR_LOCAL_MODEL", DEFAULT_MODEL)
        self.device = device or os.getenv("ASR_LOCAL_DEVICE", "cpu")
        self.compute_type = compute_type or os.getenv("ASR_LOCAL_COMPUTE_TYPE", "int8")
        self.beam_size = beam_size

    def warm_up(self) -> None:
        """Load the model now (e.g. at server start) instead of on the first request."""
        _load_model(self.model, self.device, self.compute_type)

    def _transcribe_prepared(
        self,
        prepared: PreparedAudio,
        *,
        language: str,
        offset_ms: int,
        prompt: Optional[str],
    ) -> ASRResult:
        # ".en" models only know English. For another language use the
        # multilingual model of the same size (base.en -> base), which is a
        # separate download on first use.
        model_name = self.model
        if model_name.endswith(".en") and language != "en":
            model_name = model_name[: -len(".en")]
        whisper = _load_model(model_name, self.device, self.compute_type)
        lang = language
        dropped = 0
        raw: list[tuple[float, float, str]] = []
        try:
            with _RUN_LOCK:
                segments, _info = whisper.transcribe(
                    prepared.samples,
                    language=lang,
                    initial_prompt=(prompt.strip()[-600:] if prompt and prompt.strip() else None),
                    beam_size=self.beam_size,
                    vad_filter=True,  # Silero VAD (bundled, offline) skips non-speech
                )
                for seg in segments:  # generator: decoding happens here
                    if is_probable_hallucination(
                        getattr(seg, "no_speech_prob", None), getattr(seg, "avg_logprob", None)
                    ):
                        dropped += 1
                        continue
                    # One segment per sentence, like Groq. Not via word
                    # timestamps: in 20 s chunks they made faster-whisper
                    # re-decode chunk ends (slower, many repeated words).
                    raw.extend(split_sentences(seg.start, seg.end, seg.text))
        except ASRError:
            raise
        except Exception as exc:
            raise ASRError(
                ErrorCode.ASR_FAILED,
                f"Local transcription failed ({type(exc).__name__}: {exc})",
                provider=self.name,
            ) from exc

        result = build_result(
            raw_segments=raw,
            prepared=prepared,
            language=lang,
            offset_ms=offset_ms,
            provider=self.name,
            model=model_name,
        )
        result.extra.update({"timestamp_source": "segments_split", "dropped_segments": dropped})
        return result
