# Privacy, Data Security, and Technical Safeguards (R6)

This document describes the technical data-protection, access-control, retention/deletion, secret-management, and log-hygiene safeguards currently implemented in the SENG 481 **AI Meeting Translation Assistant** project.

> **Scope and Disclaimer:** This is technical documentation for a university software engineering project (MVP); it is not legal advice, an official audit report, or a legal compliance certification. Every technical safeguard stated below corresponds directly to code implemented in this repository.

---

## 1. Microphone Permission and User Notice

Before requesting browser microphone permission, the frontend UI (R2) should clearly inform the user that the microphone is used only to capture audio chunks during an active meeting session, that raw audio is never stored persistently on the server, and that the session can be permanently deleted at any time after transcription.

> **Current Repository State:** This repository currently contains only backend (FastAPI) components; the React + TypeScript + Vite frontend (R2) will be integrated separately. Ready-to-use Turkish and English UI notice copy for R2 is provided in [Section 11](#11-short-frontend-r2-privacy-notice-copy-tr--en).

---

## 2. Processing Location (ASR and MT — To Be Completed by R4 / R5)

In the backend configuration (`backend/app/core/config.py`), `ASR_PROVIDER` and `MT_PROVIDER` default to `"local"` (when any provider other than `local` or `mock` is selected, `ASR_API_KEY` / `MT_API_KEY` is required at startup). The current `POST /api/sessions/{id}/segments` endpoint (`backend/app/api/sessions.py`) reads uploaded audio chunks strictly inside `in_memory_audio_buffer` and releases them immediately; it does not currently invoke an external ASR or MT service directly.

Once speech recognition (R4) and machine translation (R5) services are connected, the responsible team members must complete the table below:

| Component | Provider / Model | Processing Location | Data Transfer Region | Third-Party Retention / Training Policy | Transport Security |
| --- | --- | --- | --- | --- | --- |
| **ASR (Speech -> Text, R4)** | `[TBD — R4 to complete]` | `[TBD — R4: Local server / 3rd-party API?]` | `[TBD — R4: Country / Cloud region]` | `[TBD — R4: Does the provider retain audio/text or use it for model training?]` | `[TBD — R4: TLS / API key verification]` |
| **MT (Translation, R5)** | `[TBD — R5 to complete]` | `[TBD — R5: Local model / 3rd-party API?]` | `[TBD — R5: Country / Cloud region]` | `[TBD — R5: Does the provider log text or use it for training?]` | `[TBD — R5: TLS / API key verification]` |

---

## 3. What Data Is Stored / Not Stored

### Data Stored in the Database (`MeetingSession` and `TranscriptSegment`)

| Table | Column | Content / Purpose |
| --- | --- | --- |
| `meeting_sessions` | `id` | Non-predictable UUIDv4 session identifier (`String(36)`) |
| `meeting_sessions` | `created_at` | UTC timestamp when the session was created |
| `meeting_sessions` | `ended_at` | UTC timestamp when `POST /api/sessions/{id}/finish` completed the session (nullable) |
| `meeting_sessions` | `source_language` | Allowed source language code (`ALLOWED_LANGUAGES`, default `en` / `tr`) |
| `meeting_sessions` | `target_language` | Allowed target language code (`ALLOWED_LANGUAGES`, default `en` / `tr`) |
| `meeting_sessions` | `status` | Session lifecycle state (`created`, `active`, `finished`, `deleted`) |
| `meeting_sessions` | `token_hash` | SHA-256 hex digest of the session ownership token (`String(64)`) |
| `transcript_segments` | `id` | Non-predictable UUIDv4 segment identifier (`String(36)`) |
| `transcript_segments` | `session_id` | Foreign key referencing `meeting_sessions.id` (`ON DELETE CASCADE`) |
| `transcript_segments` | `sequence_number` | Atomically incremented per-session sequence number starting at `1` (`UNIQUE(session_id, sequence_number)`) |
| `transcript_segments` | `start_ms` | Segment start offset in milliseconds (`>= 0`) |
| `transcript_segments` | `end_ms` | Segment end offset in milliseconds (`start_ms <= end_ms`) |
| `transcript_segments` | `original_text` | Source-language ASR output text (nullable) |
| `transcript_segments` | `translated_text` | Target-language MT output text (nullable) |
| `transcript_segments` | `status` | Segment processing status (`pending`, `success`, `failed`) |
| `transcript_segments` | `error_code` | Error code for `failed` segments (required when `failed`; `NULL` otherwise) |
| `transcript_segments` | `created_at` | UTC timestamp when the segment was persisted |

### Data Not Stored

- **Raw audio:** The database schema contains no audio path or blob columns. `POST /api/sessions/{id}/segments` holds audio strictly inside the in-memory `in_memory_audio_buffer` context manager and closes it on block exit. For workflows requiring a temporary file, `temporary_audio_file` creates a private file in the OS temp directory and deletes it via `unlink(missing_ok=True)` in a `finally` block even if an exception occurs.
- **Plaintext `session_token`:** Returned once to the caller in the `POST /api/sessions` response; only its SHA-256 `token_hash` is persisted, and no subsequent response (including `GET /api/sessions/{id}`) ever returns the token or hash.
- **Exported files (`txt`, `md`, `json`, `srt`):** `GET /api/sessions/{id}/export` never writes files to server disk; output is streamed directly from memory via `StreamingResponse` with `Cache-Control: no-store`.
- **User accounts and persistent IP logs:** There are no user tables or identity profiles. Client IP addresses are never written to the database; they are held transiently in memory inside `SlidingWindowRateLimiter` solely as rate-limiting bucket keys (`ip:<host>`).

---

## 4. Retention Period and Automatic Deletion

- **Retention period:** Configured via the `RETENTION_DAYS` environment variable, defaulting to **`7` days** (`backend/app/db/config.py`, `backend/app/core/config.py`).
- **Purge mechanism (`purge_expired`):** `SessionRepository.purge_expired_sessions()` hard-deletes (`DELETE` + database `ON DELETE CASCADE`) only sessions where `status = 'finished'` and `ended_at <= (UTC now - RETENTION_DAYS)`.
- **CLI command:**
  ```powershell
  cd backend
  python -m app.cli purge_expired --dry-run
  python -m app.cli purge_expired
  ```
- **Important technical note:** There is no built-in background scheduler running inside the FastAPI process; an external `cron`, `systemd timer`, or Kubernetes `CronJob` must invoke `purge_expired` periodically. Sessions that were never finished (`created` or `active`, `ended_at IS NULL`) are excluded from this `ended_at`-based purge. See [0001-data-retention-and-hard-delete.md](decisions/0001-data-retention-and-hard-delete.md) for the design rationale.

---

## 5. User Deletion Flow and How to Use It

The client that created a session can permanently delete the session and all associated transcript segments at any time by passing the `session_token` received from `POST /api/sessions` in the `X-Session-Token` HTTP header:

- **Endpoint:** `DELETE /api/sessions/{session_id}` (`backend/app/api/sessions.py`)
- **Authorization:** `require_session_owner` (`backend/app/api/dependencies.py`) verifies `X-Session-Token` against `token_hash` in constant time (`hmac.compare_digest`). Missing or invalid tokens return `403 SESSION_FORBIDDEN`.
- **Deletion behavior:**
  - The first valid request permanently deletes the session and all segments via `ON DELETE CASCADE` (with `PRAGMA foreign_keys=ON` enabled on SQLite connections) and returns `204 No Content`.
  - A second request with the same `session_id` and token returns `404 SESSION_NOT_FOUND` because the resource no longer exists.
- **Example command:**
  ```bash
  curl -i -X DELETE \
    -H "X-Session-Token: <session_token>" \
    "http://localhost:8000/api/sessions/<session_id>"
  ```

> **Note:** If a client loses its `session_token`, it cannot manually delete the session via the API; once finished, the session will still be deleted by `purge_expired` after `RETENTION_DAYS`.

---

## 6. Secret Management

### Local Development

1. Copy the root template to create your personal `.env` file (`.env` and `.env.*` are excluded in `.gitignore` and must never be committed):
   ```powershell
   Copy-Item .env.example .env
   ```
2. Replace `APP_SECRET_KEY` in `.env` with a local secret. When selecting an external ASR/MT provider (`ASR_PROVIDER` or `MT_PROVIDER` set to anything other than `local` or `mock`), configure `ASR_API_KEY` / `MT_API_KEY`.
3. At startup (`backend/app/core/config.py`), if a required secret is missing, the backend halts immediately with `ConfigurationError`. `SecretStr`, `masked_database_url()`, and `__repr_args__()` keep API keys and database passwords redacted in `str(settings)`, `repr(settings)`, and `public_summary()`.

### Staging and Production Rules

- When `APP_ENV=staging` or `APP_ENV=production`:
  - `APP_SECRET_KEY` must be at least 16 characters and must not start with placeholder prefixes (`change-me`, `replace-me`, `your-`, `example`, `dummy`, `placeholder`).
- Across **all** environments (including `development` and `test`), `"*"` in `CORS_ORIGINS` is rejected at startup with `ConfigurationError`.
- In deployed environments, inject secrets via the platform secret manager (GitHub Actions Secrets, Cloud Secret Manager, Docker/Kubernetes Secrets) rather than `.env` files.

### Local Pre-Commit Secret Scanning

`.pre-commit-config.yaml` configures `detect-private-key`, `check-added-large-files`, `check-merge-conflict`, `gitleaks`, and `detect-secrets`:

```powershell
pip install pre-commit
pre-commit install
pre-commit run --all-files
```

Manual local scan with `detect-secrets`:

```powershell
.venv\Scripts\detect-secrets scan --all-files --exclude-files '(\.venv|\.pytest_cache|__pycache__)'
```

### GitHub Actions Secret Scanning (Coordinated Proposal for R7 — Not Yet Active)

> **Note:** This repository does not yet contain an active workflow under `.github/workflows/`. The YAML snippet below is prepared in coordination with **R7 (CI/CD / DevOps)** for inclusion in `.github/workflows/ci.yml` or `.github/workflows/secret-scan.yml`:

```yaml
name: Secret Scan

on:
  pull_request:
  push:
    branches: [main]

jobs:
  secret-scan:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - name: Checkout repository
        uses: actions/checkout@v4
        with:
          fetch-depth: 0

      - name: Run Gitleaks secret scan
        uses: gitleaks/gitleaks-action@v2
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}

      - name: Run detect-secrets verification
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install detect-secrets and scan tracked files
        run: |
          python -m pip install --no-cache-dir "detect-secrets>=1.5,<2.0"
          python -c "import json, subprocess, sys; out = subprocess.check_output(['detect-secrets', 'scan', '--all-files'], text=True); results = json.loads(out)['results']; print(json.dumps(results, indent=2)); sys.exit(1 if results else 0)"
```

### What to Do If a Secret Is Accidentally Committed

If an API key, database password, or `.env` file is accidentally committed, **deleting it in a follow-up commit is not enough**—it remains in Git history:

1. **Revoke and rotate immediately:** Revoke the leaked `ASR_API_KEY`, `MT_API_KEY`, database password, or `APP_SECRET_KEY` in the provider dashboard and issue a fresh key.
2. **Audit access and billing logs:** Check provider logs for unauthorized usage.
3. **Scrub Git history:** Coordinate with the team to remove the file/string across history using `git filter-repo` (e.g., `git filter-repo --invert-paths --path .env`) or BFG Repo-Cleaner, perform a coordinated `git push --force-with-lease`, instruct teammates to re-sync local clones, and request GitHub PR/cache purge if applicable.
4. **Close the root cause:** Add any missing pattern to `.gitignore` and verify `.pre-commit-config.yaml` hooks are active.

---

## 7. Logging and Error Response Policy

- **Sensitive data filter (`SensitiveDataFilter`):** `create_app()` invokes `install_sensitive_data_filter()`, attaching `SensitiveDataFilter` to the root, `app` (and child loggers), and `uvicorn` loggers/handlers (`backend/app/security/logging_filter.py`).
  - Extra fields such as `original_text`, `translated_text`, `session_token`, `token`, `token_hash`, `authorization`, `x_session_token`, `audio`, `audio_bytes`, `raw_audio`, `api_key`, `app_secret_key`, `asr_api_key`, `mt_api_key`, and `password` are overwritten with `[REDACTED]`.
  - Any `bytes` / `bytearray` / `memoryview` values in log arguments are replaced with `<redacted-bytes len=N>`.
  - Formatted messages are regex-sanitized to redact `Authorization: Bearer ...`, `X-Session-Token: ...`, sensitive `key=value` pairs, and URL credentials (`://<user>:<password>@host`).
- **Allowed log metadata:** Only operational metadata (`session_id`, `segment_id`, `sequence_number`, `status`, `error_code`, `method`, `path`, `duration_ms`, `format`, `srt_track`, `segment_count`, `purged_count`, `cutoff`) is logged.
- **Standard error responses:** `backend/app/api/error_handlers.py` formats all HTTP and domain errors as `{"error_code": ..., "message": ...}`. Unhandled `500` errors return only `INTERNAL_SERVER_ERROR` with a generic message; stack traces and internal paths are never exposed to clients.

---

## 8. Threat Model

| Asset | Threat | Implemented Control |
| --- | --- | --- |
| **Meeting transcripts and session metadata** (`MeetingSession`, `TranscriptSegment`) | Unauthorized party who learns or guesses `session_id` reads transcripts, appends segments, finishes, or deletes the session (IDOR) | Unpredictable UUIDv4 `session_id` + high-entropy `session_token` (`X-Session-Token` header) issued at creation. Only SHA-256 `token_hash` is persisted in DB and verified via constant-time `hmac.compare_digest`; missing/wrong tokens return `403 SESSION_FORBIDDEN`. |
| **`session_token` ownership secret** | Database leak compromising active sessions, or token leakage via logs/responses | Plaintext token is returned only once by `POST /api/sessions`; never returned by `GET /api/sessions/{id}` or any other route; DB stores SHA-256 hash; `SensitiveDataFilter` redacts tokens from logs. |
| **Raw audio** (`UploadFile` audio chunks) | Persistent disk accumulation of audio recordings, memory exhaustion (DoS) via oversized uploads, or invalid file types | Raw audio is never persisted to disk/DB (`in_memory_audio_buffer` processes in memory and closes; `temporary_audio_file` unlinks in `finally`). Enforces `MAX_UPLOAD_MB` (`413`), `MAX_SEGMENT_DURATION_MS` (`422`), non-empty check (`400`), and audio MIME allowlist (`415`). |
| **API availability and abuse** | High-volume request flooding from a single IP or targeting a single session | `RateLimitMiddleware` (`SlidingWindowRateLimiter`) enforces sliding-window limits per client IP (`ip:...`) and per session (`session:...`), returning `429 RATE_LIMIT_EXCEEDED` with `Retry-After`. |
| **Cross-origin browser access (CORS)** | Unauthorized third-party websites calling the API from a user's browser | `CORSMiddleware` restricts origins to `CORS_ORIGINS`, methods to `GET, POST, DELETE, OPTIONS`, headers to `Content-Type, X-Session-Token`, and exposes only `Content-Disposition`. Wildcard `*` fails startup with `ConfigurationError`. |
| **Application logs and error responses** | Leakage of transcript text, API keys, audio bytes, or internal stack traces in logs or HTTP responses | `SensitiveDataFilter` redacts sensitive fields, headers, and `bytes` arguments. `error_handlers.py` normalizes errors to `{"error_code", "message"}` and hides internal tracebacks on `500`. |
| **External API keys and `.env`** (APP_SECRET_KEY, ASR_API_KEY, MT_API_KEY) | Committing secrets to Git or starting insecurely without required secrets | `.gitignore` blocks `.env`, audio, and model files; `.pre-commit-config.yaml` configures `gitleaks` and `detect-secrets`; `Settings` raises `ConfigurationError` on missing or placeholder secrets. |
| **Finished meeting records** | Indefinite retention of old transcripts or orphaned segments after deletion | `DELETE /api/sessions/{id}` and `python -m app.cli purge_expired` (`RETENTION_DAYS=7`) perform hard deletion with `ON DELETE CASCADE`. |

---

## 9. Known Limitations (University Project / MVP Context)

Because this is a university coursework MVP, the following technical limitations exist and must be addressed before any real-world production deployment:

1. **No legal audit or compliance certification:** This document describes implemented engineering controls only and makes no claim of legal compliance.
2. **No user accounts, login, or RBAC:** Access relies solely on the per-session bearer `X-Session-Token`. Anyone possessing that token can access/delete the session; if lost, the creator cannot delete the session via API.
3. **No application-level encryption at rest:** `original_text` and `translated_text` are stored as plaintext in the SQLite/PostgreSQL database; disk encryption is left to the host OS or database infrastructure.
4. **No TLS termination inside FastAPI:** Local development runs over HTTP; deployed environments must place a TLS-terminating reverse proxy (Nginx, Caddy, or cloud load balancer) in front of the API.
5. **No built-in scheduler:** `python -m app.cli purge_expired` must be triggered externally via cron/timer; otherwise expired sessions remain until purged.
6. **Abandoned open sessions are not auto-purged:** `purge_expired` only deletes `status='finished'` records with `ended_at` set; sessions where the user closed the browser without calling `finish` remain `created`/`active`.
7. **SQLite `VACUUM` and external backups:** Logical `DELETE` removes rows, but freed pages inside an SQLite file remain until `VACUUM` runs; external database backups retain deleted data until backup rotation expires.
8. **Single-process in-memory rate limiter:** `SlidingWindowRateLimiter` resets on process restart, is not shared across multiple worker processes/replicas, and sees proxy IPs unless trusted forwarded headers are handled at the proxy boundary.
9. **Regex-based log filter scope:** `SensitiveDataFilter` redacts known key names, headers, and `bytes` args; if a developer logs raw transcript text as an unlabeled free-form string, regex alone cannot distinguish it from ordinary prose (mitigated via code review and `docs/privacy-checklist.md`).
10. **R4 / R5 and R2 integration pending:** External ASR/MT processing details ([Section 2](#2-processing-location-asr-and-mt--to-be-completed-by-r4--r5)) and frontend UI notices must be finalized when those components are integrated.

---

## 10. Code-to-Commitment Traceability Summary

| Safeguard | Implementation / Config File(s) | Verification Test(s) |
| --- | --- | --- |
| Session ownership (`X-Session-Token` + SHA-256 hash) | `backend/app/security/tokens.py`, `backend/app/api/dependencies.py`, `backend/app/models/meeting_session.py`, `backend/app/repositories/session_repository.py` | `backend/tests/test_security_controls.py` |
| Language, MIME, size, empty-file, duration validation | `backend/app/security/validators.py`, `backend/app/api/sessions.py` | `backend/tests/test_security_controls.py` |
| Strict CORS (no `*`, expose `Content-Disposition`) | `backend/app/core/config.py`, `backend/app/main.py` | `backend/tests/test_security_controls.py`, `backend/tests/test_export.py` |
| Per-IP and per-session rate limiting (`429`) | `backend/app/security/rate_limit.py`, `backend/app/main.py` | `backend/tests/test_security_controls.py` |
| No persistent raw audio storage | `backend/app/services/storage/temp_audio.py`, `backend/app/api/sessions.py` | `backend/tests/test_retention_and_deletion.py` |
| Hard delete (`DELETE`) & `RETENTION_DAYS` (`purge_expired`) | `backend/app/repositories/session_repository.py`, `backend/app/cli.py`, `backend/app/db/database.py` | `backend/tests/test_retention_and_deletion.py` |
| In-memory streaming export & `[çeviri başarısız]` marker | `backend/app/services/export/transcript_exporter.py`, `backend/app/api/sessions.py` | `backend/tests/test_export.py` |
| Sensitive log filter & stack-trace-free error responses | `backend/app/security/logging_filter.py`, `backend/app/api/error_handlers.py` | `backend/tests/test_security_controls.py`, `backend/tests/test_retention_and_deletion.py` |
| Secret validation & commit hygiene | `backend/app/core/config.py`, `.gitignore`, `.env.example`, `.pre-commit-config.yaml` | `backend/tests/test_settings_and_secrets.py`, `backend/tests/test_synthetic_dataset.py` |
| Legally safe test data & consent protocol | `data/README.md`, `data/samples/synthetic_meeting_en_tr.json`, `docs/consent-and-recording-protocol.md` | `backend/tests/test_synthetic_dataset.py` |

---

## 11. Short Frontend (R2) Privacy Notice Copy (TR & EN)

The localized UI strings below are ready for R2 to display before microphone access, inside the active session view, and on export/delete controls (`[R4/R5: ...]` should be filled in once the ASR/MT provider choice is finalized):

### Before Requesting Microphone Permission

- **TR:**
  > **Mikrofon Kullanımı Hakkında:** Mikrofonunuz yalnızca siz oturumu başlattığınızda konuşmayı metne çevirmek için kullanılır. Ham ses kaydı sunucuda kalıcı olarak saklanmaz.

- **EN:**
  > **About Microphone Access:** Your microphone is used only while your session is active to transcribe speech. Raw audio is not permanently stored on the server.

### Active Session Privacy Notice

- **TR:**
  > Bu oturumdaki transkript ve çeviri metinleri yalnızca bu tarayıcıya verilen gizli oturum anahtarıyla erişilebilir. Konuşma tanıma ve çeviri işlemi **`[R4/R5: yerel sunucuda / seçilen 3. parti API üzerinde]`** yürütülür; ham ses saklanmaz. Oturum bitirildikten sonra kayıtlar varsayılan olarak 7 gün içinde silinir veya **Oturumu Sil** ile hemen kalıcı olarak kaldırılabilir.

- **EN:**
  > Transcript and translation text in this session can only be accessed with the session token issued to this browser. Speech recognition and translation run **`[R4/R5: locally / via the configured third-party API]`**; raw audio is not stored. After a session finishes, records are deleted after the configured retention period (default: 7 days) or immediately when you click **Delete Session**.

### Export and Deletion Reminder

- **TR:**
  > İndirilen transkript dosyaları cihazınızda saklanır; `[çeviri başarısız]` etiketi taşıyan bölümler işlem hatası oluşan satırları gösterir. **Oturumu Sil** işlemi oturumu ve tüm segmentleri sunucudan kalıcı olarak kaldırır.

- **EN:**
  > Exported transcript files are saved on your device; entries marked `[çeviri başarısız]` indicate segments where processing failed. **Delete Session** permanently removes the session and all of its segments from the server.
