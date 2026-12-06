# Live meeting MVP: how to run and test

Branch `integration/final-live-meeting-mvp` joins every part of the project:

| Part | Source branch | Where |
|---|---|---|
| Website (T02) | `T02-Frontend-Development-and-UI-UX-Design` | `frontend/` |
| Session API (member 3) | `feature/member3-backend-api` | `backend/app/main.py`, `api/sessions.py`, `services/pipeline_service.py` |
| Speech recognition + summary (T04) | `T04-AI-Speech-Recognition-Transcription` | `backend/app/services/asr/`, `services/summary/` |
| Translation (T05) | `T05---AI-Machine-Translation-&-Language-Processing` had no translation code (same commit as T02), so it was written here | `backend/app/services/translation/` |
| Database, security, export (T06) | `T06-Database-Management-Privacy-Export` | `backend/app/main_secure.py`, `api/secure_sessions.py`, `db/`, `repositories/`, `security/` |
| Live pipeline glue | this branch | `backend/app/services/live_adapters.py` |

Flow of one 20 s chunk: browser records a complete file -> `POST /api/sessions/{id}/segments`
-> T04 speech recognition -> T05 translation -> segment returned and shown side by side.
A silent chunk comes back as status `empty` / `NO_SPEECH` and is shown quietly.

## Setup (once)

```
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt -r backend/requirements-mt.txt
cd frontend && npm install && cd ..
```

Offline translation models (needed without a Groq key): see `docs/mt/integration.md`.

Optional `.env` in the repository folder (never commit it):

```
GROQ_API_KEY=your-free-key
```

With a key: Groq for speech and translation, local models as fallback.
Without a key: local Whisper (`base.en`) and local OPUS-MT, fully offline after the first download.
Override with `ASR_PROVIDER` / `MT_PROVIDER` = `groq`, `local` or `mock`.

## Run (two terminals)

```
# terminal 1: API on http://127.0.0.1:8000
cd backend
../.venv/bin/python -m uvicorn app.main:app --port 8000

# terminal 2: website on http://localhost:5173
cd frontend
npm run dev
```

`GET http://127.0.0.1:8000/health` shows which speech and translation providers are active.
`BACKEND_MODE=mock` instead runs the API with labelled fake text and loads nothing.

## Test

```
cd backend && ../.venv/bin/python -m pytest -q        # backend: T04, T05, member 3, T06
cd frontend && npm test && npm run build && npx playwright test
```

Results on 6 Dec 2026 (Apple M5, macOS 26.7.3, Python 3.12, no Groq key):

| Check | Result |
|---|---|
| Backend tests | 263 passed, 4 skipped, 3 failed: T06 tests need `.github/pull_request_template.md`, which was not committed on the T06 branch |
| Frontend unit tests, build, browser tests | 48 passed, build OK, 4 browser tests passed |
| Live meeting in Chrome (recorded English speech as microphone) | English text and Turkish translation per chunk, silence shown as "No speech detected", ~1 s per 20 s chunk |

## Not done yet

- The website uses member 3's API with in-memory storage: meetings are lost when the
  server restarts. T06's database, session tokens, rate limit and export run as a
  separate app (`uvicorn app.main_secure:app`) and still need to be joined into the
  session API (token header in the frontend, shared status names).
- Groq speech and translation were not tested here (no key). The meeting summary
  (T04 prototype) is not connected to the website.
- Privacy: with Groq, audio and text are sent to Groq. `docs/privacy.md` (T06) and the
  Settings page must say so before real meetings.
