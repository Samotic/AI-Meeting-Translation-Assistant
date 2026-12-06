# Backend API

The FastAPI backend coordinates a session, speech recognition, translation and storage. The default mode is **real**, with no providers configured; uploads return 503 until adapters are injected. Explicit **mock** mode produces labeled deterministic text and does not recognize or translate audio. In-memory storage is process-local and lost on restart. Raw audio is not retained by the application after a request, but multipart parsing may temporarily spool audio to the system temporary directory; normal request cleanup closes these files. A crash can leave OS-managed temporary data behind.

## Setup and startup

From the repository root on Windows PowerShell (Python 3.10+):

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r backend\requirements.txt
$env:BACKEND_MODE = "mock" # local mock demo only
cd backend
..\.venv\Scripts\python -m uvicorn app.main:app --reload
```

On Unix use `python3 -m venv .venv`, `.venv/bin/python -m pip install -r backend/requirements.txt`, then `cd backend && BACKEND_MODE=mock ../.venv/bin/python -m uvicorn app.main:app --reload`. Environment variables can be set before startup; `backend/.env.example` provides an example mock configuration (the app does not automatically load .env). Configure `CORS_ORIGINS` as comma-separated origins, `MAX_AUDIO_BYTES` (default 25 MiB), `SERVICE_TIMEOUT_SECONDS` (per adapter call, default 60), and `BACKEND_MODE=mock|real` (default `real`). Mock mode must be explicitly selected for local development. Swagger: http://127.0.0.1:8000/docs; OpenAPI: `/openapi.json`; health: `GET /health` returns status and mode.

## Endpoints

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/sessions` | JSON `source_language`, `target_language`; returns 201 session |
| GET | `/api/sessions` | List sessions in current process (frontend history) |
| GET | `/api/sessions/{id}` | Session metadata |
| POST | `/api/sessions/{id}/segments` | Multipart audio and timing; returns 201 segment |
| GET | `/api/sessions/{id}/transcript` | Ordered segment array |
| POST | `/api/sessions/{id}/finish` | Finish and return session; repeated requests return the same metadata |
| DELETE | `/api/sessions/{id}` | Remove session and segments, 204 |

Supported pairs are `en` to `tr` and `tr` to `en`. Session fields are `session_id`, `created_at`, `ended_at`, `source_language`, `target_language`, `status`. Segment fields are `segment_id`, `session_id`, `sequence_number`, `start_ms`, `end_ms`, languages, `original_text`, `translated_text`, `status`, `error_code`, `created_at`, `provider`. Times are session-relative milliseconds.

Multipart fields: `audio` file, positive integer `sequence_number`, nonnegative `chunk_start_ms` and `duration_ms` (both default 0). Accepted MIME types: audio/webm, audio/ogg, audio/mp4, audio/x-m4a, audio/mpeg, audio/wav, audio/x-wav, audio/flac, audio/x-flac. MIME parameters are ignored. Each browser chunk must be a standalone file. The backend checks MIME, size and non-empty content, but does not decode or verify the audio container. The multipart body is bounded to the configured file limit plus 1 MiB of form overhead before parsing, including for streamed requests; the file itself is checked separately. A real ASR adapter must decode and reject malformed content before returning. Mock mode intentionally accepts arbitrary nonempty bytes and must not be used to validate recordings.

Example with curl (replace ID):

```sh
curl -X POST http://127.0.0.1:8000/api/sessions -H "Content-Type: application/json" -d '{"source_language":"en","target_language":"tr"}'
curl -X POST http://127.0.0.1:8000/api/sessions/ID/segments -F "audio=@chunk.webm;type=audio/webm" -F "sequence_number=1" -F "chunk_start_ms=0" -F "duration_ms=3200"
curl http://127.0.0.1:8000/api/sessions/ID/transcript
```

Errors have `{"error_code":"SESSION_NOT_FOUND","message":"The requested meeting session does not exist."}`. Invalid input is 400 or 422, unknown session 404, finished or duplicate sequence 409, too large 413, unsupported MIME 415, adapter failure 502, unavailable adapters 503, timeout 504, storage/unexpected error 500. Failures use `ASR_FAILED`, `ASR_TIMEOUT`, `MT_FAILED` and `INVALID_AUDIO` where applicable. A failed segment is not stored; retry its sequence. Finish/delete can proceed during inference: an in-flight segment is discarded if the session is no longer active at commit. Timeouts cannot cancel a synchronous worker thread; adapters must avoid side effects and manage their own resources.

## Integration boundaries

- Member 2: the real HTTP client uses these paths and multipart field names; configure its API base URL and real mode. When that client connects to a mock backend, the UI does not show its demo banner because the banner only follows the frontend mode. Mock text and `provider` identify mocked results, but coordinate a backend-mode indicator with T02 before a demonstration. The frontend recognizes `ASR_TIMEOUT` and `MT_FAILED` as retryable; other backend-specific codes currently use generic messages and may not offer retry.
- Member 4: the separate T04 branch exposes `atranscribe(data, language=..., offset_ms=..., prompt=...)`, with session-relative result segments. Supply a wrapper implementing `contracts.ASR.transcribe`, declare `validates_audio = True`, map T04 decoded segments to `TranscriptionResult`, and translate `ASRError(INVALID_AUDIO)` to `InvalidAudioError`. Map other ASR errors without exposing provider messages. Initialize the real adapter once and disable T04 mock fallback in real mode. T04 decodes with PyAV before inference. T04 is not merged or wired here.
- Member 5: supply `Translator.translate(text, source_language, target_language) -> str` and raise on failure; no production translation model is included.
- Member 6: replace `MemoryStorage` with an implementation of `contracts.Storage`; atomically reserve unique sequences, check active status at save, and delete session plus segments. Coordinate transaction and multi-process semantics.

Inject adapters and storage through `create_app(settings, storage, asr, translator)`. `BACKEND_MODE=real` without both injected adapters returns 503; it never automatically falls back to mocks. An injected real ASR adapter must declare `validates_audio=True`; this is an integration contract, not proof that an arbitrary adapter actually validates. Test the selected adapter with malformed files before deployment. Real-mode configuration is explicit injection through an application factory, not an environment-only provider loader. Real providers and persistence have not been tested.
