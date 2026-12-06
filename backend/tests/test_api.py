import threading
import io
import wave
import struct
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.config import Settings
from app.services.contracts import TranscriptionResult

def mock_app(**kwargs):
    return create_app(settings=Settings(mode="mock"), **kwargs)

def wav_fixture():
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(struct.pack("<1600h", *([4000, -4000] * 800)))
    return out.getvalue()

@pytest.fixture
def client():
    with TestClient(mock_app()) as c: yield c

def create(c, source="en", target="tr"):
    return c.post("/api/sessions", json={"source_language": source, "target_language": target}).json()["session_id"]

def upload(c, sid, seq=1, data=None, mime="audio/wav", **fields):
    if data is None: data = wav_fixture()
    return c.post(f"/api/sessions/{sid}/segments", data={"sequence_number": str(seq), "chunk_start_ms": "100", "duration_ms": "300", **fields}, files={"audio": ("chunk.wav", data, mime)})

def test_lifecycle_and_order(client):
    sid = create(client)
    assert client.get(f"/api/sessions/{sid}").json()["status"] == "active"
    assert upload(client, sid, 2).status_code == 201
    segment = upload(client, sid, 1).json()
    assert (segment["start_ms"], segment["end_ms"], segment["provider"]) == (100, 400, "mock")
    assert [s["sequence_number"] for s in client.get(f"/api/sessions/{sid}/transcript").json()] == [1, 2]
    assert upload(client, sid).status_code == 409
    finished = client.post(f"/api/sessions/{sid}/finish").json()
    assert finished["ended_at"] and client.post(f"/api/sessions/{sid}/finish").json() == finished
    assert upload(client, sid, 3).status_code == 409
    assert client.delete(f"/api/sessions/{sid}").status_code == 204
    assert client.get(f"/api/sessions/{sid}/transcript").status_code == 404

def test_validation(client):
    assert client.post("/api/sessions", json={"source_language": "fr", "target_language": "tr"}).json()["error_code"] == "UNSUPPORTED_LANGUAGE"
    assert client.post("/api/sessions", json={"source_language": "en", "target_language": "en"}).json()["error_code"] == "INVALID_LANGUAGE_PAIR"
    assert client.get("/api/sessions/missing").status_code == 404
    sid = create(client)
    assert upload(client, sid, data=b"").json()["error_code"] == "EMPTY_AUDIO"
    assert upload(client, sid, mime="text/plain").status_code == 415
    assert upload(client, sid, seq=0).status_code == 422
    client.app.state.pipeline.settings.max_audio_bytes = 3
    assert upload(client, sid).status_code == 413

def test_languages_and_isolation(client):
    en, tr = create(client), create(client, "tr", "en")
    assert "T\u00fcrk\u00e7e" in upload(client, en).json()["translated_text"]
    assert "English" in upload(client, tr).json()["translated_text"]
    assert len(client.get(f"/api/sessions/{en}/transcript").json()) == 1
    client.delete(f"/api/sessions/{en}")
    assert len(client.get(f"/api/sessions/{tr}/transcript").json()) == 1

def test_handoff_and_failures():
    class ASR:
        def transcribe(self, audio, language, offset_ms, duration_ms):
            assert (audio, language, offset_ms, duration_ms) == (wav_fixture(), "en", 100, 300)
            return TranscriptionResult("actual recognized text", 101, 399)
    class MT:
        def translate(self, text, source_language, target_language):
            assert (text, source_language, target_language) == ("actual recognized text", "en", "tr")
            return "translated"
    with TestClient(mock_app(asr=ASR(), translator=MT())) as c:
        sid = create(c)
        assert upload(c, sid).json()["translated_text"] == "translated"
        assert c.get(f"/api/sessions/{sid}/transcript").json()[0]["original_text"] == "actual recognized text"
    class Failure:
        def transcribe(self, *args): raise RuntimeError("secret")
        def translate(self, *args): raise RuntimeError("secret")
    # Recognition failure: nothing is stored, the part can be sent again.
    with TestClient(mock_app(asr=Failure(), translator=MT())) as c:
        sid = create(c)
        result = upload(c, sid)
        assert result.status_code == 502 and result.json()["error_code"] == "ASR_FAILED" and "secret" not in result.text
        assert c.get(f"/api/sessions/{sid}/transcript").json() == []
    # Translation failure: the recognised speech is kept as a failed part
    # (MT_FAILED, no translation), and a retry of the same part replaces it.
    flaky = {"fail": True}
    class FlakyMT:
        def translate(self, text, source_language, target_language):
            if flaky["fail"]: raise RuntimeError("secret")
            return "translated"
    with TestClient(mock_app(asr=ASR(), translator=FlakyMT())) as c:
        sid = create(c)
        result = upload(c, sid)
        assert result.status_code == 201 and "secret" not in result.text
        body = result.json()
        assert (body["status"], body["error_code"], body["original_text"], body["translated_text"]) == ("failed", "MT_FAILED", "actual recognized text", "")
        stored = c.get(f"/api/sessions/{sid}/transcript").json()
        assert [(s["status"], s["error_code"], s["original_text"]) for s in stored] == [("failed", "MT_FAILED", "actual recognized text")]
        flaky["fail"] = False
        retry = upload(c, sid)
        assert retry.status_code == 201 and retry.json()["status"] == "completed"
        stored = c.get(f"/api/sessions/{sid}/transcript").json()
        assert [(s["status"], s["translated_text"]) for s in stored] == [("completed", "translated")]
        assert upload(c, sid).json()["error_code"] == "DUPLICATE_SEQUENCE"  # a completed part is never replaced

