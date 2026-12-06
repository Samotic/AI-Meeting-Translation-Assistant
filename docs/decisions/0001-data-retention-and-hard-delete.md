# ADR-0001: Data Retention Period, Hard Delete, and Raw Audio Policy

- **Status:** Accepted
- **Date:** 2026-12-01
- **Responsible Role:** R6 (Data / Storage / Security)

## Context

The **AI Meeting Translation Assistant** transcribes (ASR) and translates (MT) meeting speech, so stored transcripts may contain sensitive discussion details or personal data. Following technical data-minimization and privacy-by-default engineering principles:

1. Raw audio must not accumulate persistently on the system,
2. When a user deletes a session or the retention window expires, meeting content must be genuinely removed rather than hidden behind a flag, and
3. Application logs must not become a secondary copy of deleted transcript content.

## Decisions

### 1. Default 7-Day Retention Period (`RETENTION_DAYS=7`)

- Finished sessions (`status = 'finished'` and `ended_at IS NOT NULL`) become eligible for automatic cleanup **7 days** after `ended_at` by default.
- The period is configurable via the `RETENTION_DAYS` environment variable (`0` or any positive integer).
- Cleanup is executed via a standalone maintenance CLI (`python -m app.cli purge_expired`) so it can be attached to an external `cron`, `systemd timer`, or Kubernetes `CronJob`.
- **Why 7 days?** It provides a practical post-meeting window for users to review and export transcripts while preventing transcript text from accumulating indefinitely in the database. Ongoing sessions (`created` or `active`, where `ended_at IS NULL`) are considered active and are excluded from this `ended_at`-based purge.

### 2. Hard Delete Instead of Soft Delete (`DELETE` + `ON DELETE CASCADE`)

- Both `DELETE /api/sessions/{id}` and `purge_expired` permanently remove the row from `meeting_sessions` (`DELETE`) rather than keeping a soft-deleted record.
- The `fk_transcript_segments_session_id_meeting_sessions` foreign key constraint (`ON DELETE CASCADE`, enforced on SQLite via `PRAGMA foreign_keys=ON` at the engine connection layer) guarantees that all associated `transcript_segments` rows are deleted in the same transaction.
- **Why not soft delete?** Soft deletion leaves `original_text` and `translated_text` sitting on disk despite appearing deleted to users, increasing data-exposure surface and contradicting data-minimization goals.
- **Idempotency and HTTP Status Codes:** The state transition is idempotent on the data store (after the first deletion, the session and all segments are permanently gone; subsequent calls make zero further DB mutations). At the HTTP layer, the first successful deletion returns `204 No Content`, and subsequent calls return `404 Not Found` (`error_code = "SESSION_NOT_FOUND"`) to clearly signal that the resource no longer exists.

### 3. No Persistent Storage of Raw Audio

- Raw audio is never written persistently to disk by default, and the database schema has no audio path or blob columns.
- Streaming or chunk handling uses either an in-memory buffer (`in_memory_audio_buffer`) or a temporary file context manager (`temporary_audio_file`) that removes the file via `unlink(missing_ok=True)` in a `finally` block even on exceptions.

### 4. Log Hygiene (Never Log Content)

- The repository layer, HTTP routes, CLI tool, and temporary audio helpers log only opaque metadata (`session_id`, `segment_id`, `sequence_number`, `status`, `error_code`, `purged_count`, `cutoff`).
- `original_text`, `translated_text`, and raw audio bytes are never logged at any level (including `DEBUG`).

## Consequences and Future Notes

- **Scheduling example (Linux cron / daily at 03:00):**
  ```cron
  0 3 * * * cd /app/backend && /app/.venv/bin/python -m app.cli purge_expired >> /var/log/amt_purge.log 2>&1
  ```
- In the future, a separate `created_at`-based TTL rule can be added for abandoned sessions left open without `ended_at`.
- If user accounts or audit logs are added later, audit records must store only anonymized event metadata without transcript text.
