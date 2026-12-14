"""Offline translation with Helsinki-NLP OPUS-MT models on CTranslate2.

CTranslate2 is already installed for the T04 local Whisper fallback; only
``sentencepiece`` is added. The models are prepared once with
``scripts/mt/prepare_local_models.py`` into ``model_cache/mt/`` (git-ignored).

Measured on an Apple M5 MacBook Air (6 Dec 2026, int8, CPU): model load
~0.1 s, a 20 s chunk (~5 sentences) ~0.2 s.

Environment:
    MT_LOCAL_MODEL_DIR   folder holding the converted models (default: <repo>/model_cache/mt)
    MT_LOCAL_DEVICE      cpu (default) | auto
    MT_LOCAL_BEAM_SIZE   default 4
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Optional

from .base import MTErrorCode, TranslationError, TranslationResult, Translator, split_sentences

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_MODEL_DIR = REPO_ROOT / "model_cache" / "mt"

#: (source, target) -> folder name. Must match scripts/mt/prepare_local_models.py.
LOCAL_MODELS = {
    ("en", "tr"): "opus-mt-tc-big-en-tr",
    ("tr", "en"): "opus-mt-tc-big-tr-en",
}

_PREPARE_HINT = (
    "Prepare the offline translation models once: "
    "pip install -r backend/requirements-mt-convert.txt && python scripts/mt/prepare_local_models.py"
)


class LocalTranslator(Translator):
    name = "local"

    def __init__(self, model_dir: Optional[str | os.PathLike[str]] = None, device: Optional[str] = None,
                 beam_size: Optional[int] = None) -> None:
        self.model_dir = Path(model_dir or os.getenv("MT_LOCAL_MODEL_DIR") or DEFAULT_MODEL_DIR)
        self.device = device or os.getenv("MT_LOCAL_DEVICE", "cpu")
        self.beam_size = int(beam_size or os.getenv("MT_LOCAL_BEAM_SIZE", "4"))
        self.model = "opus-mt-tc-big"
        self._loaded: dict[tuple[str, str], tuple[Any, Any, Any]] = {}
        self._lock = threading.Lock()

    def _get(self, src: str, tgt: str) -> tuple[Any, Any, Any]:
        with self._lock:
            if (src, tgt) in self._loaded:
                return self._loaded[(src, tgt)]
            if (src, tgt) not in LOCAL_MODELS:  # e.g. Persian: no offline model
                raise TranslationError(MTErrorCode.UNSUPPORTED_LANGUAGE_PAIR,
                                       f"No offline model for {src} -> {tgt}; it needs the Groq translator.",
                                       provider=self.name)
            path = self.model_dir / LOCAL_MODELS[(src, tgt)]
            if not (path / "model.bin").is_file():
                raise TranslationError(MTErrorCode.MT_UNAVAILABLE,
                                       f"Offline model not found in {path}. {_PREPARE_HINT}", provider=self.name)
            try:
                import ctranslate2
                import sentencepiece
            except ImportError as exc:
                raise TranslationError(MTErrorCode.MT_UNAVAILABLE,
                                       f"Package '{exc.name}' is missing: pip install -r backend/requirements-mt.txt",
                                       provider=self.name) from exc
            try:
                translator = ctranslate2.Translator(str(path), device=self.device, compute_type="int8")
                source = sentencepiece.SentencePieceProcessor(model_file=str(path / "source.spm"))
                target = sentencepiece.SentencePieceProcessor(model_file=str(path / "target.spm"))
            except Exception as exc:  # corrupt or incompatible files
                raise TranslationError(MTErrorCode.MT_UNAVAILABLE,
                                       f"Could not load the offline model in {path}: {type(exc).__name__}",
                                       provider=self.name) from exc
            self._loaded[(src, tgt)] = (translator, source, target)
            return self._loaded[(src, tgt)]

    def warm_up(self) -> None:
        for pair in LOCAL_MODELS:
            self._get(*pair)

    def _translate(self, text: str, source_language: str, target_language: str,
                   context: Optional[str]) -> TranslationResult:
        translator, source, target = self._get(source_language, target_language)
        sentences = split_sentences(text)
        try:
            batch = [source.encode(s, out_type=str) + ["</s>"] for s in sentences]
            out = translator.translate_batch(batch, beam_size=self.beam_size, max_decoding_length=256)
            parts = [target.decode(r.hypotheses[0]).strip() for r in out]
        except Exception as exc:
            raise TranslationError(MTErrorCode.MT_FAILED, f"Offline translation failed: {type(exc).__name__}",
                                   provider=self.name) from exc
        translated = " ".join(p for p in parts if p)
        return TranslationResult(text=translated, source_language=source_language, target_language=target_language,
                                 provider=self.name, model=LOCAL_MODELS[(source_language, target_language)],
                                 extra={"sentences": len(sentences)})
