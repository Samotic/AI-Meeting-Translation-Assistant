# PR Privacy & Security Checklist (R6)

Review and check the items below whenever opening or reviewing a Pull Request. Mark applicable items with `[x]`, and explicitly note `N/A` with a brief reason for items that do not apply.

## 1. Data Collection and Data Model
- [ ] Does any new table, column, or API field introduce personal data (name, email, IP, audio, user identifier, etc.)? If so, is it strictly necessary?
- [ ] Have all data model changes been documented in [privacy.md](privacy.md) and [architecture.md](architecture.md)?
- [ ] No real meeting recordings, real personal data, or real transcripts were added to the repository (only synthetic data under `data/samples/` is used).

## 2. Raw Audio and Temporary Files
- [ ] Raw audio is never stored persistently on disk, in the database, or in cloud storage.
- [ ] Audio handling uses only `in_memory_audio_buffer` or `temporary_audio_file` (which deletes the file even when exceptions occur).
- [ ] Upload size (`MAX_UPLOAD_MB`), segment duration (`MAX_SEGMENT_DURATION_MS`), non-empty payload, and audio MIME type checks remain enforced.
- [ ] Export or report generation writes no persistent files to server disk and keeps `Cache-Control: no-store`.

## 3. Deletion Flow and Retention
- [ ] Any new session-related data is covered by `DELETE /api/sessions/{id}` and `ON DELETE CASCADE`.
- [ ] Expired records remain cleanable via `python -m app.cli purge_expired` (`RETENTION_DAYS`).
- [ ] Deletion performs hard deletion rather than leaving text behind under a soft-delete flag.

## 4. Access Control, CORS, and Rate Limiting
- [ ] Any new session-scoped endpoint enforces `require_session_owner` (`X-Session-Token`) and returns `403` when missing/invalid.
- [ ] `session_token` is never persisted in plaintext and never returned in responses other than session creation.
- [ ] CORS configuration does not allow `*` (wildcard) and `RateLimitMiddleware` remains enabled.

## 5. Logging and Error Responses
- [ ] New endpoints, services, or CLI commands never log `original_text`, `translated_text`, `session_token`, raw audio `bytes`, or API keys.
- [ ] `SensitiveDataFilter` covers all new log paths and is verified with automated tests.
- [ ] Error responses follow `{"error_code", "message"}` and never leak stack traces or internal file paths on unhandled exceptions.

## 6. Secrets and Configuration
- [ ] No hardcoded API keys, tokens, or passwords exist in code or tests.
- [ ] Any new environment variable is documented in `.env.example` with a placeholder value only and uses `SecretStr` in `Settings`.
- [ ] `detect-secrets scan` passes with `0` findings and `.env` remains excluded by `.gitignore`.

## 7. Third-Party APIs and Datasets
- [ ] If a new external ASR/MT or cloud API was added, the **Processing Location** table and TR/EN frontend notices in [privacy.md](privacy.md) were updated.
- [ ] If a new open dataset was introduced, its license and citation are documented in [data/README.md](../data/README.md).
