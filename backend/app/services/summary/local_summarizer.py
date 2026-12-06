"""Offline meeting summary: Qwen2.5-1.5B-Instruct (Apache-2.0) on CTranslate2.

Used when no GROQ_API_KEY is set, or as the fallback when Groq fails. The
model runs on this computer: the transcript is not sent anywhere. It uses the
same instructions as the Groq summarizer (use only what the transcript says,
"None stated." when there is nothing), but it is a much smaller model, so the
summary is shorter and less precise. It is labelled with its provider and
model wherever it is shown.

One-time setup: scripts/summary/prepare_local_model.py (~1.6 GB, git-ignored).

Environment:
    SUMMARY_LOCAL_MODEL_DIR   default <repo>/model_cache/summary/qwen2.5-1.5b-instruct
    SUMMARY_LOCAL_THREADS     CPU threads (default 0 = automatic)

Added by the integration branch (T05/integration); uses T04's prompts.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Any, Optional

from .base import SummaryError, SummaryErrorCode, SummaryResult, Summarizer
from .groq_summarizer import FORMAT, MERGE, NOTES, SYSTEM, clean_markdown, span_of, split_parts

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_MODEL_DIR = REPO_ROOT / "model_cache" / "summary" / "qwen2.5-1.5b-instruct"
MODEL_NAME = "Qwen2.5-1.5B-Instruct (int8)"
# A small model keeps instructions better with shorter input.
PART_CHARS = 6_000
FINAL_MAX_TOKENS = 900
NOTES_MAX_TOKENS = 500
END_TOKENS = ["<|im_end|>", "<|endoftext|>"]


def chat_prompt(system: str, user: str) -> str:
    """Qwen2.5 chat format (ChatML)."""
    return (f"<|im_start|>system\n{system}<|im_end|>\n"
            f"<|im_start|>user\n{user}<|im_end|>\n"
            "<|im_start|>assistant\n")


class LocalSummarizer(Summarizer):
    name = "local"
    model = MODEL_NAME

    def __init__(self, model_dir: Optional[Path] = None, threads: Optional[int] = None) -> None:
        self.model_dir = Path(model_dir or os.getenv("SUMMARY_LOCAL_MODEL_DIR") or DEFAULT_MODEL_DIR)
        self.threads = int(threads if threads is not None else os.getenv("SUMMARY_LOCAL_THREADS", "0"))
        self._generator: Any = None
        self._tokenizer: Any = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        return (self.model_dir / "model.bin").is_file() and (self.model_dir / "tokenizer.json").is_file()

    def warm_up(self) -> None:
        self._load()

    def _load(self) -> None:
        if self._generator is not None:
            return
        if not self.available():
            raise SummaryError(SummaryErrorCode.SUMMARY_UNAVAILABLE,
                               "The offline summary model is not installed "
                               "(run scripts/summary/prepare_local_model.py).", provider=self.name)
        try:
            import ctranslate2
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise SummaryError(SummaryErrorCode.SUMMARY_UNAVAILABLE,
                               f"Missing package for the offline summary: {exc.name}.", provider=self.name) from exc
        self._tokenizer = Tokenizer.from_file(str(self.model_dir / "tokenizer.json"))
        self._generator = ctranslate2.Generator(str(self.model_dir), device="cpu", compute_type="int8",
                                                intra_threads=self.threads)
        logger.info("Offline summary model loaded from %s", self.model_dir)

    def _summarize_lines(self, lines: list[str]) -> SummaryResult:
        with self._lock:  # one generation at a time; the model uses every core
            self._load()
            result = SummaryResult(markdown="", provider=self.name, model=self.model)
            parts = split_parts(lines, PART_CHARS)
            result.parts = len(parts)
            if len(parts) == 1:
                text = self._ask(FORMAT + "\nTranscript:\n" + "\n".join(lines), FINAL_MAX_TOKENS, result)
            else:
                notes = []
                for part in parts:
                    prompt = NOTES.format(span=span_of(part)) + "\n\nTranscript part:\n" + "\n".join(part)
                    notes.append(f"Notes for {span_of(part)}:\n" + self._ask(prompt, NOTES_MAX_TOKENS, result))
                text = self._ask(MERGE + FORMAT + "\n\n" + "\n\n".join(notes), FINAL_MAX_TOKENS, result)
            result.markdown = clean_markdown(text)
            return result

    def _ask(self, user: str, max_out: int, result: SummaryResult) -> str:
        encoded = self._tokenizer.encode(chat_prompt(SYSTEM, user))
        ids, tokens = encoded.ids, encoded.tokens
        try:
            out = self._generator.generate_batch(
                [tokens], max_length=max_out, sampling_topk=1, repetition_penalty=1.05,
                include_prompt_in_result=False, end_token=END_TOKENS)
        except Exception as exc:
            logger.warning("Offline summary failed: %s", type(exc).__name__)
            raise SummaryError(SummaryErrorCode.SUMMARY_FAILED, "The offline summary model failed.",
                               provider=self.name) from exc
        out_ids = out[0].sequences_ids[0]
        result.requests += 1
        result.tokens += len(ids) + len(out_ids)
        text = self._tokenizer.decode(out_ids, skip_special_tokens=True).strip()
        if not text:
            raise SummaryError(SummaryErrorCode.SUMMARY_FAILED, "The model returned an empty answer.", provider=self.name)
        return text
