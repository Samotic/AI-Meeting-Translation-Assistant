"""A small chat interface for the intelligence features.

It reuses the end-of-meeting summarizer's providers instead of adding new
ones: the same Groq client, key and per-minute token pacer
(summary/groq_summarizer.py), and the same offline Qwen model
(summary/local_summarizer.py). With SUMMARY_FALLBACK=local, a Groq failure
that says nothing about the request (no key, rate limit, timeout, outage)
is answered by the offline model, and the reply names the provider that
answered. The API key never leaves the server.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

#: Errors that a second provider may fix.
FALLBACK_CODES = {"AI_RATE_LIMITED", "AI_TIMEOUT", "AI_UNAVAILABLE", "AI_AUTH_FAILED"}

_FROM_SUMMARY = {
    "SUMMARY_RATE_LIMITED": "AI_RATE_LIMITED",
    "SUMMARY_TIMEOUT": "AI_TIMEOUT",
    "SUMMARY_UNAVAILABLE": "AI_UNAVAILABLE",
    "SUMMARY_AUTH_FAILED": "AI_AUTH_FAILED",
}


class LLMError(Exception):
    def __init__(self, code: str, message: str, retry_after_s: float | None = None):
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.retry_after_s = code, message, retry_after_s


@dataclass
class ChatReply:
    text: str
    provider: str
    model: str


class ChatModel:
    name = "base"
    model = ""
    #: Transcript characters one request should carry.
    budget_chars = 6_000

    def complete(self, system: str, user: str, max_tokens: int = 1_200, json_mode: bool = False) -> ChatReply:
        raise NotImplementedError


class GroqChat(ChatModel):
    name = "groq"
    budget_chars = 12_000

    def __init__(self, summarizer):
        self.summarizer = summarizer  # a GroqSummarizer: client, pacer and error mapping
        self.model = summarizer.model

    def complete(self, system, user, max_tokens=1_200, json_mode=False):
        from app.services.summary import SummaryError
        from app.services.summary.groq_summarizer import estimate_tokens

        s = self.summarizer
        try:
            client = s._get_client()
        except SummaryError as err:
            raise _llm_error(err) from err
        s.pacer.wait_for(estimate_tokens(system + user, max_tokens))
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.1,
            "max_completion_tokens": max_tokens,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if self.model.startswith("openai/gpt-oss"):
            kwargs["reasoning_effort"] = "low"
            kwargs["include_reasoning"] = False
        try:
            resp = client.chat.completions.create(**kwargs)
        except Exception as exc:
            raise _llm_error(s._map_exception(exc)) from exc
        used = getattr(getattr(resp, "usage", None), "total_tokens", None) or estimate_tokens(user, max_tokens)
        s.pacer.record(int(used))
        try:
            text = (resp.choices[0].message.content or "").strip()
        except (AttributeError, IndexError):
            text = ""
        if not text:
            raise LLMError("AI_FAILED", "The model returned an empty answer.")
        return ChatReply(text, self.name, self.model)


class LocalChat(ChatModel):
    """The offline Qwen2.5-1.5B model. Small: its answers are shorter and less
    reliable, which is why every answer is checked against the transcript."""

    name = "local"
    budget_chars = 5_000

    def __init__(self, summarizer):
        self.summarizer = summarizer  # a LocalSummarizer: model files, loader and lock
        self.model = summarizer.model

    def complete(self, system, user, max_tokens=900, json_mode=False):
        from app.services.summary import SummaryError
        from app.services.summary.local_summarizer import END_TOKENS, chat_prompt

        s = self.summarizer
        if json_mode:
            system += " Reply with one JSON object and nothing else."
        with s._lock:
            try:
                s._load()
            except SummaryError as err:
                raise _llm_error(err) from err
            encoded = s._tokenizer.encode(chat_prompt(system, user))
            try:
                out = s._generator.generate_batch(
                    [encoded.tokens], max_length=max_tokens, sampling_topk=1, repetition_penalty=1.05,
                    include_prompt_in_result=False, end_token=END_TOKENS)
            except Exception as exc:
                log.warning("Offline chat failed: %s", type(exc).__name__)
                raise LLMError("AI_FAILED", "The offline model failed.") from exc
            text = s._tokenizer.decode(out[0].sequences_ids[0], skip_special_tokens=True).strip()
        if not text:
            raise LLMError("AI_FAILED", "The model returned an empty answer.")
        return ChatReply(text, self.name, self.model)


class FallbackChat(ChatModel):
    def __init__(self, primary: ChatModel, fallback: ChatModel):
        self.primary, self.fallback = primary, fallback
        self.name = f"{primary.name}+{fallback.name}"
        self.model = primary.model
        self.budget_chars = primary.budget_chars

    def complete(self, system, user, max_tokens=1_200, json_mode=False):
        try:
            return self.primary.complete(system, user, max_tokens, json_mode)
        except LLMError as err:
            if err.code not in FALLBACK_CODES:
                raise
            log.warning("Chat: %s failed (%s), using %s", self.primary.name, err.code, self.fallback.name)
            return self.fallback.complete(system, user, max_tokens, json_mode)


def providers_of(chat: ChatModel | None) -> set[str]:
    if chat is None:
        return set()
    if isinstance(chat, FallbackChat):
        return providers_of(chat.primary) | providers_of(chat.fallback)
    return {chat.name}


def build_chat_model(summarizer) -> ChatModel | None:
    """The chat model matching the configured summarizer (None for the mock)."""
    from app.services.summary.fallback_summarizer import FallbackSummarizer
    from app.services.summary.groq_summarizer import GroqSummarizer
    from app.services.summary.local_summarizer import LocalSummarizer

    if isinstance(summarizer, FallbackSummarizer):
        primary, fallback = build_chat_model(summarizer.primary), build_chat_model(summarizer.fallback)
        if primary and fallback:
            return FallbackChat(primary, fallback)
        return primary or fallback
    if isinstance(summarizer, GroqSummarizer):
        return GroqChat(summarizer)
    if isinstance(summarizer, LocalSummarizer):
        return LocalChat(summarizer) if summarizer.available() else None
    return None


def _llm_error(err) -> LLMError:
    code = _FROM_SUMMARY.get(getattr(err.code, "value", str(err.code)), "AI_FAILED")
    return LLMError(code, err.message, getattr(err, "retry_after_s", None))


_FENCE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```\s*$", re.S)


def parse_json_object(text: str) -> dict:
    """The JSON object in a model reply (tolerates code fences and stray text)."""
    text = text.strip()
    m = _FENCE.match(text)
    if m:
        text = m.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in the reply")
    value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("the reply is not a JSON object")
    return value
