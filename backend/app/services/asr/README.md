# ASR service (T04)

> **Owner: T04 – AI Speech Recognition & Transcription.**
> Please ask T04 before changing anything in this folder. To use it, you
> should only need `get_asr_adapter()` and the types below.

Audio chunk in → timestamped English text out.

```python
from app.services.asr import get_asr_adapter, ASRError

asr = get_asr_adapter()                      # ASR_PROVIDER=groq|local|mock, ASR_FALLBACK=none|local
result = asr.transcribe(chunk_bytes, language="en", offset_ms=40_000, prompt=previous_text)
# async (FastAPI): result = await asr.atranscribe(...)
```

| File | Purpose |
|---|---|
| `base.py` | interface, `ASRResult`, `ASRSegment`, `ASRError`, error codes |
| `preprocess.py` | decode any browser/recorder format to 16 kHz mono (PyAV), empty / invalid / silent checks |
| `groq_adapter.py` | Groq Whisper API (primary) |
| `local_adapter.py` | faster-whisper on CPU (offline fallback) |
| `mock_adapter.py` | fixed text, no network/model (tests, parallel work) |
| `fallback.py` | primary → fallback on quota, timeout, network or key problems |
| `segmenting.py` | word timestamps → one segment per sentence (Groq and local) |
| `chunking.py` | long recording → 20 s chunks with offsets and prompt (scripts); `format_transcript()` for the summary |

- Try it step by step (10 minutes): `docs/asr/HOW_TO_RUN.txt`
- Integration guide (frontend rules, error codes, env variables): `docs/asr/integration.md`
- Tests: `python -m pytest backend/tests/asr` (offline)
- Meeting summary (also T04): `backend/app/services/summary/`
- Dependencies: `backend/requirements-asr.txt`
- Decision record: `docs/decisions/0001-asr-provider.md`
