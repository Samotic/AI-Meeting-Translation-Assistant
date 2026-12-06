"""Mock adapter: fixed text, no network, no model, no API key.

Use it for tests and for building/integrating other parts (frontend, API,
translation, database) without a Groq key or model download:

    ASR_PROVIDER=mock

It still decodes and validates the audio, so EMPTY_AUDIO / INVALID_AUDIO /
NO_SPEECH behave exactly like the real providers. The text is split evenly
over the chunk's duration so timestamps look realistic.

Owner: T04. Ask T04 before editing.
"""

from __future__ import annotations

import os
import re
from typing import Optional

from .base import ASRAdapter, ASRResult, build_result
from .preprocess import PreparedAudio

DEFAULT_TEXT = "This is a mock transcript. Real speech recognition is turned off."


class MockAdapter(ASRAdapter):
    name = "mock"
    model = "mock"

    def __init__(self, text: Optional[str] = None) -> None:
        self.text = text or os.getenv("ASR_MOCK_TEXT", DEFAULT_TEXT)

    def _transcribe_prepared(
        self,
        prepared: PreparedAudio,
        *,
        language: str,
        offset_ms: int,
        prompt: Optional[str],
    ) -> ASRResult:
        sentences = [s for s in re.split(r"(?<=[.?!])\s+", self.text.strip()) if s] or [self.text]
        duration_s = prepared.duration_ms / 1000.0
        step = duration_s / len(sentences)
        raw = [(i * step, (i + 1) * step, s) for i, s in enumerate(sentences)]
        result = build_result(
            raw_segments=raw,
            prepared=prepared,
            language=language,
            offset_ms=offset_ms,
            provider=self.name,
            model=self.model,
        )
        result.extra["timestamp_source"] = "mock"
        return result
