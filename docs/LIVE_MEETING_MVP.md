# Live meeting MVP: run, test and known limits

Branch `integration/final-live-meeting-mvp` joins every part of the project into one app:

| Part | Source branch | Where |
|---|---|---|
| Website (T02) | `T02-Frontend-Development-and-UI-UX-Design` | `frontend/` |
| Session API (member 3) | `feature/member3-backend-api` | `backend/app/main.py`, `api/sessions.py`, `services/pipeline_service.py` |
| Speech recognition and summary (T04) | `T04-AI-Speech-Recognition-Transcription` | `backend/app/services/asr/`, `services/summary/` |
| Translation (T05) | The T05 branch had no translation code (same commit as T02), so it was written here | `backend/app/services/translation/` |
| Database, privacy, security (T06) | `T06-Database-Management-Privacy-Export` | `backend/app/db/`, `models/`, `repositories/`, `security/`, `alembic/` |
| Integration | this branch | `services/live_adapters.py`, `services/storage/db_store.py`, `services/summary_service.py`, `summary/local_summarizer.py`, `summary/fallback_summarizer.py` |

How one meeting flows:
1. The browser records 5–20 s parts and sends each to `POST /api/sessions/{id}/segments` with the meeting's token.
2. Speech recognition, then translation, then the part is saved in the database and shown side by side.
3. **End meeting**: the meeting is closed, its duration saved, and the summary is written from the transcript and saved.
4. **History**: lists the meetings this browser created. Opening one shows the transcript, the summary, export and delete.

## Setup (once)

```
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt -r backend/requirements-mt.txt
cd frontend && npm install && cd ..
```

Offline models (needed without a Groq key; downloaded once, kept in `model_cache/`, git-ignored):

| Model | Size | Command |
|---|---|---|
| Whisper `base.en` / `base` (speech) | ~150 MB | downloaded automatically on first use |
| OPUS-MT en↔tr (translation) | ~1.1 GB | see `docs/mt/integration.md` (`scripts/mt/prepare_local_models.py`) |
| Qwen2.5-1.5B-Instruct int8 (summary) | ~1.5 GB | `.venv/bin/python -m pip install -r backend/requirements-mt-convert.txt` then `.venv/bin/python scripts/summary/prepare_local_model.py` |

Optional `.env` in the repository folder (git-ignored; never commit it):

```
GROQ_API_KEY=your-key
```

| Setting | Default |
|---|---|
| No key | Everything runs on the backend computer: local Whisper, OPUS-MT, Qwen summary |
| `GROQ_API_KEY` set | Groq for speech, translation and summary, local models as fallback. **Audio and text are then sent to Groq**; the privacy notice says so |
| `ASR_PROVIDER` / `MT_PROVIDER` / `SUMMARY_PROVIDER` | `groq`, `local` or `mock` to force one; `*_FALLBACK` for a second one |
| `DATABASE_URL` | `sqlite:///./meeting_assistant.db`, relative to `backend/` |
| `REQUIRE_SESSION_TOKEN` | `true` |
| `RATE_LIMIT_PER_MINUTE` | 120 per client IP and per meeting (`.env.example` sets 60) |
| `BACKEND_MODE=mock` | labelled fake text, loads no model |

## Run (two terminals)

```
# terminal 1: API on http://127.0.0.1:8000 (creates/updates the database at start-up)
cd backend
../.venv/bin/python -m uvicorn app.main:app --port 8000

# terminal 2: website on http://localhost:5173
cd frontend
npm run dev
```

`GET http://127.0.0.1:8000/health` shows the active providers and whether a cloud service is used. Demo walkthrough: [DEMO_SCRIPT.md](DEMO_SCRIPT.md). Interface design and what each state of the AI core means: [UI_DESIGN.md](UI_DESIGN.md).

## Automated tests

```
cd backend && ../.venv/bin/python -m pytest -q
cd frontend && npm run typecheck && npm run lint && npm test && npm run build && npx playwright test
```

CI (`.github/workflows/ci.yml`) runs the same commands on every pull request, plus a secret scan. It uses no API key and no downloaded model, so the Groq-live and model-dependent tests skip themselves.

## Real end-to-end tests

`frontend/e2e-real/` drives the real app in Chrome. Chrome plays a WAV file as the microphone. Nothing is mocked except one browser-injected 429 in test 4. Each tag needs the backend in a given configuration; the frontend must be built for that backend:

```
cd frontend
VITE_API_BASE_URL=http://localhost:8770 VITE_SEGMENT_MS=5000 npx vite build --outDir /tmp/dist-real
# serve /tmp/dist-real with an SPA fallback on :5180, start the backend on :8770 with CORS_ORIGINS=http://localhost:5180
E2E_SPEECH=meeting.wav E2E_SILENCE=silence.wav E2E_STATE_DIR=/tmp/e2e-state \
  npx playwright test -c playwright.real.config.ts --grep @local
```

