# AI Meeting Translation Assistant

**SENG 481 — Introduction to Generative AI · Project P01 · Team of seven students**

> [!IMPORTANT]
> **Project status: working MVP on branch `integration/final-live-meeting-mvp`.**
> The sections after "Current state" are the original planning document. Where they differ from the code, the code and the documents linked below are correct.

The AI Meeting Translation Assistant is a web application that captures spoken language during a meeting, transcribes it, translates it into a selected language, displays the original and translated transcripts side by side, and writes an AI summary when the meeting ends.

## Current state (integration branch)

| | |
|---|---|
| Run it | [docs/LIVE_MEETING_MVP.md](docs/LIVE_MEETING_MVP.md): setup, run, tests; works offline without any API key after a one-time model download |
| API | [docs/api.md](docs/api.md) |
| Privacy | [docs/privacy.md](docs/privacy.md): what is stored, where audio is processed (local, or Groq when a key is set) |
| Demo | [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) |

Working: live recording in 5–20 s parts, English ↔ Turkish speech recognition (Whisper: local `faster-whisper` or Groq) and translation (OPUS-MT locally, or Groq), side-by-side transcript, an end-of-meeting summary (Groq or offline Qwen2.5-1.5B, with checks against invented content), meetings stored in a database (SQLite by default) that survive a restart, history, delete, `.txt` export, per-meeting access tokens, rate limiting, a privacy notice before recording, and CI (`.github/workflows/ci.yml`).

