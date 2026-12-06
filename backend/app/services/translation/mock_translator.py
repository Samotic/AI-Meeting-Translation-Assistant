"""Labelled fake translation: no network, no model. For tests and UI work."""

from __future__ import annotations

from typing import Optional

from .base import TranslationResult, Translator


class MockTranslator(Translator):
    name = "mock"
    model = "mock"

    def _translate(self, text: str, source_language: str, target_language: str,
                   context: Optional[str]) -> TranslationResult:
        label = "[MOCK TR]" if target_language == "tr" else "[MOCK EN]"
        return TranslationResult(text=f"{label} {text}", source_language=source_language,
                                 target_language=target_language, provider=self.name, model=self.model)