def test_real_unavailable():
    with TestClient(create_app(settings=Settings(mode="real"))) as c:
        assert upload(c, create(c)).status_code == 503

def test_inflight_finish_prevents_write():
    started, resume = threading.Event(), threading.Event()
    class Slow:
        def transcribe(self, audio, language, offset_ms, duration_ms):
            started.set()
            assert resume.wait(5)
            return TranscriptionResult("speech", 0, 1)
    with TestClient(mock_app(asr=Slow())) as c:
        sid = create(c)
        results = []
        t = threading.Thread(target=lambda: results.append(upload(c, sid)))
        t.start()
        assert started.wait(5)
        assert upload(c, sid).status_code == 409
        assert c.post(f"/api/sessions/{sid}/finish").status_code == 200
        resume.set()
        t.join(5)
        assert results[0].status_code == 409
        assert c.get(f"/api/sessions/{sid}/transcript").json() == []


def test_storage_failure():
    from app.services.storage import MemoryStorage
    class BrokenStorage(MemoryStorage):
        def save(self, segment): raise RuntimeError("sensitive detail")
    with TestClient(mock_app(storage=BrokenStorage())) as c:
        sid = create(c)
        response = upload(c, sid)
        assert response.status_code == 500
        assert response.json()["error_code"] == "STORAGE_FAILURE"
        assert "sensitive detail" not in response.text
        assert c.get(f"/api/sessions/{sid}/transcript").json() == []


@pytest.mark.parametrize("text,code", [("", "EMPTY_RECOGNIZED_TEXT"), ("   ", "EMPTY_RECOGNIZED_TEXT")])
def test_empty_asr_releases_sequence(text, code):
    class Empty:
        def transcribe(self, *args): return TranscriptionResult(text, 0, 1)
    with TestClient(mock_app(asr=Empty())) as c:
        sid = create(c)
        assert upload(c, sid).json()["error_code"] == code
        assert upload(c, sid).json()["error_code"] == code
        assert c.get(f"/api/sessions/{sid}/transcript").json() == []

@pytest.mark.parametrize("operation", ["finish", "delete"])
def test_lifecycle_race_rejects_late_save(operation):
    started, resume = threading.Event(), threading.Event()
    class Slow:
        def transcribe(self, *args):
            started.set()
            assert resume.wait(5)
            return TranscriptionResult("speech", 0, 1)
    with TestClient(mock_app(asr=Slow())) as c:
        sid = create(c)
        results = []
        thread = threading.Thread(target=lambda: results.append(upload(c, sid)))
        thread.start()
        try:
            assert started.wait(5)
            assert upload(c, sid).json()["error_code"] == "DUPLICATE_SEQUENCE"
            response = c.post(f"/api/sessions/{sid}/finish") if operation == "finish" else c.delete(f"/api/sessions/{sid}")
            assert response.status_code in (200, 204)
        finally:
            resume.set()
            thread.join(5)
        assert results[0].status_code == (409 if operation == "finish" else 404)
        transcript = c.get(f"/api/sessions/{sid}/transcript")
        assert transcript.json() == [] if operation == "finish" else transcript.status_code == 404

def test_default_is_real_and_explicit_mock_required():
    from app.services.adapters import MockASR
    with TestClient(create_app(settings=Settings(mode="real"))) as c:
        assert c.get("/health").json()["mode"] == "real"
        assert upload(c, create(c), data=b"not audio").status_code == 503
    with pytest.raises(ValueError):
        create_app(settings=Settings(mode="real"), asr=MockASR())

