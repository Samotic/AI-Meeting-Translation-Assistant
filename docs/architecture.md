# Backend architecture

The backend is a FastAPI application with thin HTTP routes, Pydantic schemas, a session service, pipeline orchestration, and replaceable ASR, translation and storage contracts. Real mode is the default and has no configured providers; mock adapters require explicit mock mode. The repository is in memory. There is no production database schema or model in this branch.

```mermaid
sequenceDiagram
    participant UI as Frontend
    participant API as FastAPI
    participant Store as Storage
    participant ASR as ASR adapter
    participant MT as Translation adapter
    UI->>API: Upload standalone audio and timing
    API->>Store: Reserve sequence for active session
    API->>ASR: Transcribe audio
    ASR-->>API: Text and session-relative timestamps
    API->>MT: Translate text and language pair
    MT-->>API: Translated text
    API->>Store: Atomically check active and save segment
    API-->>UI: Completed segment or structured error
```

Sequence reservations prevent duplicates, including concurrent requests. Finish is idempotent; delete removes session and transcript. In-flight work cannot save after finish or delete. Memory storage uses a process-local lock; a production storage adapter must provide equivalent atomic transactions across processes. Mock timestamps use supplied timing, not audio analysis. Adapter calls run in threads with timeouts, although a timed-out synchronous call continues in its thread. The backend bounds the multipart request and checks MIME, size and emptiness; real ASR adapters are responsible for decoding and rejecting malformed audio. The required validation declaration is an adapter contract, not a substitute for integration testing. Multipart parsing may spool audio to OS-managed temporary files, which are closed at normal request completion. A WebSocket channel could later provide streaming; the current contract uses HTTP chunks.
