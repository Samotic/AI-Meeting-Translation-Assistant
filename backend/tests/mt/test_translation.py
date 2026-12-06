"""Offline tests for the T05 translation service (no key, no network)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services.translation import (
    MTErrorCode,
    TranslationError,
    TranslationResult,
    Translator,
    create_translator,
    get_translator,
    split_sentences,
)
from app.services.translation.fallback import FallbackTranslator
from app.services.translation.groq_translator import GroqTranslator, clean_output
from app.services.translation.local_translator import DEFAULT_MODEL_DIR, LOCAL_MODELS, LocalTranslator


# ---------------------------------------------------------------- helpers
class Fixed(Translator):
    def __init__(self, name="fake", text="çeviri", error=None):
        self.name, self.model, self.text, self.error, self.calls = name, name, text, error, 0

    def _translate(self, text, source_language, target_language, context):
        self.calls += 1
        if self.error:
            raise TranslationError(self.error, "boom", provider=self.name)
        return TranslationResult(self.text, source_language, target_language, self.name, self.model)


def fake_groq(content="Herkese günaydın.", error=None):
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        if error:
            raise error
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return client, calls


# ------------------------------------------------------------ base rules
@pytest.mark.parametrize("text,expected", [
    ("Hello. How are you?", ["Hello.", "How are you?"]),
    ("We have 3.5 hours, e.g. for testing! OK.", ["We have 3.5 hours, e.g. for testing!", "OK."]),
    ("Toplantı bitti. Çok teşekkürler.", ["Toplantı bitti.", "Çok teşekkürler."]),
    ("  one   line without end  ", ["one line without end"]),
    ("", []),
])
def test_split_sentences(text, expected):
    assert split_sentences(text) == expected


@pytest.mark.parametrize("src,tgt", [("en", "de"), ("en", "en"), ("fr", "tr")])
def test_unsupported_pair(src, tgt):
    with pytest.raises(TranslationError) as e:
        Fixed().translate("Hello", src, tgt)
    assert e.value.code == MTErrorCode.UNSUPPORTED_LANGUAGE_PAIR


def test_empty_and_too_long_text():
    with pytest.raises(TranslationError) as e:
        Fixed().translate("   ", "en", "tr")
    assert e.value.code == MTErrorCode.EMPTY_TEXT
    with pytest.raises(TranslationError) as e:
        Fixed().translate("a" * 5001, "en", "tr")
    assert e.value.code == MTErrorCode.TEXT_TOO_LONG


def test_empty_answer_is_never_a_success():
    with pytest.raises(TranslationError) as e:
        Fixed(text="  ").translate("Hello", "en", "tr")
    assert e.value.code == MTErrorCode.MT_FAILED


def test_languages_are_normalised_and_time_measured():
    r = Fixed().translate("Hello", " EN ", "Tr")
    assert (r.source_language, r.target_language) == ("en", "tr")
    assert r.processing_ms >= 0


def test_async_wrapper():
    import asyncio

    assert asyncio.run(Fixed().atranslate("Hello", "en", "tr")).text == "çeviri"


# ------------------------------------------------------------------ mock
def test_mock_is_labelled_both_ways():
    mock = create_translator("mock")
    assert mock.translate("Hello", "en", "tr").text == "[MOCK TR] Hello"
    assert mock.translate("Merhaba", "tr", "en").text == "[MOCK EN] Merhaba"


# --------------------------------------------------------------- factory
def test_factory(monkeypatch):
    monkeypatch.delenv("MT_PROVIDER", raising=False)
    monkeypatch.delenv("MT_FALLBACK", raising=False)
    assert isinstance(get_translator(), GroqTranslator)
    assert isinstance(get_translator("groq", "local"), FallbackTranslator)
    assert get_translator("local", "local").name == "local"
    assert create_translator("groq:llama-3.3-70b-versatile").model == "llama-3.3-70b-versatile"
    with pytest.raises(ValueError):
        create_translator("deepl")


# -------------------------------------------------------------- fallback
@pytest.mark.parametrize("code", [MTErrorCode.MT_RATE_LIMITED, MTErrorCode.MT_TIMEOUT,
                                  MTErrorCode.MT_UNAVAILABLE, MTErrorCode.MT_AUTH_FAILED])
def test_fallback_on_provider_problems(code):
    backup = Fixed("local", "yedek")
    r = FallbackTranslator(Fixed("groq", error=code), lambda: backup).translate("Hi", "en", "tr")
    assert (r.text, r.provider, r.fallback_from, r.fallback_reason) == ("yedek", "local", "groq", code.value)


def test_no_fallback_for_bad_answer_and_both_failing():
    backup = Fixed("local")
    with pytest.raises(TranslationError) as e:
        FallbackTranslator(Fixed("groq", error=MTErrorCode.MT_FAILED), lambda: backup).translate("Hi", "en", "tr")
    assert e.value.code == MTErrorCode.MT_FAILED and backup.calls == 0
    with pytest.raises(TranslationError) as e:
        FallbackTranslator(Fixed("groq", error=MTErrorCode.MT_TIMEOUT),
                           lambda: Fixed("local", error=MTErrorCode.MT_UNAVAILABLE)).translate("Hi", "en", "tr")
    assert e.value.code == MTErrorCode.MT_TIMEOUT and "MT_UNAVAILABLE" in e.value.message


# ------------------------------------------------------------------ groq
def test_groq_request_and_answer():
    client, calls = fake_groq('"Herkese günaydın."')
    r = GroqTranslator(client=client, model="openai/gpt-oss-120b").translate(
        "Good morning, everyone.", "en", "tr", context="We talked about the budget.")
    assert r.text == "Herkese günaydın." and r.provider == "groq"
    sent = calls[0]
    assert "from English to Turkish" in sent["messages"][0]["content"]
    assert "do not translate" in sent["messages"][1]["content"] and "budget" in sent["messages"][1]["content"]
    assert sent["reasoning_effort"] == "low" and sent["include_reasoning"] is False


def test_groq_without_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(TranslationError) as e:
        GroqTranslator().translate("Hello", "en", "tr")
    assert e.value.code == MTErrorCode.MT_AUTH_FAILED


def test_groq_errors_are_mapped_and_key_hidden():
    groq = pytest.importorskip("groq")
    import httpx

    req = httpx.Request("POST", "https://api.groq.com/x")
    cases = [
        (groq.RateLimitError("slow down secret-key", response=httpx.Response(429, request=req,
                             headers={"retry-after": "7"}), body=None), MTErrorCode.MT_RATE_LIMITED),
        (groq.APITimeoutError(request=req), MTErrorCode.MT_TIMEOUT),
        (groq.APIConnectionError(request=req), MTErrorCode.MT_UNAVAILABLE),
        (groq.AuthenticationError("bad", response=httpx.Response(401, request=req), body=None), MTErrorCode.MT_AUTH_FAILED),
        (groq.InternalServerError("down", response=httpx.Response(503, request=req), body=None), MTErrorCode.MT_UNAVAILABLE),
        (groq.BadRequestError("bad", response=httpx.Response(400, request=req), body=None), MTErrorCode.MT_FAILED),
    ]
    for exc, code in cases:
        client, _ = fake_groq(error=exc)
        with pytest.raises(TranslationError) as e:
            GroqTranslator(client=client, api_key="secret-key").translate("Hello", "en", "tr")  # pragma: allowlist secret
        assert e.value.code == code
        assert "secret-key" not in e.value.message
    assert cases[0][1] == MTErrorCode.MT_RATE_LIMITED


def test_groq_empty_answer():
    client, _ = fake_groq("   ")
    with pytest.raises(TranslationError) as e:
        GroqTranslator(client=client).translate("Hello", "en", "tr")
    assert e.value.code == MTErrorCode.MT_FAILED


@pytest.mark.parametrize("raw,clean", [("```\nMerhaba\n```", "Merhaba"), ("“Merhaba”", "“Merhaba”"),
                                       ("'Merhaba'", "Merhaba"), ("Merhaba", "Merhaba")])
def test_clean_output(raw, clean):
    assert clean_output(raw) == clean


# ----------------------------------------------------------------- local
def test_local_without_models(tmp_path):
    with pytest.raises(TranslationError) as e:
        LocalTranslator(model_dir=tmp_path).translate("Hello", "en", "tr")
    assert e.value.code == MTErrorCode.MT_UNAVAILABLE
    assert "prepare_local_models.py" in e.value.message


def _models_ready() -> bool:
    return all((Path(DEFAULT_MODEL_DIR) / name / "model.bin").is_file() for name in LOCAL_MODELS.values())


@pytest.mark.skipif(not _models_ready(), reason="offline models not prepared (scripts/mt/prepare_local_models.py)")
def test_local_translates_every_sentence_both_ways():
    mt = LocalTranslator()
    r = mt.translate("Let's start the sprint planning. Daniel, can you connect the service by Friday?", "en", "tr")
    assert r.extra["sentences"] == 2
    assert "sprint" in r.text.lower() and "cuma" in r.text.lower()
    assert "Welcome" in mt.translate("Bugünkü toplantıya hoş geldiniz.", "tr", "en").text