@pytest.mark.parametrize("origin,allowed", [("http://localhost:5173", True), ("http://other.example", False)])
def test_cors_and_openapi(client, origin, allowed):
    response = client.options("/api/sessions", headers={"Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    assert ("access-control-allow-origin" in response.headers) == allowed
    schema = client.get("/openapi.json").json()
    assert "/api/sessions/{session_id}/segments" in schema["paths"]

def test_oversized_streaming_multipart():
    import httpx
    from app.main import create_app
    app = create_app(settings=Settings(mode="mock", max_audio_bytes=4))
    with TestClient(app) as c:
        sid = create(c)
        def chunks():
            yield b"--x\r\nContent-Disposition: form-data; name=\"audio\"; filename=\"a.wav\"\r\nContent-Type: audio/wav\r\n\r\n"
            for _ in range(17): yield b"a" * 65536
            yield b"\r\n--x--\r\n"
        response = c.post(f"/api/sessions/{sid}/segments", content=chunks(), headers={"Content-Type": "multipart/form-data; boundary=x"})
        assert response.status_code == 413
        assert response.json()["error_code"] == "AUDIO_TOO_LARGE"

@pytest.mark.parametrize("failure", ["asr", "translation"])
def test_timeout_releases_sequence(failure):
    import time
    class SlowASR:
        def transcribe(self, *args):
            if failure == "asr": time.sleep(.3)
            return TranscriptionResult("speech", 0, 1)
    class SlowMT:
        def translate(self, *args):
            if failure == "translation": time.sleep(.3)
            return "translated"
    app = create_app(settings=Settings(mode="mock", timeout=.1), asr=SlowASR(), translator=SlowMT())
    with TestClient(app) as c:
        sid = create(c)
        for _ in range(2):  # the sequence number is free again after each timeout
            response = upload(c, sid)
            if failure == "asr":
                assert response.status_code == 504 and response.json()["error_code"] == "ASR_TIMEOUT"
            else:  # recognised text is kept; the part is marked failed and may be retried
                assert response.status_code == 201
                assert (response.json()["status"], response.json()["error_code"]) == ("failed", "MT_FAILED")
        stored = c.get(f"/api/sessions/{sid}/transcript").json()
        if failure == "asr":
            assert stored == []
        else:
            assert [(s["status"], s["original_text"]) for s in stored] == [("failed", "speech")]


def test_real_adapter_must_validate_audio():
    from app.services.contracts import InvalidAudioError
    class ValidatingASR:
        validates_audio = True
        def transcribe(self, audio, language, offset_ms, duration_ms):
            try:
                with wave.open(io.BytesIO(audio), "rb") as wav:
                    assert wav.getnframes() > 0
                    wav.readframes(wav.getnframes())
            except (wave.Error, EOFError, AssertionError) as exc:
                raise InvalidAudioError() from exc
            return TranscriptionResult("validated fixture", offset_ms, offset_ms + duration_ms)
    class Translation:
        def translate(self, *args): return "translation"
    class Unvalidated:
        def transcribe(self, *args): return TranscriptionResult("fake", 0, 1)
    with pytest.raises(ValueError):
        create_app(settings=Settings(mode="real"), asr=Unvalidated(), translator=Translation())
    with TestClient(create_app(settings=Settings(mode="real"), asr=ValidatingASR(), translator=Translation())) as c:
        sid = create(c)
        bad = upload(c, sid, data=b"not a WAV")
        assert bad.status_code == 422 and bad.json()["error_code"] == "INVALID_AUDIO"
        assert c.get(f"/api/sessions/{sid}/transcript").json() == []
        assert upload(c, sid).status_code == 201


def test_delete_removes_storage_rows():
    from app.services.storage import MemoryStorage
    storage = MemoryStorage()
    with TestClient(mock_app(storage=storage)) as c:
        sid = create(c)
        assert upload(c, sid).status_code == 201
        assert storage.segments[sid]
        assert c.delete(f"/api/sessions/{sid}").status_code == 204
        assert sid not in storage.sessions and sid not in storage.segments


def test_out_of_order_completion_is_sorted():
    started, resume = threading.Event(), threading.Event()
    class DelayedFirst:
        def transcribe(self, audio, language, offset_ms, duration_ms):
            if offset_ms == 0:
                started.set()
                assert resume.wait(5)
            return TranscriptionResult("speech", offset_ms, offset_ms + duration_ms)
    with TestClient(mock_app(asr=DelayedFirst())) as c:
        sid = create(c)
        results = []
        thread = threading.Thread(target=lambda: results.append(upload(c, sid, 1, chunk_start_ms="0")))
        thread.start()
        try:
            assert started.wait(5)
            assert upload(c, sid, 2, chunk_start_ms="1000").status_code == 201
        finally:
            resume.set()
            thread.join(5)
        assert results[0].status_code == 201
        assert [x["sequence_number"] for x in c.get(f"/api/sessions/{sid}/transcript").json()] == [1, 2]


def test_reservation_released_after_asr_failure():
    class Flaky:
        def __init__(self): self.calls = 0
        def transcribe(self, *args):
            self.calls += 1
            if self.calls == 1: raise RuntimeError("secret")
            return TranscriptionResult("speech", 0, 1)
    with TestClient(mock_app(asr=Flaky())) as c:
        sid = create(c)
        assert upload(c, sid).status_code == 502
        assert upload(c, sid).status_code == 201