```
python3.12 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt -r backend/requirements-mt.txt
cd backend && ../.venv/bin/python -m uvicorn app.main:app      # API on :8000
cd frontend && npm install && npm run dev                       # website on :5173
```

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Project Goals and Scope](#2-project-goals-and-scope)
3. [Proposed System Architecture](#3-proposed-system-architecture)
4. [Proposed Technology Stack](#4-proposed-technology-stack)
5. [Team Structure and Responsibilities](#5-team-structure-and-responsibilities)
6. [User Workflow](#6-user-workflow)
7. [Proposed API Design](#7-proposed-api-design)
8. [Database Architecture](#8-database-architecture)
9. [Planned Repository Structure](#9-planned-repository-structure)
10. [Development Roadmap](#10-development-roadmap)
11. [Acceptance Criteria](#11-acceptance-criteria)
12. [Evaluation Metrics](#12-evaluation-metrics)
13. [Privacy and Security](#13-privacy-and-security)
14. [Risks and Mitigations](#14-risks-and-mitigations)
15. [GitHub Collaboration Workflow](#15-github-collaboration-workflow)
16. [Initial GitHub Issues](#16-initial-github-issues)
17. [Project Status and Future Work](#17-project-status-and-future-work)

---

## 1. Project Overview

In a multilingual meeting, participants who do not share a common language can struggle to follow the discussion and contribute to it. The AI Meeting Translation Assistant aims to reduce that language barrier with a browser-based tool that:

- **Recognizes speech** — converts spoken language into text using Automatic Speech Recognition (ASR).
- **Translates it** — converts the recognized text into the selected target language using Machine Translation (MT).
- **Shows both versions together** — displays the original and translated text side by side, with timestamps, so readers can compare them.
- **Keeps a transcript** — stores the meeting's transcript history so users can review, download, or delete it.

The first release focuses on **English and Turkish** in both directions. ASR and MT are designed as separate, replaceable components, so the team can compare models and swap providers without redesigning the application.

> [!NOTE]
> This document describes a **proposed implementation**, not a completed product. It is based on the team's project blueprint (`SENG481_AI_Meeting_Translation_Assistant_Assignment_Table_Updated.pdf`, version 1.0). The detailed functional requirements, grading rubric, deadline, and permitted tools have not yet been confirmed by the instructor.

---

## 2. Project Goals and Scope

The scope has three tiers. **Only the MVP is required for the first release.** Optional features will be considered only after the MVP works end to end, and only if time and resources allow.

### Minimum Viable Product (MVP) — required

| Area | Requirement |
|---|---|
| Language selection | Select a source and a target language, initially English and Turkish |
| Session control | Start and stop a meeting session |
| Audio capture | Record from the microphone, or record short audio segments |
| Transcription | Convert speech to text |
| Timestamps | Attach timestamps to each transcript segment |
| Translation | Translate English to Turkish and Turkish to English |
| Display | Show original and translated text together |
| Transcript history | Review and download the session transcript |
| Error handling | Handle microphone permission denial, empty audio, network errors, and model failures gracefully |

### Optional features — future enhancements, not required for the MVP

- Near-real-time captions (continuous streaming instead of short segments)
- Automatic language detection
- Additional languages beyond English and Turkish
- Speaker identification (only if feasible)
- Searchable transcripts
- AI-generated meeting summaries
- Action item extraction
- Text-to-speech playback of translated content
- PDF export
- Authentication and saved user meetings

### Out of scope for the first release

- Direct integration with Zoom or Microsoft Teams calls
- Guaranteed simultaneous translation
- Perfect speaker diarization
- Training a large language model from scratch

These items add significant risk and are not necessary to prove the core concept.

---

## 3. Proposed System Architecture

The proposed design is a modular web application. A React frontend in the browser captures audio and displays results. A FastAPI backend validates the audio and coordinates independently testable speech recognition and translation services. A database stores sessions and transcripts.

The first version will send **short audio chunks over HTTPS**. Continuous streaming over WebSocket is a later upgrade, attempted only after the chunk-based pipeline works reliably.

```mermaid
flowchart TB
    subgraph CLIENT["Browser — React Frontend"]
        direction TB
        UI["Meeting interface<br/>language selectors and session controls"]
        MIC["Microphone and audio capture<br/>short audio segments"]
        VIEW["Transcript UI<br/>original and translated text"]
    end

    subgraph SERVER["FastAPI Backend"]
        direction TB
        API["REST API<br/>session and segment endpoints"]
        ORCH["Service orchestration"]
        PRE["Audio validation and preprocessing<br/>format and sample rate"]
        VAD["Voice Activity Detection<br/>optional"]
        ASR["ASR adapter<br/>faster-whisper / Whisper"]
        MT["MT adapter<br/>MarianMT / NLLB / permitted API"]
        SUM["Summarization and action items<br/>optional, post-MVP"]
    end

    DB[("Session and transcript storage<br/>SQLite for MVP, PostgreSQL later")]

    UI --> MIC
    MIC -->|"HTTPS audio chunks and session commands"| API
    API <--> ORCH
    ORCH --> PRE
    PRE --> ASR
    PRE -.->|"optional"| VAD
    VAD -.-> ASR
    ASR -->|"source text and timestamps"| MT
    MT -->|"translated text"| ORCH
    ORCH <--> DB
    API -->|"API response"| VIEW
    API -.->|"WebSocket events, future streaming"| VIEW
    ORCH -.->|"finished transcript"| SUM
    SUM -.->|"summary and action items"| DB

    classDef optional stroke-dasharray: 5 5
    class VAD,SUM optional
```

*Solid lines show the planned MVP path. Dashed lines and dashed boxes show optional or future components.*

### Component responsibilities

| Component | Responsibility | Communicates with |
|---|---|---|
| **Meeting interface** (frontend) | Language selection, session start and stop, microphone permission request, loading and error states | Audio capture; backend REST API |
| **Microphone and audio capture** (frontend) | Records short audio segments in the browser and uploads them for the active session | Backend REST API over HTTPS |
| **Transcript UI** (frontend) | Displays original and translated segments in order, with timestamps and visible error messages | Backend API responses (WebSocket events in the future) |
| **REST API** (backend) | Session lifecycle and segment upload endpoints, request validation, consistent error responses, API documentation | Frontend; service orchestration |
| **Service orchestration** (backend) | Runs each segment through preprocessing, ASR, and MT; assigns order and status; saves results | All backend services; storage |
| **Audio validation and preprocessing** | Rejects empty or invalid audio; converts format and sample rate to what the ASR model expects | ASR adapter |
| **Voice Activity Detection** (optional) | Detects and skips silence before transcription | Preprocessing; ASR adapter |
| **ASR adapter** | Converts speech into source-language text with timestamps | Service orchestration; MT adapter |
| **MT adapter** | Translates recognized text into the target language | Service orchestration |
| **Session and transcript storage** | Persists sessions and transcript segments; supports retrieval, export, and deletion | Service orchestration |
| **Summarization and action items** (optional) | Generates a summary and action items from a finished transcript | Service orchestration; storage |
| **WebSocket channel** (future) | Pushes segment results to the browser as they become ready, for near-real-time captions | Backend to frontend |

### Design principles

- **Swappable AI providers.** ASR and MT each sit behind a small adapter interface: audio in, text and timestamps out; text and a language pair in, translation out. A local model can be replaced by another model or a permitted API without changing the REST API or the frontend.
- **Mockable services.** The same interfaces allow mock ASR and MT services, so frontend, backend, and AI work can proceed in parallel and be tested without loading large models.
- **Chunks before streaming.** Short segments keep the first integration simple. Streaming is a later upgrade, not an assumption.
- **Explicit failure states.** Every segment carries a `status` and, on failure, an `error_code`. A failure is never displayed as a successful translation.
- **Privacy by default.** Raw audio is not stored unless the team explicitly decides it is needed and users are informed (see [Privacy and Security](#13-privacy-and-security)).

### Segment processing data flow

The planned path for a single uploaded audio segment, including failure handling:

```mermaid
flowchart TD
    A["Audio segment uploaded<br/>to the segments endpoint"] --> B{"Audio valid<br/>and not empty?"}
    B -->|"No"| X["Segment marked as failed<br/>with an error_code"]
    B -->|"Yes"| C["Preprocess audio<br/>format, sample rate, optional VAD"]
    C --> D["ASR produces original_text<br/>with start_ms and end_ms"]
    D -->|"ASR error"| X
    D --> E["MT produces translated_text"]
    E -->|"MT error"| X
    E --> F["Save TranscriptSegment<br/>with sequence_number"]
    F --> G["Return original and translated text<br/>to the frontend"]
    X --> H["Return a visible error to the frontend<br/>never shown as a successful translation"]
```

---

## 4. Proposed Technology Stack

| Component | Proposed technology | Rationale and notes |
|---|---|---|
| Frontend | React, TypeScript, Vite | Straightforward UI and state handling |
| Backend | Python, FastAPI | Easy integration with Python AI models; built-in API documentation |
| Speech recognition | faster-whisper / Whisper | Local speech recognition; speed and English/Turkish quality must be verified on the team's hardware |
| Machine translation | MarianMT, NLLB, or a permitted translation API | Final choice after testing English–Turkish quality, memory use, and latency |
| Database | SQLite initially, PostgreSQL later | Keeps persistence simple for the MVP |
| Communication | HTTP chunks initially, WebSocket later | Reduces early integration risk |
| Backend testing | pytest | Standard Python test runner |
| Frontend testing | Vitest | Integrates with the Vite toolchain |
| Continuous integration | GitHub Actions | Repeatable quality gates on every pull request |
| Deployment | Local Docker Compose or documented scripts | Cloud hosting is optional and subject to resource limits |

> [!NOTE]
> **All technology choices are provisional.** They require team testing and approval, and they must comply with the instructor's rules on permitted tools and external APIs. Running ASR and translation models locally can be computationally demanding, so the team will benchmark on available laptops before committing to a model.

---

## 5. Team Structure and Responsibilities

The project is divided into seven ownership areas, one per team member. Each member selects one primary area and is accountable for its deliverable. **Every member also contributes to testing, documentation, and the final demonstration**, regardless of their primary area.

### T01 — Project Management & Integration

- Scope management
- Milestones and GitHub issues
- Pull request coordination
- Team integration
- Final demonstration

**Key deliverable:** approved backlog, weekly progress updates, and an integrated demo checklist.

### T02 — Frontend Development & UI/UX Design

- Responsive meeting interface
- Language selectors
- Microphone controls
- Transcript and translation panels
- Loading and error states

**Key deliverable:** working UI connected to both a mocked and the live API.

### T03 — Backend Development & API Integration

- FastAPI architecture
- Meeting session lifecycle
- Audio upload endpoints
- Service orchestration
- API documentation

**Key deliverable:** documented endpoints and integration tests.

### T04 — AI Speech Recognition & Transcription

- Evaluate ASR models
- Audio conversion and preprocessing
- Speech-to-text integration
- Timestamps
- Transcription accuracy evaluation

**Key deliverable:** reproducible ASR pipeline and test results.

### T05 — AI Machine Translation & Language Processing

- Evaluate translation models
- English–Turkish language support
- Translation service integration
- Error handling
- Translation quality evaluation

**Key deliverable:** translation service and evaluation examples.

### T06 — Database Management, Privacy & Export

- Database schema
- Session and transcript persistence
- Data retention
- Privacy and deletion
- Transcript export

**Key deliverable:** database schema, migrations, and privacy checklist.

### T07 — Testing, Deployment & Performance Evaluation

- Unit and integration testing
- GitHub Actions CI
- Reproducible local setup
- Performance benchmarking
- Deployment and evaluation documentation

**Key deliverable:** passing CI, deployment guide, and evaluation report.

### Team assignment

Assignments have **not** been made yet. This table will be completed once all seven members confirm their roles.

| Task | Responsibility | Team member | GitHub username | Backup reviewer |
|---|---|---|---|---|
| T01 | Project Management & Integration | _To be filled_ | _To be filled_ | _To be filled_ |
| T02 | Frontend Development & UI/UX Design | _To be filled_ | _To be filled_ | _To be filled_ |
| T03 | Backend Development & API Integration | _To be filled_ | _To be filled_ | _To be filled_ |
| T04 | AI Speech Recognition & Transcription | _To be filled_ | _To be filled_ | _To be filled_ |
| T05 | AI Machine Translation & Language Processing | _To be filled_ | _To be filled_ | _To be filled_ |
| T06 | Database Management, Privacy & Export | _To be filled_ | _To be filled_ | _To be filled_ |
| T07 | Testing, Deployment & Performance Evaluation | _To be filled_ | _To be filled_ | _To be filled_ |

### Role selection process

1. Each member opens a GitHub issue titled **"Role preference — Member N"** listing a first and a second choice.
2. Members volunteer first. If more than one person wants the same area, the team resolves it by discussion and documents the decision.
3. Each area is assigned a backup reviewer.
4. Roles are not final until all seven members confirm. The T01 owner then records the agreed ownership in the table above, and in a `CODEOWNERS` file if the team decides to use one.

> The blueprint's role descriptions use the labels R1–R7. They correspond one-to-one to T01–T07 in this README.

---

## 6. User Workflow

The sequence below shows the planned MVP flow for one meeting session, including the main failure paths. Numbered messages correspond to the steps of the user workflow; unnumbered messages are internal calls.

```mermaid
sequenceDiagram
    actor U as User
    participant FE as Browser / React Frontend
    participant BE as FastAPI Backend
    participant ASR as ASR Service
    participant MT as MT Service
    participant DB as Storage

    U->>FE: 1. Open the application
    U->>FE: 2. Select source and target languages
    FE->>U: Request microphone permission
    alt Permission denied
        U->>FE: Deny microphone access
        FE-->>U: Show permission error and how to enable the microphone
    else Permission granted
        U->>FE: 3. Grant microphone permission
        U->>FE: 4. Start meeting session
        FE->>BE: POST /api/sessions
        BE->>DB: Create MeetingSession
        BE-->>FE: session_id, languages, status
        loop Each audio segment until the user ends the session
            FE->>FE: 5. Record a short audio segment
            FE->>BE: 6. POST /api/sessions/{id}/segments
            alt Network error or timeout
                FE-->>U: Show network error and offer retry
            else Request received
                BE->>BE: 7. Validate and preprocess audio
                alt Empty or invalid audio
                    BE-->>FE: Failed status with error_code
                else Valid audio
                    BE->>ASR: Transcribe segment
                    ASR-->>BE: 8. original_text with start_ms and end_ms
                    BE->>MT: Translate original_text
                    MT-->>BE: 9. translated_text
                    Note over BE,MT: If ASR or MT fails, the backend returns a failed status<br/>with an error_code instead of a translation
                    BE->>DB: Save TranscriptSegment
                    BE-->>FE: 10. Original and translated text with status
                end
                FE-->>U: 11. Display the result or a clear error message
            end
        end
        U->>FE: 12. End the session
        FE->>BE: POST /api/sessions/{id}/finish
        BE->>DB: Record ended_at and final status
        BE-->>FE: Finalized session metadata
        alt Download transcript
            U->>FE: 13. Download transcript
            FE->>BE: GET /api/sessions/{id}/transcript
            BE->>DB: Read segments in sequence order
            BE-->>FE: Ordered original and translated segments
            FE-->>U: Transcript download
        else Delete transcript
            U->>FE: 13. Delete transcript
            FE->>BE: DELETE /api/sessions/{id}
            BE->>DB: Delete session and its segments
            BE-->>FE: Deletion confirmation
        end
    end
```

### Planned failure handling

| Failure | Detected by | Planned behavior |
|---|---|---|
| Microphone permission denied | Frontend | Show a clear message explaining how to enable the microphone; no audio is recorded |
| Empty or invalid audio | Backend validation | Return a failed status with an `error_code`; the frontend shows the message and lets the user retry |
| Network error or timeout | Frontend | Show a network error and offer to retry the segment |
| ASR or MT model failure | Backend services | Return a failed status with an `error_code`; the segment is never shown as a successful translation |

The blueprint also allows users to retry or correct individual segments after they are displayed.

---

## 7. Proposed API Design

> [!NOTE]
> These are **proposed contracts for team discussion**. No endpoint has been implemented. T03 owns the API design, with review from T02, T04, T05, and T06. The final contract will be documented in `docs/api.md`.

| Method | Route | Purpose | Expected result |
|---|---|---|---|
| `POST` | `/api/sessions` | Create a meeting session | `session_id`, languages, status |
| `POST` | `/api/sessions/{id}/segments` | Upload and process an audio segment | `segment_id`, transcript, translation, timestamps |
| `GET` | `/api/sessions/{id}` | Retrieve session metadata | Session status and languages |
| `GET` | `/api/sessions/{id}/transcript` | Retrieve ordered transcript segments | Original and translated segments in order |
| `POST` | `/api/sessions/{id}/finish` | Finish a session | Finalized session metadata |
| `DELETE` | `/api/sessions/{id}` | Delete session data | Confirmation, or not found |

### Proposed segment response fields

| Field | Description |
|---|---|
| `segment_id` | Unique identifier of the transcript segment |
| `session_id` | Meeting session the segment belongs to |
| `sequence_number` | Position of the segment within the session; used to display segments in order |
| `start_ms` | Segment start time in milliseconds (proposed: relative to the start of the session) |
| `end_ms` | Segment end time in milliseconds |
| `source_language` | Language of the spoken audio |
| `target_language` | Language of the translation |
| `original_text` | Text recognized by ASR |
| `translated_text` | Text produced by MT |
| `status` | Processing outcome of the segment |
| `error_code` | Machine-readable failure reason; empty when processing succeeds |

### Open contract decisions

- Exact data types, allowed `status` values, and the list of `error_code` values. At minimum, error codes should cover empty or invalid audio, ASR failure, translation failure, and an unknown session.
- The request format for audio uploads and the audio formats accepted from each supported browser.
- FastAPI can generate interactive OpenAPI documentation from the code; the team plans to use it alongside `docs/api.md`.

---

## 8. Database Architecture

The MVP is planned to use SQLite, with PostgreSQL as a later option. Two core entities are proposed.

### MeetingSession

| Field | Purpose |
|---|---|
| `id` | Unique session identifier |
| `created_at` | When the session was created |
| `ended_at` | When the session was finished; empty while it is active |
| `source_language` | Language spoken in the meeting |
| `target_language` | Language of the translation |
| `status` | Lifecycle state of the session |

### TranscriptSegment

| Field | Purpose |
|---|---|
| `id` | Unique segment identifier |
| `session_id` | Reference to the parent `MeetingSession` |
| `sequence_number` | Order of the segment within its session |
| `start_ms` | Start time of the segment in milliseconds |
| `end_ms` | End time of the segment in milliseconds |
| `original_text` | Recognized text from ASR |
| `translated_text` | Translated text from MT |
| `status` | Processing outcome of the segment |
| `created_at` | When the segment was stored |

### Relationship

A `MeetingSession` has **zero or more** `TranscriptSegment` records, and each segment belongs to **exactly one** session through `session_id`. Segments are ordered by `sequence_number`; the team should make `(session_id, sequence_number)` unique so that ordering is unambiguous. Deleting a session deletes all of its segments, which supports the privacy requirement for transcript deletion.

The source and target languages are stored on the session, and the API includes them in each segment response. Whether `error_code` is also stored on failed segments is an open decision for T06 and T03.

```mermaid
erDiagram
    MeetingSession ||--o{ TranscriptSegment : contains
    MeetingSession {
        string id PK
        datetime created_at
        datetime ended_at
        string source_language
        string target_language
        string status
    }
    TranscriptSegment {
        string id PK
        string session_id FK
        int sequence_number
        int start_ms
        int end_ms
        text original_text
        text translated_text
        string status
        datetime created_at
    }
```

*Data types in the diagram are indicative only; T06 will define the final schema and migrations.*

### Optional future entities

| Entity | Possible purpose |
|---|---|
| `User` | Authentication and saved meetings |
| `AudioAsset` | Stored audio, only if the team explicitly decides to keep audio and users are informed |
| `Summary` | AI-generated summary of a finished session |
| `ActionItem` | Action items extracted from a session transcript |

---

## 9. Planned Repository Structure

> [!NOTE]
> This is a **proposed layout only**. At present, the repository contains only `README.md` and `.gitignore`. Each folder will be created by its owners when the corresponding work begins.

```text
ai-meeting-translation-assistant/
├── frontend/                   # React + TypeScript + Vite user interface
├── backend/
│   ├── app/
│   │   ├── api/                # FastAPI routes
│   │   ├── services/
│   │   │   ├── asr/            # Speech recognition adapter
│   │   │   └── mt/             # Machine translation adapter
│   │   └── models/             # Data models
│   └── tests/                  # Backend tests (pytest)
├── docs/
│   ├── architecture.md
│   ├── api.md
│   ├── requirements.md
│   ├── privacy.md
│   ├── evaluation.md
│   ├── setup.md
│   ├── user-guide.md
│   └── decisions/              # Architecture decision records
├── .github/
│   └── workflows/              # GitHub Actions CI
├── .env.example                # Variable names with placeholder values, no real secrets
├── README.md
├── .gitignore
└── docker-compose.yml          # Only if Docker is adopted
```

### Planned documentation

| Document | Owner area | Contents |
|---|---|---|
| `README.md` | T01 + T07 | Overview, features, demo, prerequisites, quick start, team, and license |
| `docs/requirements.md` | T01 + all members | User stories, scope, acceptance criteria, and assumptions |
| `docs/architecture.md` | T03 + T04 + T05 | Component diagram, data flow, technical choices, and limitations |
| `docs/api.md` | T03 | Endpoints, schemas, errors, and examples |
| `docs/setup.md` | T07 | Environment, models, run and test commands, and troubleshooting |
| `docs/privacy.md` | T06 | Microphone use, retention, deletion, providers, and secrets |
| `docs/evaluation.md` | T04 + T05 + T07 | Test cases, model comparison, metrics, and results |
| `docs/user-guide.md` | T02 | Starting and stopping a meeting; viewing and exporting transcripts |

---

## 10. Development Roadmap

The project follows the blueprint's four-sprint plan. **Sprint durations are flexible, and no calendar dates will be set until the official submission date is confirmed by the instructor.**

| Sprint | Deliverables | Exit criterion |
|---|---|---|
| **1 — Foundation** | Repository setup, role selection, requirements, UI wireframes, backend skeleton, ASR and MT feasibility testing | All seven members can run the project, and baseline ASR and MT options have been tested |
| **2 — MVP Pipeline** | Audio upload, ASR adapter, translation adapter, session API, basic transcript interface | One spoken English sentence is transcribed and translated into Turkish end to end |
| **3 — Reliability** | Timestamps, saved transcripts, error handling, unit and integration testing, UI improvements | Repeatable demo, documented API, and tested failure paths |
| **4 — Finalization** | Quality evaluation, latency benchmarking, bug fixes, documentation, presentation, final release | Working demo, evaluation report, and tagged GitHub release |

---

## 11. Acceptance Criteria

The MVP will be considered complete when all of the following checks pass. **None of these criteria has been met yet**; each box will be checked only after it has been verified in the integrated application, with test evidence.

- [ ] Microphone access and recording work in a supported browser.
- [ ] At least one English-to-Turkish test succeeds on representative speech.
- [ ] At least one Turkish-to-English test succeeds on representative speech.
- [ ] Original and translated segments appear in the correct order.
- [ ] Sessions can be started, stopped, inspected, and exported.
- [ ] Errors are clearly visible and never appear as successful translations.
- [ ] Setup steps are reproducible on a teammate's computer.
- [ ] Automated checks pass.

---

## 12. Evaluation Metrics

| Dimension | Metric | Planned method |
|---|---|---|
| ASR quality | Word Error Rate (WER) | Compare ASR output with reference transcripts of test phrases; use manual comparison where no reference exists |
| Translation quality | Bilingual human review; optional BLEU or chrF | Bilingual reviewers assess sample translations and categorize errors; BLEU or chrF only if reference translations exist |
| Latency | Median and 95th-percentile (p95) processing time | Time from the end of an audio segment to the displayed translation |
| Reliability | Success rate | Successful segments divided by attempted segments, with failure categories recorded |
| Usability | Task completion | Whether test users can complete the core tasks: start a session, read the translation, and export the transcript |

**Reporting rules**

- No results exist yet. The team will not promise accuracy or latency targets before benchmarking.
- Every reported result will state the hardware, the test phrases or dataset, and the model versions used.
- Evaluation will use only synthetic speech or speech recorded with explicit consent.
- Results will be published in `docs/evaluation.md`.

---

## 13. Privacy and Security

Recorded speech can contain personal and confidential information. The following principles are planned from the start; T06 owns the detailed policy in `docs/privacy.md`.

- **Microphone consent.** The application will request microphone access clearly, explain why it is needed, and record only after an explicit user action.
- **Processing disclosure.** Users will be told whether their speech is processed locally or sent to a third-party API. If a third-party provider is used, it will be named in the documentation and the interface.
- **Data minimization.** Only the data needed for the features is stored: session metadata and transcript text.
- **No raw audio by default.** Audio segments are processed and then discarded. Audio will be stored only if the team explicitly decides it is necessary and users are informed.
- **Retention and deletion.** A data retention period will be defined, and users will be able to delete a session together with all of its transcript segments.
- **API key protection.** API keys and credentials stay on the backend. They must never appear in source code, in the frontend bundle, or in Git history. Vite exposes any variable prefixed with `VITE_` to the browser, so secrets must never use that prefix.
- **Environment variables.** Secrets are loaded from a local `.env` file, which is excluded by `.gitignore`. A committed `.env.example` will list the required variable names with placeholder values only.
- **Repository hygiene.** No meeting recordings, real transcripts, participant names, or other personal data may be committed to GitHub. This includes issues, pull requests, screenshots, and test fixtures; test audio must be synthetic or explicitly consented.
- **Leaked secrets.** If a secret is ever committed, it must be revoked and rotated immediately. Deleting the commit is not enough.

---

## 14. Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| High transcription or translation latency | Translations lag behind speech and the demo feels unresponsive | Benchmark early on team hardware; use smaller models; process short audio chunks; track median and p95 latency |
| Poor English–Turkish translation quality | Misleading or unusable translations | Test real example sentences in Sprint 1; compare MarianMT, NLLB, and any permitted API; keep the language scope small; use bilingual review |
| Browser audio compatibility | Recording fails or produces formats the backend cannot decode | Use supported recording formats with explicit audio conversion on the backend; test Chrome and Safari early |
| Integration conflicts among seven developers | Broken `main` branch and blocked teammates | Agree on API contracts early; use mock services; require PR reviews; run CI on every PR; integrate frequently |
| Speech privacy concerns | Exposure of personal or confidential speech | Explicit consent; local processing where feasible; minimal retention; no raw audio by default; deletion support |
| Model resource requirements | Models are too slow or too large for team laptops | Benchmark before committing; choose smaller models; document hardware requirements; keep a permitted API as a fallback |
| External API dependency and cost | Outages, rate limits, unexpected cost, or a provider that is not permitted | Confirm permission with the instructor; keep model adapters swappable with a local fallback; keep keys server-side; monitor usage |

---

## 15. GitHub Collaboration Workflow

### Principles

- **Protect `main`.** `main` must always be stable. Changes reach it only through pull requests; nobody pushes unfinished work directly to `main`.
- **One branch per task or feature.** Each branch addresses a single issue.
- **Issues first.** Each deliverable has a GitHub issue with an owner, clear acceptance criteria, and a milestone.
- **Review before merge.** Every pull request needs at least one teammate review before merging.
- **Tests must pass.** Automated checks must pass before merging. CI failures are resolved first.
- **Integrate frequently.** Small changes are merged often rather than saved for the final week.

### Branch naming

| Prefix | Use | Examples |
|---|---|---|
| `feature/` | New functionality | `feature/frontend-meeting-ui`, `feature/asr-service`, `feature/translation-service` |
| `test/` | Test suites and test infrastructure | `test/api-integration` |

Additional prefixes, such as `fix/` or `docs/`, can be adopted by team agreement.

### Pull request process

1. Pick or create a GitHub issue with acceptance criteria.
2. Create a branch from the latest `main`.
3. Commit small, focused changes.
4. Open a pull request that links the issue and includes a short summary, screenshots or logs where appropriate, and test evidence.
5. Request a review from at least one teammate, preferably the area's backup reviewer.
6. Address review comments and make sure all checks pass.
7. Merge into `main` and delete the branch.

### Never commit

- `.env` files, API keys, tokens, or credentials
- Meeting recordings or other audio containing real speech
- Real transcripts, participant names, or other personal data
- Model weights too large for Git
- Generated files such as build outputs, caches, and local databases

### Definition of done

A task is done when its code is on a feature branch, the pull request has been reviewed, the tests pass, the README and relevant documentation are updated, and the feature works in the integrated application.

---

## 16. Initial GitHub Issues

The blueprint proposes the following eight issues to start the project. **These are suggestions only; they have not been created.** When the team creates them, each issue should include an owner, acceptance criteria, and a milestone.

| # | Proposed issue | Proposed owner area |
|---|---|---|
| 1 | Project requirements and role assignment | T01 |
| 2 | UI wireframe and language selector | T02 |
| 3 | FastAPI skeleton and session endpoints | T03 |
| 4 | ASR proof of concept | T04 |
| 5 | Translation proof of concept | T05 |
| 6 | Transcript storage and privacy policy | T06 |
| 7 | CI, testing, and local setup | T07 |
| 8 | End-to-end audio-to-translation integration | T01 + T02 + T03 + T04 + T05 |

---

## 17. Project Status and Future Work

### Current status

The project is in its **planning and architecture phase**. The repository contains only this README and a `.gitignore`. There is no application code, installation procedure, demo, test result, or deployment yet. The architecture and technical choices described above are **proposals pending team confirmation and the instructor's requirements**.

Installation and quick-start instructions will be added once a reproducible local setup exists (owned by T07).

### Open decisions before implementation

- Confirm all seven team members and assign T01–T07 by mutual agreement.
- Confirm the instructor's grading rubric, deadline, expected demo format, and permitted tools, including whether external APIs are allowed.
- Confirm the initial language pair (English and Turkish is proposed).
- Benchmark at least one ASR option and one translation option before fixing the technology stack.
- Set up the GitHub issue board and initial documentation.
- Schedule a weekly integration check and agree on how progress is reported.

### Future work

After the MVP is complete and stable, the team may pursue the optional features listed in [Section 2](#2-project-goals-and-scope), prioritized by value and feasibility.

### License

A license has not yet been selected.

---

*This README is based on the SENG 481 P01 team project blueprint (version 1.0). Team names, roles, technical choices, and deadlines must be confirmed by the team and course staff.*
