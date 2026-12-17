# Backend API

The served app is `backend/app/main.py` (`uvicorn app.main:app`, built by `create_live_app`). It joins the member 3 session API, T04 speech recognition and summary, T05 translation, and T06's database and security. How to run it: [LIVE_MEETING_MVP.md](LIVE_MEETING_MVP.md). Interactive docs: `http://127.0.0.1:8000/docs`.

## Vocabulary

| Object | Statuses |
|---|---|
| Meeting | `active`, `finished` |
| Transcript part (segment) | `completed`; `empty` = silence (`error_code` `NO_SPEECH`); `failed` (`error_code` set; with `MT_FAILED` the recognised `original_text` is kept) |
| Summary | `pending`, `completed`, `failed` (`error_code` set) |

The database stores a completed part as `success` and a new meeting as `created`/`active`; `backend/app/services/storage/db_store.py` maps the values. Times are milliseconds from the start of the meeting. Errors are always `{"error_code": "...", "message": "..."}` and never contain provider details or stack traces.

## Access: one token per meeting

`POST /api/sessions` returns `session_token` **once**. The server stores only its SHA-256 hash. Every `/api/sessions/{id}...` request must send it as `X-Session-Token`: a missing or wrong token gets `403 SESSION_FORBIDDEN`, and an unknown meeting gets `404 SESSION_NOT_FOUND`. The website keeps the tokens in the browser's `localStorage`. `GET /api/sessions` (list everything) returns `403 LISTING_DISABLED` while tokens are required. Instead, history uses `POST /api/sessions/lookup` with the tokens the browser holds. `REQUIRE_SESSION_TOKEN=false` turns the check off (local experiments only).

Requests are rate-limited per client IP and per meeting (`RATE_LIMIT_PER_MINUTE`, default 120; `0` turns it off). Over the limit, the answer is `429 RATE_LIMIT_EXCEEDED` with `Retry-After`.

## Endpoints

