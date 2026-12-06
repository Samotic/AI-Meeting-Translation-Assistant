"""Try one summarizer, then another when the first cannot answer.

The fallback is used for failures that say nothing about the transcript
(no key, rate limit, timeout, provider down). An empty transcript is never
passed on: it fails the same way everywhere. The result names the provider
that actually wrote the summary.

Added by the integration branch.
"""

from __future__ import annotations

import logging

from .base import SummaryError, SummaryErrorCode, SummaryResult, Summarizer

logger = logging.getLogger(__name__)


class FallbackSummarizer(Summarizer):
    def __init__(self, primary: Summarizer, fallback: Summarizer) -> None:
        self.primary, self.fallback = primary, fallback
        self.name = f"{primary.name}+{fallback.name}"
        self.model = primary.model

    def _summarize_lines(self, lines: list[str]) -> SummaryResult:
        try:
            return self.primary._summarize_lines(lines)
        except SummaryError as err:
            if err.code == SummaryErrorCode.EMPTY_TRANSCRIPT:
                raise
            logger.warning("Summary: %s failed (%s), using %s", self.primary.name, err.code.value, self.fallback.name)
            return self.fallback._summarize_lines(lines)