| Tag | Backend configuration |
|---|---|
| `@local`, `@silence`, `@nomic` | `ASR_PROVIDER=local MT_PROVIDER=local SUMMARY_PROVIDER=local` |
| `@after-restart` | the same, after stopping and starting the backend on the same database |
| `@asr-nokey` | `ASR_PROVIDER=groq`, no `GROQ_API_KEY`, no fallback |
| `@mt-nokey` | `ASR_PROVIDER=local MT_PROVIDER=groq SUMMARY_PROVIDER=groq`, no key, no fallbacks |
| `@retry-local` | local again (retries the summary that failed under `@mt-nokey`) |

### Results, 7 Dec 2026

Apple M5, macOS 26.7.3, Python 3.12, Chrome (Playwright), no Groq key. Speech: a 29.6 s English meeting spoken by macOS text-to-speech (Samantha), sent as the microphone in 5 s parts.

| # | Scenario | Result |
|---|---|---|
| 1 | Success: speech → text → translation → end → summary | Passed. Text recognised nearly word for word; Turkish translation correct except where a sentence was split between two 5 s parts. The offline summary named the right decision (release on Friday), the right owners and tasks (Daniel: release notes by Thursday; Maria: check the Android build) and invented nothing |
| 2 | Backend restart | Passed. A new backend process showed the meeting, transcript and summary from the database without generating the summary again |
| 3 | Silence | Passed. Parts shown as "No speech detected", no invented text, summary refused with "no recognised speech". One earlier combined run timed out with no part arriving; the same test then passed alone and in a full combined run. Cause not found |
| 4 | Rate limit | Passed. UI: an injected 429 shows the message and Retry, and Retry gets the text. Server: a real backend with `RATE_LIMIT_PER_MINUTE=5` answered `429 RATE_LIMIT_EXCEEDED` with `Retry-After` and CORS headers |
| 5 | Missing key (`ASR_PROVIDER=groq`, no key) | Passed. Each part shows "Speech recognition is not configured on the server" (`ASR_AUTH_FAILED`, 503), with no retry and no fake text; the privacy notice said Groq would be used |
| 6 | Microphone denied | Passed. Clear message, Start enabled again, no meeting created on the server |
| 7 | Translation failure (`MT_PROVIDER=groq`, no key) | Passed. Original text kept, "Translation failed for this part" with Retry |
| 8 | Summary failure and retry | Passed. `SUMMARY_AUTH_FAILED` shown with Try again, kept after restart; after restarting with the local model, Try again produced the summary |
| 9 | Page refresh during recording | Passed. The meeting and the parts sent so far are kept; History shows it as not finished; **Finish meeting** then **Generate summary** works |
| 10 | Regression | Backend 290 passed, 4 skipped (Groq live ×3, slow local Whisper ×1; the slow test passes when run with real speech). Frontend: typecheck, lint, 61 unit tests, build, 4 demo browser tests passed |

**Not tested: Groq.** No Groq key was available, so Groq speech recognition, translation and summary were not run against the real service. Only their "no key" error paths were (5, 7, 8).

Found and fixed while running these tests:

- The offline summary model invented a whole meeting ("John – send a survey", "next quarter's goals") for an 11-word greeting and for a 55-word goodbye message. Now a transcript under 25 words is not summarised, and statements whose words do not occur in the transcript are removed. If the overview itself is unsupported, nothing is saved (`SUMMARY_UNGROUNDED`). The check removed nothing from real meeting summaries in our tests.
- T06's log filter broke every uvicorn access-log line (`TypeError`); fixed, with a test.
- The offline model sometimes glued the next heading to a bullet (`... on Monday. # Action items`) or used `#` instead of `##`, so action items were listed under Decisions. The parser now recognises those headings; a test uses the real output.

**Update, 10 Dec 2026 (AI core redesign, [UI_DESIGN.md](UI_DESIGN.md)):** backend 292 passed, 4 skipped; frontend typecheck, lint, 87 unit tests, build and 4 demo browser tests passed. One more real meeting was recorded through the redesigned interface with local models (screens checked at desktop and phone width). The real end-to-end suite (`e2e-real`, scenarios 1–9, local models, no Groq key) was re-run on the redesigned site and all 9 tests passed.

## Known limits

- **Groq untested** (no key); see above.
- **Summary quality:** the offline model is small (1.5B). Its summaries of real meetings were correct in our tests, but it sometimes puts an item under the wrong heading (e.g. a task listed as a decision). The grounding check is lexical: it removes unsupported statements, but cannot prove the remaining ones correct. The UI says to check the summary against the transcript.
- **Sentence splitting:** each part is recognised and translated on its own, so a sentence cut by a part boundary is translated in two pieces. Longer parts (`VITE_SEGMENT_MS`, default 20 s) reduce this.
- **Failed translations after the meeting:** a part whose translation failed can be retried only while the meeting is recording; after **End meeting** it stays marked as failed (the original text is kept).
- **Server-side export:** T06's `GET /api/sessions/{id}/export` (txt/md/json/srt) exists only in T06's standalone app (`app.main_secure`). The website exports `.txt` in the browser.
- **Tokens live in one browser:** History shows only meetings created in this browser. Clearing site data loses access; the retention purge (`python -m app.cli purge_expired`, run by cron) still deletes finished meetings.
- **Single process:** the rate limiter and summary lock are per process; run one backend worker.
- **Summary requests are synchronous:** the browser waits up to 15 minutes. If the page is closed, the server still finishes and stores the summary.
