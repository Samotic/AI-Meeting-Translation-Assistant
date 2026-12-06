# Architecture and Data Model (R6: Data / Storage / Security)

This document describes the database schema, privacy/security design decisions, and Alembic migration infrastructure for the **AI Meeting Translation Assistant** project.

## Database Design Principles

- **Raw audio is never persisted by default:** The schema does not store any audio file paths or raw audio blobs; only session metadata (`meeting_sessions`) and ASR/MT text segments (`transcript_segments`) are stored.
- **Non-predictable primary keys (UUIDv4):** `MeetingSession.id` and `TranscriptSegment.id` are generated as `String(36)` UUIDv4 values rather than sequential integers (reducing enumeration / IDOR risks).
- **Explicit separation of failed segments (`error_code` invariant):** The `ck_transcript_segments_failed_requires_error_code` constraint on `TranscriptSegment` enforces at the database level that `error_code` must be non-empty when `status = 'failed'`, and `NULL` when `status` is `'pending'` or `'success'`. A failed segment can never appear successful.
- **SQLite (MVP) -> PostgreSQL portability:** Models and Alembic migrations contain zero dialect-specific code. When `DATABASE_URL` is unset, local SQLite (`sqlite:///./meeting_assistant.db`) is used by default; switching to PostgreSQL only requires setting `DATABASE_URL`. For SQLite connections, `PRAGMA foreign_keys=ON` is enabled at the engine connection layer so `ON DELETE CASCADE` behaves identically to PostgreSQL.

## Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    MEETING_SESSIONS ||--o{ TRANSCRIPT_SEGMENTS : "contains (ON DELETE CASCADE)"

    MEETING_SESSIONS {
        string id PK "UUIDv4 (36 chars)"
        datetime created_at "UTC timestamp"
        datetime ended_at "Nullable UTC timestamp"
        string source_language "BCP-47 / ISO code (e.g. en, tr)"
        string target_language "BCP-47 / ISO code (e.g. tr, en)"
        string status "Enum: created | active | finished | deleted"
        string token_hash "SHA-256 hex digest (64 chars, nullable)"
    }

    TRANSCRIPT_SEGMENTS {
        string id PK "UUIDv4 (36 chars)"
        string session_id FK "References meeting_sessions.id"
        integer sequence_number "Unique per session, >= 0"
        integer start_ms ">= 0"
        integer end_ms ">= start_ms"
        text original_text "Nullable ASR output"
        text translated_text "Nullable MT output"
        string status "Enum: pending | success | failed"
        string error_code "Required iff status = failed"
        datetime created_at "UTC timestamp"
    }
```

## Constraints and Indexes

| Table | Constraint / Index Name | Type | Purpose |
| --- | --- | --- | --- |
| `meeting_sessions` | `pk_meeting_sessions` | Primary Key (`id`) | UUIDv4 primary key |
| `meeting_sessions` | `ck_meeting_sessions_session_status` | Check (`status IN (...)`) | Restricts values to `created`, `active`, `finished`, `deleted` |
| `meeting_sessions` | `ix_meeting_sessions_status` | Index (`status`) | Fast filtering of active/finished sessions |
| `meeting_sessions` | `ix_meeting_sessions_created_at` | Index (`created_at`) | Chronological listing of sessions |
| `transcript_segments` | `pk_transcript_segments` | Primary Key (`id`) | UUIDv4 primary key |
| `transcript_segments` | `fk_transcript_segments_session_id_meeting_sessions` | Foreign Key (`ON DELETE CASCADE`) | Automatically removes segments when a session is deleted |
| `transcript_segments` | `uq_transcript_segments_session_sequence` | Unique (`session_id`, `sequence_number`) | Guarantees per-session sequence uniqueness and provides a composite unique index on `(session_id, sequence_number)` |
| `transcript_segments` | `ck_transcript_segments_sequence_number_non_negative` | Check (`sequence_number >= 0`) | Prevents negative sequence numbers |
| `transcript_segments` | `ck_transcript_segments_start_ms_non_negative` | Check (`start_ms >= 0`) | Prevents negative start timestamps |
| `transcript_segments` | `ck_transcript_segments_start_ms_lte_end_ms` | Check (`start_ms <= end_ms`) | Enforces valid timestamp ordering |
| `transcript_segments` | `ck_transcript_segments_segment_status` | Check (`status IN (...)`) | Restricts values to `pending`, `success`, `failed` |
| `transcript_segments` | `ck_transcript_segments_failed_requires_error_code` | Check (`status` / `error_code`) | Requires `error_code` for `failed` segments and `NULL` otherwise |
| `transcript_segments` | `ix_transcript_segments_session_id` | Index (`session_id`) | Fast session segment queries and `ON DELETE CASCADE` lookups |
| `transcript_segments` | `ix_transcript_segments_session_status` | Index (`session_id`, `status`) | Filtering successful/failed segments within a session |

> Note: The `uq_transcript_segments_session_sequence` constraint automatically creates a composite unique index on `(session_id, sequence_number)` in both SQLite and PostgreSQL.

## Migration Commands

### Virtual environment setup (first time)

```powershell
python -m venv .venv
.venv\Scripts\pip install -r backend/requirements.txt
```

### Running migrations with default SQLite

From the repository root:

```powershell
.venv\Scripts\alembic -c backend/alembic.ini upgrade head
.venv\Scripts\alembic -c backend/alembic.ini current
```

From inside the `backend/` directory:

```powershell
cd backend
..\.venv\Scripts\alembic upgrade head
```

### Downgrade and schema drift check

```powershell
# Roll back the latest migration
.venv\Scripts\alembic -c backend/alembic.ini downgrade -1

# Reset the entire schema (return to base)
.venv\Scripts\alembic -c backend/alembic.ini downgrade base

# Verify models and migrations are in sync
.venv\Scripts\alembic -c backend/alembic.ini check
```

### Switching to PostgreSQL

Set `DATABASE_URL` in `.env` or your shell environment (requires `psycopg[binary]` to be installed):

```powershell
$env:DATABASE_URL = "postgresql+psycopg://<db_user>:<db_password>@localhost:5432/meeting_assistant"
.venv\Scripts\alembic -c backend/alembic.ini upgrade head
```
