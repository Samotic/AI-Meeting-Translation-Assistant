"""Automatic fallback: if the primary translator fails for a reason that has
nothing to do with the text (quota, timeout, network, API key), translate
the same text with the fallback provider (local). Same rules as T04's ASR
FallbackAdapter."""

from __future__ import annotations

import logging
from typing import Callable, Optional

from .base import FALLBACK_CODES, TranslationError, TranslationResult, Translator

logger = logging.getLogger(__name__)


class FallbackTranslator(Translator):
    def __init__(self, primary: Translator, fallback_factory: Callable[[], Translator]) -> None:
        self.primary = primary
        self._fallback_factory = fallback_factory
        self._fallback: Optional[Translator] = None
        self.name = primary.name
        self.model = primary.model

    @property
    def fallback(self) -> Translator:
        if self._fallback is None:  # created lazily: no model load unless needed
            self._fallback = self._fallback_factory()
        return self._fallback

    def warm_up(self) -> None:
        self.primary.warm_up()

    def _translate(self, text: str, source_language: str, target_language: str,
                   context: Optional[str]) -> TranslationResult:
        try:
            return self.primary._translate(text, source_language, target_language, context)
        except TranslationError as primary_error:
            if primary_error.code not in FALLBACK_CODES:
                raise
            logger.warning("Primary translator '%s' failed with %s; using fallback.",
                           self.primary.name, primary_error.code.value)
            try:
                result = self.fallback._translate(text, source_language, target_language, context)
            except TranslationError as fallback_error:
                raise TranslationError(
                    primary_error.code,
                    f"{primary_error.message} | fallback '{fallback_error.provider}' also failed: "
                    f"{fallback_error.code.value}: {fallback_error.message}",
                    provider=self.primary.name, retry_after_s=primary_error.retry_after_s,
                ) from fallback_error
            result.fallback_from = self.primary.name
            result.fallback_reason = primary_error.code.value
            return result
