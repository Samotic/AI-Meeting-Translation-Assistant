# Frontend — AI Meeting Translation Assistant

**Owner:** T02 — Frontend Development & UI/UX Design
**Stack:** React 19 · TypeScript (strict) · Vite · Tailwind CSS v4 · React Router · Lucide icons · Vitest · Testing Library · Playwright

The web interface for the meeting translator: choose a spoken language and a
target language, record the microphone, send audio to the backend in short
parts, and show the original and translated text side by side. Finished
meetings can be reviewed and exported as a UTF-8 text file.

> **Status (1 Dec 2026):** the backend API (T03) does not exist yet. The UI
> works against the endpoints proposed in the root README (section 7) and
> follows the ASR rules in `docs/asr/integration.md` (T04). Until the backend
> is available, use **demo mode**, which is clearly labelled in the UI.

---

## Quick start

Requires Node.js 20 or newer.

```bash
cd frontend
npm install
cp .env.example .env      # optional: change the backend URL here

npm run dev:mock          # demo mode: simulated results, no backend needed
npm run dev               # real mode: talks to VITE_API_BASE_URL
```

Open http://localhost:5173. The microphone only works on `localhost` or
`https://` pages.

### Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Dev server using the real backend |
| `npm run dev:mock` | Dev server in demo mode (6-second parts) |
| `npm run build` | Type-check and build to `dist/` |
| `npm run typecheck` | TypeScript only |
| `npm run lint` | Oxlint |
| `npm test` | Unit and component tests (Vitest, jsdom) |
| `npm run test:e2e` | Browser tests (Playwright, Chrome fake microphone, demo mode). Run `npx playwright install chromium` once first. |

### Environment variables (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000` | FastAPI backend, no trailing slash |
| `VITE_API_MODE` | `real` | `real` or `mock` (demo adapter) |
| `VITE_SEGMENT_MS` | `20000` | Length of each recorded audio part (T04 chose 20 s) |

Everything prefixed with `VITE_` ends up in the browser bundle. **Never put API
keys here**; they belong to the backend only.

---

## Real mode vs. demo mode

| | Real mode | Demo mode |
|---|---|---|
| Microphone | recorded | recorded (level meter is real) |
| Where audio goes | backend `POST /api/sessions/{id}/segments` | nowhere; stays in the tab |
| Text shown | backend ASR + translation results | fixed sample sentences |
| Labelled in UI | backend URL badge | amber **Demo mode** badges on every screen and in exports |

The adapter is chosen once at start-up. If the real backend fails, the UI
shows the error; it never silently switches to demo data.

---

## How recording works

`src/lib/audioRecorder.ts`

1. The microphone is requested only after the user presses **Start recording**.
2. One `MediaRecorder` is started per part and stopped after `VITE_SEGMENT_MS`.
   Each part is therefore a **complete, standalone file** (WebM/Opus in
   Chrome/Firefox, MP4/AAC in Safari), as `docs/asr/integration.md` requires.
   `MediaRecorder.start(timeslice)` is deliberately not used.
3. Each part is uploaded without waiting, so recording continues while earlier
   parts are processed.
4. Pause stops the current part (it is still sent) and stops the clock;
   timestamps exclude paused time.
5. **End meeting** stops the microphone, sends the last part, waits for every
   upload to settle, then calls `finish` once.
6. Leaving the page during a meeting asks for confirmation; closing the tab
   shows the browser's warning. Unmounting releases the microphone, the audio
   graph and pending requests.

The Live Meeting page is a small state machine (`src/lib/meetingMachine.ts`):
`idle → requesting-permission → recording ⇄ paused → stopping → processing → completed`,
plus `error`. Actions that do not fit the current state are ignored, which
prevents double starts, stops and finishes.

---

## API contract used (please confirm, T03)

From the root README section 7 and `docs/asr/integration.md`. All of it lives
in `src/api/realApi.ts`, `src/api/normalize.ts` and `src/types/api.ts`.

