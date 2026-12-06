"""T05 machine translation (MT) service: English <-> Turkish.

Quick use:

    from app.services.translation import get_translator, TranslationError

    mt = get_translator()                  # reads MT_PROVIDER / MT_FALLBACK
    try:
        result = mt.translate("Good morning, everyone.", "en", "tr", context=previous_text)
        print(result.text)                 # "Herkese günaydın."
    except TranslationError as err:
        print(err.code.value, err.message)

In FastAPI use ``await mt.atranslate(...)``. Guide: docs/mt/integration.md

Environment variables (this module does NOT read .env itself):

    MT_PROVIDER    groq | local | mock          (default: groq)
    MT_FALLBACK    none | local | mock          (default: none)
    GROQ_API_KEY   required for groq
    MT_GROQ_MODEL  default openai/gpt-oss-120b
    MT_LOCAL_MODEL_DIR  default <repo>/model_cache/mt

A provider may be written as "name:model", e.g. "groq:llama-3.3-70b-versatile".

Owner: T05 (AI Machine Translation & Language Processing).
"""

from __future__ import annotations

import os
from typing import Optional

from .base import (
    FALLBACK_CODES,
    LANGUAGE_NAMES,
    MTErrorCode,
    SUPPORTED_PAIRS,
    TranslationError,
    TranslationResult,
    Translator,
    split_sentences,
)

__all__ = [
    "FALLBACK_CODES",
    "LANGUAGE_NAMES",
    "MTErrorCode",
    "PROVIDERS",
    "SUPPORTED_PAIRS",
    "TranslationError",
    "TranslationResult",
    "Translator",
    "create_translator",
    "get_translator",
    "split_sentences",
]

PROVIDERS = ("groq", "local", "mock")


def create_translator(spec: str) -> Translator:
    """Create one translator from "groq", "local", "mock" or "name:model"."""
    name, _, model = spec.strip().lower().partition(":")
    if name == "groq":
        from .groq_translator import GroqTranslator

        return GroqTranslator(model=model or None)
    if name == "local":
        from .local_translator import LocalTranslator

        return LocalTranslator()
    if name == "mock":
        from .mock_translator import MockTranslator

        return MockTranslator()
    raise ValueError(f"Unknown MT provider '{spec}'. Use one of: {', '.join(PROVIDERS)}")


def get_translator(provider: Optional[str] = None, fallback: Optional[str] = None) -> Translator:
    """Return the configured translator, wrapped with automatic fallback if set."""
    provider = (provider or os.getenv("MT_PROVIDER") or "groq").strip()
    fallback = (fallback or os.getenv("MT_FALLBACK") or "none").strip().lower()
    primary = create_translator(provider)
    if fallback in ("", "none") or fallback == primary.name:
        return primary
    from .fallback import FallbackTranslator

    return FallbackTranslator(primary, lambda: create_translator(fallback))
