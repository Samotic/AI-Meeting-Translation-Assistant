"""Groq adapter, offline: the real Groq SDK talks to a fake HTTP server
(httpx.MockTransport), so request building, response parsing and error
mapping are all tested without network or API key."""

from __future__ import annotations


import httpx
import pytest

from app.services.asr import ASRError, ErrorCode
from app.services.asr.groq_adapter import MAX_PROMPT_CHARS, STYLE_PROMPT, GroqAdapter, _parse_response, build_prompt

FAKE_KEY = "fake-groq-key-for-tests-0000"


def make_adapter(handler, **kwargs) -> GroqAdapter:
    import groq

    client = groq.Groq(
        api_key=FAKE_KEY,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_retries=0,
    )
    return GroqAdapter(api_key=FAKE_KEY, client=client, **kwargs)


def json_handler(payload, captured=None, status=200, headers=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        return httpx.Response(status, json=payload, headers=headers or {})

    return handler


def form_fields(request: httpx.Request) -> dict[str, str]:
    """Very small multipart reader: returns the text fields of the form."""
    body = request.read()
    boundary = request.headers["content-type"].split("boundary=")[1].encode()
    fields = {}
    for part in body.split(b"--" + boundary):
        head, _, value = part.partition(b"\r\n\r\n")
        if b'name="' not in head or b"filename=" in head:
            continue
        name = head.split(b'name="')[1].split(b'"')[0].decode()
        fields.setdefault(name, []).append(value.rstrip(b"\r\n").decode())
    return {k: v[0] if len(v) == 1 else v for k, v in fields.items()}


VERBOSE = {
    "text": " Hello team. Let's start.",
    "duration": 3.0,
    "segments": [
        {"id": 0, "start": 0.0, "end": 1.2, "text": " Hello team.", "no_speech_prob": 0.01, "avg_logprob": -0.2},
        {"id": 1, "start": 1.2, "end": 2.6, "text": " Let's start.", "no_speech_prob": 0.02, "avg_logprob": -0.3},
        {"id": 2, "start": 2.6, "end": 3.0, "text": " Thank you for watching!", "no_speech_prob": 0.95, "avg_logprob": -1.4},
    ],
    "x_groq": {"id": "req_123"},
}


def test_request_and_segments(speech_like_wav):
    captured = []
    adapter = make_adapter(json_handler(VERBOSE, captured))
    result = adapter.transcribe(speech_like_wav, language="en", offset_ms=20_000, prompt="Previous chunk text.")

    request = captured[0]
    assert request.url.path.endswith("/audio/transcriptions")
    assert request.headers["authorization"] == f"Bearer {FAKE_KEY}"
    fields = form_fields(request)
    assert fields["model"] == "whisper-large-v3-turbo"
    assert fields["language"] == "en"
    assert fields["response_format"] == "verbose_json"
    assert fields["prompt"] == "Previous chunk text."
    assert "segment" in str(fields.get("timestamp_granularities[]", fields.get("timestamp_granularities")))
    assert b"RIFF" in request.read()  # the chunk is sent as WAV

    assert result.provider == "groq"
    assert result.model == "whisper-large-v3-turbo"
    assert [s.text for s in result.segments] == ["Hello team.", "Let's start."]  # hallucination dropped
    assert result.segments[0].start_ms == 20_000
    assert result.segments[1].end_ms == 22_600
    assert result.extra["timestamp_source"] == "segments"
    assert result.extra["dropped_segments"] == 1
    assert result.extra["request_id"] == "req_123"


def test_first_chunk_gets_style_prompt(speech_like_wav):
    """No previous text: a punctuated neutral sentence keeps Whisper from
    returning lower-case text without punctuation (measured with Groq)."""
    captured = []
    result = make_adapter(json_handler(VERBOSE, captured)).transcribe(speech_like_wav)
    assert form_fields(captured[0])["prompt"] == STYLE_PROMPT
    assert result.extra["prompt_source"] == "style"


def test_unpunctuated_previous_text_is_not_passed_on(speech_like_wav):
    captured = []
    lower = "good morning everyone lets start the sprint planning"
    result = make_adapter(json_handler(VERBOSE, captured)).transcribe(speech_like_wav, prompt=lower)
    assert form_fields(captured[0])["prompt"] == STYLE_PROMPT
    assert result.extra["prompt_source"] == "style"


def test_build_prompt_rules():
    assert build_prompt(None, "en") == STYLE_PROMPT
    assert build_prompt("   ", "en") == STYLE_PROMPT
    assert build_prompt("no punctuation here", "en") == STYLE_PROMPT
    assert build_prompt("We agreed. Next item", "en") == "We agreed. Next item"
    assert build_prompt(None, "tr") is None              # the style sentence is English only
    assert build_prompt("bugün toplantı var", "tr") == "bugün toplantı var"


def test_long_prompt_is_trimmed_to_the_end(speech_like_wav):
    captured = []
    prompt = "Okay. " * 400 + "END."
    make_adapter(json_handler(VERBOSE, captured)).transcribe(speech_like_wav, prompt=prompt)
    sent = form_fields(captured[0])["prompt"]
    assert len(sent) == MAX_PROMPT_CHARS and sent.endswith("END.")


def test_model_from_env(monkeypatch, speech_like_wav):
    monkeypatch.setenv("ASR_GROQ_MODEL", "whisper-large-v3")
    captured = []
    result = make_adapter(json_handler(VERBOSE, captured)).transcribe(speech_like_wav)
    assert form_fields(captured[0])["model"] == "whisper-large-v3"
    assert result.model == "whisper-large-v3"


def test_words_only_response(speech_like_wav):
    payload = {
        "text": "Hello team. Let's start now.",
        "words": [
            {"word": "Hello", "start": 0.0, "end": 0.4},
            {"word": "team.", "start": 0.4, "end": 0.8},
            {"word": "Let's", "start": 1.0, "end": 1.3},
            {"word": "start", "start": 1.3, "end": 1.6},
            {"word": "now.", "start": 1.6, "end": 1.9},
        ],
    }
    result = make_adapter(json_handler(payload)).transcribe(speech_like_wav)
    assert [s.text for s in result.segments] == ["Hello team.", "Let's start now."]
    assert result.segments[1].start_ms == 1_000
    assert result.extra["timestamp_source"] == "words"


def test_words_and_segments_give_sentence_segments(speech_like_wav):
    """What Groq really returns (measured 29 Nov 2026): one coarse segment for
    the whole chunk plus punctuated words. Expect one segment per sentence, and
    words inside a flagged segment dropped."""
    payload = {
        "text": " Good morning, everyone. Let's start. Thanks for watching!",
        "segments": [
            {"start": 0.0, "end": 2.4, "text": " Good morning, everyone. Let's start.", "no_speech_prob": 0.0, "avg_logprob": -0.07},
            {"start": 2.4, "end": 3.0, "text": " Thanks for watching!", "no_speech_prob": 0.9, "avg_logprob": -1.5},
        ],
        "words": [
            {"word": "Good", "start": 0.0, "end": 0.2},
            {"word": "morning,", "start": 0.2, "end": 0.6},
            {"word": "everyone.", "start": 0.6, "end": 1.1},
            {"word": "Let's", "start": 1.5, "end": 1.8},
            {"word": "start.", "start": 1.8, "end": 2.3},
            {"word": "Thanks", "start": 2.5, "end": 2.6},
            {"word": "for", "start": 2.6, "end": 2.7},
            {"word": "watching!", "start": 2.7, "end": 2.9},
        ],
    }
    result = make_adapter(json_handler(payload)).transcribe(speech_like_wav, offset_ms=20_000)
    assert [s.text for s in result.segments] == ["Good morning, everyone.", "Let's start."]
    assert [(s.start_ms, s.end_ms) for s in result.segments] == [(20_000, 21_100), (21_500, 22_300)]
    assert result.extra["timestamp_source"] == "words"
    assert result.extra["dropped_segments"] == 1


def test_text_only_response(speech_like_wav):
    result = make_adapter(json_handler({"text": " Just text."})).transcribe(speech_like_wav, offset_ms=5_000)
    assert len(result.segments) == 1
    seg = result.segments[0]
    assert (seg.start_ms, seg.end_ms, seg.text) == (5_000, 8_000, "Just text.")
    assert result.extra["timestamp_source"] == "text_only"


def test_parse_real_sdk_object():
    from groq.types.audio import Transcription

    obj = Transcription.model_validate(VERBOSE)  # extra fields are kept by the SDK model
    segments, extra = _parse_response(obj)
    assert len(segments) == 2 and extra["timestamp_source"] == "segments"


def test_empty_transcript_is_no_speech(speech_like_wav):
    with pytest.raises(ASRError) as exc:
        make_adapter(json_handler({"text": "", "segments": []})).transcribe(speech_like_wav)
    assert exc.value.code == ErrorCode.NO_SPEECH


def test_only_hallucinations_is_no_speech(speech_like_wav):
    payload = {"text": " Thanks for watching!", "segments": [VERBOSE["segments"][2]]}
    with pytest.raises(ASRError) as exc:
        make_adapter(json_handler(payload)).transcribe(speech_like_wav)
    assert exc.value.code == ErrorCode.NO_SPEECH


def test_missing_key_fails_before_any_request(speech_like_wav):
    with pytest.raises(ASRError) as exc:
        GroqAdapter(api_key="").transcribe(speech_like_wav)
    assert exc.value.code == ErrorCode.ASR_AUTH_FAILED
    assert "GROQ_API_KEY" in exc.value.message


def test_key_read_from_env(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", FAKE_KEY)
    client = GroqAdapter()._get_client()  # no network: only builds the client
    assert client.api_key == FAKE_KEY


@pytest.mark.parametrize(
    "status, code",
    [
        (400, ErrorCode.ASR_FAILED),
        (401, ErrorCode.ASR_AUTH_FAILED),
        (403, ErrorCode.ASR_AUTH_FAILED),
        (413, ErrorCode.ASR_FAILED),
        (429, ErrorCode.ASR_RATE_LIMITED),
        (500, ErrorCode.ASR_UNAVAILABLE),
        (503, ErrorCode.ASR_UNAVAILABLE),
    ],
)
def test_http_errors_are_mapped(status, code, speech_like_wav):
    body = {"error": {"message": f"failed for key {FAKE_KEY}", "type": "x"}}
    headers = {"retry-after": "7"} if status == 429 else {}
    adapter = make_adapter(json_handler(body, status=status, headers=headers))
    with pytest.raises(ASRError) as exc:
        adapter.transcribe(speech_like_wav)
    assert exc.value.code == code
    assert exc.value.provider == "groq"
    assert FAKE_KEY not in str(exc.value)  # the key never leaks into errors
    if status == 429:
        assert exc.value.retry_after_s == 7.0
        assert exc.value.retryable


def test_timeout_is_mapped(speech_like_wav):
    def handler(request):
        raise httpx.ReadTimeout("too slow", request=request)

    with pytest.raises(ASRError) as exc:
        make_adapter(handler).transcribe(speech_like_wav)
    assert exc.value.code == ErrorCode.ASR_TIMEOUT


def test_network_error_is_mapped(speech_like_wav):
    def handler(request):
        raise httpx.ConnectError("no internet", request=request)

    with pytest.raises(ASRError) as exc:
        make_adapter(handler).transcribe(speech_like_wav)
    assert exc.value.code == ErrorCode.ASR_UNAVAILABLE


def test_sdk_retries_429_then_succeeds(speech_like_wav):
    import groq

    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, json={"error": {"message": "rate"}}, headers={"retry-after": "0"})
        return httpx.Response(200, json=VERBOSE)

    client = groq.Groq(api_key=FAKE_KEY, http_client=httpx.Client(transport=httpx.MockTransport(handler)), max_retries=2)
    result = GroqAdapter(api_key=FAKE_KEY, client=client).transcribe(speech_like_wav)
    assert calls["n"] == 2
    assert result.segments


def test_audio_errors_never_reach_groq(audio):
    calls = []
    adapter = make_adapter(json_handler(VERBOSE, calls))
    for bad, code in [(b"", ErrorCode.EMPTY_AUDIO), (b"junk" * 50, ErrorCode.INVALID_AUDIO),
                      (audio.encode(audio.silence(2.0)), ErrorCode.NO_SPEECH)]:
        with pytest.raises(ASRError) as exc:
            adapter.transcribe(bad)
        assert exc.value.code == code
    assert calls == []  # nothing was sent, no quota used


def test_segments_timed_after_the_audio_end_are_dropped(speech_like_wav):
    """Seen with Groq on 30 Nov 2026: at the end of a 20 s chunk Whisper looped
    and returned repeated, garbled sentences timed after the end of the audio
    (they showed up as zero-length lines at the chunk border). The fixture is 3 s."""
    payload = {
        "text": " We release on Thursday. The download button almost hasn't worked.",
        "words": [
            {"word": "We", "start": 0.2, "end": 0.4},
            {"word": "release", "start": 0.4, "end": 0.8},
            {"word": "on", "start": 0.8, "end": 0.9},
            {"word": "Thursday.", "start": 0.9, "end": 1.5},
            {"word": "The", "start": 3.0, "end": 3.2},
            {"word": "download", "start": 3.2, "end": 3.6},
            {"word": "button.", "start": 3.6, "end": 4.0},
            {"word": "Again.", "start": 4.1, "end": 4.4},
        ],
    }
    result = make_adapter(json_handler(payload)).transcribe(speech_like_wav, offset_ms=20_000)
    assert [s.text for s in result.segments] == ["We release on Thursday."]
    assert result.segments[0].end_ms == 21_500
    assert result.extra["dropped_after_end"] == 2


def test_nothing_but_text_after_the_end_is_no_speech(speech_like_wav):
    payload = {"text": " Ghost.", "words": [{"word": "Ghost.", "start": 5.0, "end": 5.5}]}
    with pytest.raises(ASRError) as exc:
        make_adapter(json_handler(payload)).transcribe(speech_like_wav)
    assert exc.value.code == ErrorCode.NO_SPEECH
