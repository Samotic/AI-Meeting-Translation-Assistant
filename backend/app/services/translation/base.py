"""Core types for the T05 machine translation (MT) service.

* ``Translator.translate(text, source_language, target_language)``
* ``TranslationResult``: what a successful call returns
* ``TranslationError`` / ``MTErrorCode``: what a failed call raises

A call either returns a non-empty translation or raises ``TranslationError``.
It never returns an empty "success", mirroring the T04 ASR contract.
"""

from __future__ import annotations

import asyncio
import re
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Optional

#: Language pairs the project supports. English <-> Turkish everywhere;
#: English <-> Persian only with a chat-model provider (Groq): there is no
#: offline Persian model, so the local translator rejects the pair.
SUPPORTED_PAIRS = frozenset({("en", "tr"), ("tr", "en"), ("en", "fa"), ("fa", "en")})

LANGUAGE_NAMES = {"en": "English", "tr": "Turkish", "fa": "Persian (Farsi)"}

#: Longest input accepted in one call (a 20 s chunk is ~400 characters).
MAX_INPUT_CHARS = 5_000


class MTErrorCode(str, Enum):
    """Error codes for translation failures."""

    EMPTY_TEXT = "EMPTY_TEXT"                      # nothing to translate
    TEXT_TOO_LONG = "TEXT_TOO_LONG"                # above MAX_INPUT_CHARS
    UNSUPPORTED_LANGUAGE_PAIR = "UNSUPPORTED_LANGUAGE_PAIR"
    MT_FAILED = "MT_FAILED"                        # provider answered nonsense or rejected it
    MT_TIMEOUT = "MT_TIMEOUT"                      # provider did not answer in time
    MT_RATE_LIMITED = "MT_RATE_LIMITED"            # provider quota hit (HTTP 429)
    MT_AUTH_FAILED = "MT_AUTH_FAILED"              # API key missing or rejected
    MT_UNAVAILABLE = "MT_UNAVAILABLE"              # network down, 5xx, model not installed


#: Failures that say nothing about the text: another provider may succeed.
FALLBACK_CODES = frozenset(
    {MTErrorCode.MT_RATE_LIMITED, MTErrorCode.MT_TIMEOUT, MTErrorCode.MT_UNAVAILABLE, MTErrorCode.MT_AUTH_FAILED}
)


class TranslationError(Exception):
    """Raised by every translator on failure. Never contains the API key."""

    def __init__(self, code: MTErrorCode, message: str, *, provider: Optional[str] = None,
                 retry_after_s: Optional[float] = None) -> None:
        self.code = MTErrorCode(code)
        self.message = message
        self.provider = provider
        self.retry_after_s = retry_after_s
        super().__init__(f"{self.code.value}: {message}")


@dataclass
class TranslationResult:
    """Successful translation of one piece of text."""

    text: str
    source_language: str
    target_language: str
    provider: str            # "groq", "local" or "mock"
    model: str
    processing_ms: int = 0
    fallback_from: Optional[str] = None
    fallback_reason: Optional[str] = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# Sentence end (. ! ? …), optional closing quote/bracket, whitespace, then a
# capital letter, digit or opening quote. Keeps "3.5" and "e.g. for" together.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?…])[\"')\]]*\s+(?=[\"'(\[]?[A-ZÇĞİÖŞÜ0-9])")


def split_sentences(text: str) -> list[str]:
    """Split text into sentences. Translation models drop sentences when given
    several at once, so the local translator works sentence by sentence."""
    return [s.strip() for s in _SENTENCE_BREAK.split(" ".join(text.split())) if s.strip()]


def check_request(text: str, source_language: str, target_language: str, provider: str) -> tuple[str, str, str]:
    """Normalise and validate a request; raise TranslationError if invalid."""
    src = (source_language or "").strip().lower()
    tgt = (target_language or "").strip().lower()
    if (src, tgt) not in SUPPORTED_PAIRS:
        raise TranslationError(MTErrorCode.UNSUPPORTED_LANGUAGE_PAIR,
                               f"Unsupported language pair {src!r} -> {tgt!r}. Supported: en<->tr, en<->fa.",
                               provider=provider)
    clean = " ".join((text or "").split())
    if not clean:
        raise TranslationError(MTErrorCode.EMPTY_TEXT, "There is no text to translate.", provider=provider)
    if len(clean) > MAX_INPUT_CHARS:
        raise TranslationError(MTErrorCode.TEXT_TOO_LONG,
                               f"Text is longer than {MAX_INPUT_CHARS} characters.", provider=provider)
    return clean, src, tgt


class Translator(ABC):
    """Interface every translation provider implements."""

    name: str = "base"
    model: str = ""

    def translate(self, text: str, source_language: str = "en", target_language: str = "tr",
                  context: Optional[str] = None) -> TranslationResult:
        """Translate text (blocking).

        Args:
            text: the recognised speech of one chunk.
            source_language / target_language: "en" or "tr".
            context: optional previous text of the same meeting. Providers that
                can use it (Groq) keep names and terms consistent; it is never
                translated or returned.

        Raises:
            TranslationError: on any failure (see ``MTErrorCode``).
        """
        clean, src, tgt = check_request(text, source_language, target_language, self.name)
        started = time.perf_counter()
        result = self._translate(clean, src, tgt, context)
        if not result.text.strip():
            raise TranslationError(MTErrorCode.MT_FAILED, "The translation was empty.", provider=self.name)
        result.processing_ms = int(round((time.perf_counter() - started) * 1000))
        return result

    async def atranslate(self, text: str, source_language: str = "en", target_language: str = "tr",
                         context: Optional[str] = None) -> TranslationResult:
        """Async wrapper for FastAPI: runs ``translate`` in a worker thread."""
        return await asyncio.to_thread(self.translate, text, source_language, target_language, context)

    def warm_up(self) -> None:
        """Load models ahead of the first request (no-op by default)."""

    @abstractmethod
    def _translate(self, text: str, source_language: str, target_language: str,
                   context: Optional[str]) -> TranslationResult:
        """Provider-specific work on validated input."""