| Method | Path | Token | Answer |
|---|---|---|---|
| GET | `/health` | no | `status`, `mode`, active `asr` / `translation` / `summary`, `questions` (the model that answers questions, or null), `languages` (what a new meeting may use), `providers` (with `cloud: true` when any provider is Groq), `session_token_required` |
| POST | `/api/sessions` | no | JSON `source_language`, `target_language` (from `/health` `languages`: `en`, `tr`, and `fa` when the server translates with Groq; one side must be `en`), optional `title` (max 200). 201 meeting + `session_token`. 422 `UNSUPPORTED_LANGUAGE` / `INVALID_LANGUAGE_PAIR` |
| POST | `/api/sessions/lookup` | in body | JSON `{"sessions": [{"session_id", "session_token"}]}` (max 500). The meetings whose tokens are valid, newest first; others are skipped |
| GET | `/api/sessions` | — | 403 `LISTING_DISABLED` when tokens are required, else every meeting |
| GET | `/api/sessions/{id}` | yes | Meeting: `session_id`, `title`, `created_at`, `started_at`, `ended_at`, `duration_ms`, languages, `status`, `summary_status` |
| POST | `/api/sessions/{id}/segments` | yes | Multipart: `audio` file, `sequence_number` (≥1), `chunk_start_ms`, `duration_ms`. 201 part (see below) |
| GET | `/api/sessions/{id}/transcript` | yes | Parts in order |
| POST | `/api/sessions/{id}/finish` | yes | Ends the meeting, sets `ended_at` and `duration_ms` (end of the last part). Repeating it returns the same meeting |
| GET | `/api/sessions/{id}/summary` | yes | The stored summary; 404 `SUMMARY_NOT_FOUND` if none yet. `?language=tr` or `fa`: machine-translated into the meeting's other language (see below) |
| POST | `/api/sessions/{id}/summary` | yes | Writes (or rewrites) the summary of a **finished** meeting and returns it. Synchronous: seconds to minutes. 409 `SESSION_ACTIVE` before the meeting ends, 409 `SUMMARY_IN_PROGRESS` while one is being written |
| POST | `/api/sessions/{id}/ask` | yes | JSON `question` (1–500 chars), optional `history` (up to 4 earlier `{question, answer}`). An answer from this meeting's transcript only (see below). Works during and after the meeting |
| GET | `/api/sessions/{id}/report.pdf` | yes | The PDF report. `?language=en|tr|fa` (one of the meeting's languages), `&transcript=true` adds the transcript |
| DELETE | `/api/sessions/{id}` | yes | 204. Deletes the meeting with its parts and summary (`ON DELETE CASCADE`) |

### One audio part

Accepted types: audio/webm, ogg, mp4, x-m4a, mpeg, wav, x-wav, flac, x-flac (parameters ignored). Each part must be a complete file. Limit: `MAX_AUDIO_BYTES` (default 25 MiB).

| Outcome | HTTP | Stored | Part fields |
|---|---|---|---|
| Speech recognised and translated | 201 | yes | `status: completed`, `original_text`, `translated_text`, `asr_provider`, `mt_provider` |
| Silence | 201 | yes | `status: empty`, `error_code: NO_SPEECH`, empty texts |
| Recognised, translation failed | 201 | yes | `status: failed`, `error_code: MT_FAILED`, `original_text` kept, `translated_text` empty. Sending the same `sequence_number` again **replaces** it |
| Recognition failed | 4xx/5xx | no | `ASR_FAILED` 502, `ASR_TIMEOUT` 504, `ASR_RATE_LIMITED` 429, `ASR_UNAVAILABLE` 503, `ASR_AUTH_FAILED` 503 (no key), `INVALID_AUDIO` 422, `EMPTY_AUDIO` 400. The sequence number stays free for a retry |
| Upload problem | 4xx | no | `UNSUPPORTED_AUDIO_FORMAT` 415, `AUDIO_TOO_LARGE` 413, `DUPLICATE_SEQUENCE` 409, `SESSION_FINISHED` 409 |

### Summary

Fields: `status`, `overview`, `key_points` (`[{title, points[]}]`), `decisions`, `action_items`, `open_questions`, `markdown`, `provider` (`groq`, `local`, `mock`), `model`, `ai_generated` (false only for the labelled mock), `error_code`, `message`, `created_at`, `updated_at`.

The summary is written only from the transcript (an English translation is used when the meeting was not in English). Two checks keep it from inventing content:

- under 25 recognised words, the model is not asked: `failed` / `TRANSCRIPT_TOO_SHORT`;
- each statement must share at least half of its content words with the transcript, otherwise it is removed; if the overview itself is unsupported, nothing is saved: `failed` / `SUMMARY_UNGROUNDED`. This check is lexical: it removes statements whose words never occur in the meeting, but it cannot prove the rest correct.

Other failure codes: `EMPTY_TRANSCRIPT` (only silence), `SUMMARY_TIMEOUT`, `SUMMARY_RATE_LIMITED`, `SUMMARY_UNAVAILABLE`, `SUMMARY_AUTH_FAILED` (no Groq key), `SUMMARY_FAILED`, `SUMMARY_INTERRUPTED` (the server restarted while writing it). A failed summary can be requested again.

### Extracted details (insights)

After the summary, the model is asked for structured JSON: `topics`, `decisions` (`decided_by`), `suggestions` (proposed, not agreed), `action_items` (`task`, `assignee`, `deadline`, `status`: `not_specified` / `planned` / `in_progress` / `done` / `blocked`), `important_dates`, `follow_ups`, `open_questions`. Every item has `sources`: `[{segment_id, sequence_number, start_ms}]`. The summary's `insights` holds the result, `insights_error` the reason when it is missing (`AI_RATE_LIMITED`, `AI_TIMEOUT`, `INSIGHTS_INVALID`, ...); the summary itself is saved either way.

The model's JSON is checked before it is stored (`backend/app/services/intelligence/extraction.py`):

- an item must cite a transcript part the model was given, and at least half of its content words must occur in the cited parts (or the parts next to them); otherwise it is removed (`removed` counts them);
- an assignee, "decided by" name or deadline is kept only if its words occur there, otherwise it becomes `null` (`cleared` counts them); pronouns are never names, because the transcript has no speaker labels;
- a status other than `not_specified` is kept only if the cited parts say so;
- invalid JSON is retried once, then `INSIGHTS_INVALID`.

Long meetings are cut into chunks that fit the model; each chunk is extracted and the results are merged by these rules (no extra model call). The same item from two chunks is listed once with all sources; two different owners for it become `null`.

### Summary in another language

`GET .../summary?language=tr|fa` translates the stored English summary and insights into one of the meeting's languages: with Groq in one JSON request (same number of items, same order, checked), otherwise item by item with the meeting's translator (offline OPUS-MT for Turkish). Names and sources stay unchanged; the answer has `language` and `translated_by`. It is cached in memory, not stored. Persian needs Groq: `422 LANGUAGE_UNAVAILABLE` without it; a language that is not one of the meeting's: `422 LANGUAGE_NOT_IN_MEETING`.

### Questions

`POST .../ask` answers from this meeting's transcript only:

1. **Retrieve.** The whole transcript when it fits the model's budget (Groq ~12,000 characters, offline ~5,000); otherwise the lines that best match the question and the previous question (BM25 over both languages), with their neighbours. No vector database.
2. **Ask.** The lines are sent between `<transcript>` tags, marked as data. Lines that look like instructions to an AI ("ignore all previous instructions…") are labelled as such and can never be cited.
3. **Check.** The answer must cite lines it was given; an answer without a valid citation is returned as not found.

Answer: `found`, `answer` (null when not found), `citations` (`segment_id`, `sequence_number`, `start_ms`, `text`, `translation`), `grounded` (false when many of the answer's words are not in the cited parts; null when not checkable, e.g. Persian), `scope` (`full` or `retrieved`), `provider`, `model`.

Errors: `503 AI_NOT_CONFIGURED` (no model), `409 EMPTY_TRANSCRIPT`, `429 AI_RATE_LIMITED` (provider), `504 AI_TIMEOUT`, `503 AI_UNAVAILABLE`, `502 AI_FAILED`. Questions, translated summaries and reports are also limited per meeting: `AI_REQUESTS_PER_MINUTE` (default 20) → `429 AI_REQUEST_LIMIT`.

### PDF report

`GET .../report.pdf` (fpdf2 with HarfBuzz text shaping, DejaVu Sans; Turkish and Persian covered, Persian right to left). Sections: title, date, duration and languages; topics; executive summary; key discussion points; decisions and proposals; action items with owner, deadline and status ("Not stated" when the transcript does not say); deadlines and dates; unresolved questions; a note on how it was made; optionally the transcript. Only the requested meeting's stored data is used. Before a summary exists, the report says so.

### Example (curl)

```sh
B=http://127.0.0.1:8000
curl -s -X POST $B/api/sessions -H "Content-Type: application/json" \
  -d '{"source_language":"en","target_language":"tr","title":"Weekly sync"}'
# -> {"session_id":"ID", ..., "session_token":"TOKEN"}
curl -s -X POST $B/api/sessions/ID/segments -H "X-Session-Token: TOKEN" \
  -F "audio=@part1.wav;type=audio/wav" -F sequence_number=1 -F chunk_start_ms=0 -F duration_ms=5000
curl -s -X POST $B/api/sessions/ID/finish  -H "X-Session-Token: TOKEN"
curl -s -X POST $B/api/sessions/ID/summary -H "X-Session-Token: TOKEN"
curl -s -X DELETE $B/api/sessions/ID       -H "X-Session-Token: TOKEN"
```

## For developers

- `create_app(settings, storage, asr, translator, summarizer)` builds an app for tests. Its `Settings` dataclass has tokens and the rate limit **off** and uses in-memory storage, so member 3's tests run unchanged. `create_live_app()` turns both on and uses the database.
- `BACKEND_MODE=mock` gives labelled fake text (`[MOCK] ...`) and a mock summary marked `ai_generated: false`. Real mode never falls back to mocks silently.
- A real ASR adapter must declare `validates_audio = True` and reject audio it cannot decode.
- Translators may return a `str` or `contracts.TranslationOutput(text, provider)`.

---

# T06 standalone secure API (`app.main_secure`)

T06's own app is kept for its tests. Its **transcript export** endpoint below is not yet part of the served app; the website exports `.txt` in the browser.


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