| Call | Request | Expected response |
|---|---|---|
| `POST /api/sessions` | JSON `{ source_language, target_language }` | session object |
| `POST /api/sessions/{id}/segments` | multipart: `audio` (file), `chunk_start_ms`, plus `sequence_number`, `duration_ms` | segment object |
| `GET /api/sessions/{id}` | — | session object |
| `GET /api/sessions/{id}/transcript` | — | `[segment]` or `{ segments: [segment] }` |
| `POST /api/sessions/{id}/finish` | — | session object |
| `DELETE /api/sessions/{id}` | — | any 2xx |
| `GET /api/sessions` | — | `[session]` or `{ sessions: [session]}` |

**Session object:** `session_id` (or `id`), `source_language`, `target_language`, `status`, optional `created_at`, `ended_at`, `title`, `duration_ms`.
**Segment object:** the README's proposed fields (`segment_id`, `session_id`, `sequence_number`, `start_ms`, `end_ms`, `source_language`, `target_language`, `original_text`, `translated_text`, `status`, `error_code`), optional `provider`.

Open points for T03:

- **`GET /api/sessions` is not in the README's list.** History and Recent
  meetings need it. Without it (404/405) the UI says history is not available.
- **`sequence_number`** is sent as a form field so results can be ordered and
  retries de-duplicated. FastAPI ignores undeclared form fields, so it is
  harmless if unused.
- **Errors:** the UI reads `error_code` from the JSON body (`{ "error_code": … }`
  or `{ "detail": { "error_code": … } }`) and also accepts a 200 response with
  `status: "failed"`. Codes from T04 (`NO_SPEECH`, `INVALID_AUDIO`,
  `ASR_TIMEOUT`, …) have user-facing texts in `src/lib/segments.ts`.
  `NO_SPEECH` is shown quietly as "No speech detected".
  Retry is offered for `ASR_TIMEOUT`, `ASR_RATE_LIMITED`, `ASR_UNAVAILABLE`,
  `MT_FAILED`, 5xx and network errors.
- **CORS:** the backend must allow the frontend origin (`http://localhost:5173`).

---

## Project structure

```
frontend/
├── e2e/                      Playwright tests (demo mode + fake microphone)
├── src/
│   ├── api/                  typed API layer: real client, demo adapter, response checks
│   ├── components/
│   │   ├── layout/           app shell: sidebar, mobile drawer, mode badge
│   │   ├── meeting/          language controls, transcript panels, visualiser, session list
│   │   └── ui/               button, dialog, toast, empty/loading/error states
│   ├── hooks/                useLiveMeeting (recording + uploads), useAsync
│   ├── lib/                  recorder, state machine, formatting, export, config
│   ├── pages/                Dashboard, Live Meeting, History, Transcript, Settings, 404
│   ├── types/                API types
│   └── routes.tsx
├── .env.example
└── playwright.config.ts
```

---

## Testing

- **Unit:** language selection and swap, state machine transitions, timer and
  duration formatting, segment ordering and de-duplication, export format
  (UTF-8 BOM, Turkish characters), config parsing, API client (multipart
  fields, error codes, network failure, invalid responses), recorder chunking
  with fake `MediaRecorder`.
- **Component:** dashboard empty/unavailable/list states, history error +
  retry, delete confirmation, transcript ordering, microphone permission
  denied, language controls.
- **End-to-end (simulated):** dashboard → new meeting → record → results →
  pause/resume → end → export → transcript, at 1366 px and 375 px wide, plus
  the leave-page confirmation. These use the demo adapter and Chrome's fake
  microphone, so they **do not test real speech recognition or translation**.

Real English → Turkish integration can only be tested once T03's API is
running.

---

## Privacy

- No audio or transcript is written to `localStorage` or any browser storage.
- Audio parts that failed with a retryable error are kept in memory only, so
  the user can retry; they are dropped when the meeting is reset or the page
  is closed.
- The Settings page explains where audio goes in each mode.

## Known limitations

- Backend endpoints are unverified (T03 not implemented yet).
- Real ASR/MT has not been tested end to end.
- Results appear per part (20 s by default), not word by word.
- Leaving the page mid-meeting does not finalise the session on the server.
- Demo sessions live in memory and disappear on reload.
