"""Automatic fallback: try the primary provider (Groq); if it fails for a
reason that has nothing to do with the audio (quota, timeout, network,
API key), transcribe the same audio with the fallback provider (local).

Problems with the audio itself (EMPTY_AUDIO, INVALID_AUDIO, NO_SPEECH) and
rejected requests (ASR_FAILED) are not retried with another provider.

Owner: T04. Ask T04 before editing.
"""

from __future__ import annotations

import logging
from typing import Callable, Optional

from .base import ASRAdapter, ASRError, ASRResult, ErrorCode, FALLBACK_CODES
from .preprocess import PreparedAudio

logger = logging.getLogger(__name__)


class FallbackAdapter(ASRAdapter):
    def __init__(
        self,
        primary: ASRAdapter,
        fallback_factory: Callable[[], ASRAdapter],
        fallback_name: str = "fallback",
    ) -> None:
        self.primary = primary
        self.fallback_name = fallback_name
        self._fallback_factory = fallback_factory
        self._fallback: Optional[ASRAdapter] = None
        self.name = primary.name
        self.model = primary.model

    @property
    def fallback(self) -> ASRAdapter:
        if self._fallback is None:  # created lazily: no local model load unless needed
            self._fallback = self._fallback_factory()
        return self._fallback

    def _transcribe_prepared(
        self,
        prepared: PreparedAudio,
        *,
        language: str,
        offset_ms: int,
        prompt: Optional[str],
    ) -> ASRResult:
        try:
            return self.primary._transcribe_prepared(
                prepared, language=language, offset_ms=offset_ms, prompt=prompt
            )
        except ASRError as primary_error:
            if primary_error.code not in FALLBACK_CODES:
                raise
            logger.warning(
                "Primary ASR provider '%s' failed with %s; using fallback.",
                self.primary.name,
                primary_error.code.value,
            )
            try:
                fallback = self.fallback
                result = fallback._transcribe_prepared(
                    prepared, language=language, offset_ms=offset_ms, prompt=prompt
                )
            except ASRError as fallback_error:
                if fallback_error.code == ErrorCode.NO_SPEECH:
                    raise
                raise ASRError(
                    primary_error.code,
                    f"{primary_error.message} | fallback '{fallback_error.provider or 'local'}' "
                    f"also failed: {fallback_error.code.value}: {fallback_error.message}",
                    provider=self.primary.name,
                    retry_after_s=primary_error.retry_after_s,
                ) from fallback_error
            result.fallback_from = self.primary.name
            result.fallback_reason = primary_error.code.value
            return result
