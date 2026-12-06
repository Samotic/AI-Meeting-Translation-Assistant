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

---

# T06 secure API (app.main_secure, not yet the default)


This document defines the contract, `curl` examples, and Frontend (R2 — React + TypeScript + Vite) integration for the `GET /api/sessions/{id}/export` endpoint.

## Endpoint Contract

- **URL:** `GET /api/sessions/{session_id}/export`
- **Authentication / Ownership Header (Required):** `X-Session-Token: <session_token>`
- **Query Parameters:**
  - `format`: `txt` (default) | `json` | `srt` | `md`
  - `srt_track` (only applies when `format=srt`): `both` (default) | `original` | `translated`
- **Response Security & Download Headers:**
  - `Content-Disposition: attachment; filename="transcript-<session_id>.<ext>"` (or `transcript-<session_id>-<srt_track>.srt` when `srt_track` is `original` or `translated`)
  - `Cache-Control: no-store`
  - `X-Content-Type-Options: nosniff`
  - `Access-Control-Expose-Headers: Content-Disposition` (allows the browser frontend to read the server-assigned filename over CORS)
- **Server-Side Persistence:** Exported content is never written to server disk; it is generated in memory and streamed via `StreamingResponse`.
- **Failed Segments:** Segments with `status = "failed"` are explicitly marked with the literal marker `[çeviri başarısız]` (and `error_code` when set) emitted by `backend/app/services/export/transcript_exporter.py` so they can never be mistaken for successful translations.

---

## `curl` Examples and Sample Outputs

```bash
# 1) Download TXT
curl -sS -D - -H "X-Session-Token: <session_token>" \
  "http://localhost:8000/api/sessions/<session_id>/export?format=txt"

# 2) Download Markdown
curl -sS -H "X-Session-Token: <session_token>" \
  "http://localhost:8000/api/sessions/<session_id>/export?format=md" \
  -o transcript.md

# 3) Download JSON
curl -sS -H "X-Session-Token: <session_token>" \
  "http://localhost:8000/api/sessions/<session_id>/export?format=json"

# 4) Download SRT (translated subtitle track only)
curl -sS -H "X-Session-Token: <session_token>" \
  "http://localhost:8000/api/sessions/<session_id>/export?format=srt&srt_track=translated" \
  -o subtitles_tr.srt
```

### Sample Outputs

**`format=txt`:**
```text
Meeting Transcript
Session ID: 9a7f3c1e-...
Languages: en -> tr
Status: active
Created At: 2026-12-01T18:00:00+00:00
Ended At: -
------------------------------------------------------------

#1 [00:00:00.000 - 00:00:02.500] (success)
  [en] Good morning team.
  [tr] Günaydın ekip.

#2 [00:00:02.500 - 00:00:05.000] (failed)
  [en] Please check the logs. [çeviri başarısız] (MT_TIMEOUT)
  [tr] [çeviri başarısız] (MT_TIMEOUT)
```

**`format=srt&srt_track=translated`:**
```srt
1
00:00:00,000 --> 00:00:02,500
Günaydın ekip.

2
00:00:02,500 --> 00:00:05,000
[çeviri başarısız] (MT_TIMEOUT)
```

---

## Frontend (R2) React + TypeScript Download Example

```ts
export type ExportFormat = "txt" | "json" | "srt" | "md";
export type SrtTrack = "both" | "original" | "translated";

export async function downloadTranscriptExport(
  apiBaseUrl: string,
  sessionId: string,
  sessionToken: string,
  format: ExportFormat,
  srtTrack: SrtTrack = "both"
): Promise<void> {
  const params = new URLSearchParams({ format });
  if (format === "srt") {
    params.set("srt_track", srtTrack);
  }

  const response = await fetch(
    `${apiBaseUrl}/api/sessions/${encodeURIComponent(sessionId)}/export?${params}`,
    {
      method: "GET",
      headers: {
        "X-Session-Token": sessionToken,
      },
    }
  );

  if (!response.ok) {
    const err = await response.json().catch(() => ({
      error_code: "EXPORT_FAILED",
      message: "Transcript export failed.",
    }));
    throw new Error(`${err.error_code}: ${err.message}`);
  }

  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = disposition.match(/filename="([^"]+)"/);
  const filename = match?.[1] ?? `transcript.${format}`;

  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  try {
    const anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}
```
