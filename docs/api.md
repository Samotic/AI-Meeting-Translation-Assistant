# API Usage Guide — Transcript Export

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
