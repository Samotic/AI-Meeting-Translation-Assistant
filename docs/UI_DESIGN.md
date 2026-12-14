# Interface design: the AI core

The website (`frontend/`) uses one visual system built around a circular "AI core". Every animation in it is tied to a real event in the app. This page lists the parts of the design, what drives each state, and what the interface does not do.

How to run it: [LIVE_MEETING_MVP.md](LIVE_MEETING_MVP.md).

## Screens

| Screen | Route | What it shows |
|---|---|---|
| Dashboard | `/` | The core in standby, or "Backend offline" when `GET /health` fails. Meeting statistics and recent meetings come from the saved meetings. |
| Live meeting | `/meeting` | Session setup and privacy notice on the left, the core and the control dock in the middle, system status on the right. Below: original and translated speech, then the summary. |
| Meeting archive | `/history` | Saved meetings with search (it treats ı/i and İ/I as the same letter) and filters: finished, not finished, with summary. |
| Meeting record | `/history/:id` | Transcript, summary, action items, `.txt` and `.md` export, finish a meeting that was left open, delete. |
| Settings | `/settings` | Backend connection, which providers run, privacy. |

On screens narrower than 1280 px the side panels stack under the core. On phones the control dock stays at the bottom of the screen while you scroll.

## Core states

`frontend/src/lib/coreState.ts` works out the state from the meeting phase, the number of parts still being processed and the summary request. It is unit-tested.

| State | Label | When |
|---|---|---|
| standby | SYSTEM READY | No meeting, or a meeting has finished and been saved |
| starting | AWAITING MICROPHONE | The browser is asking for microphone permission |
| listening | LISTENING | The microphone is recording. The waveform and the halo follow the real microphone level (Web Audio `AnalyserNode`) |
| processing | PROCESSING AUDIO | After **End meeting**: the last parts are being processed and the meeting is being saved |
| summarizing | GENERATING SUMMARY | The summary request for the finished meeting is running |
| paused | PAUSED | Recording is paused and the microphone is off |
| error | ATTENTION NEEDED | Starting or saving failed. The message and a retry button appear under the core |

The backend recognises and translates each part in one request, so the interface cannot tell the two steps apart. It does not show a separate "translating" stage. While recording, the core's detail line says "Transcribing and translating 2 parts". A thin ring pulses once each time a translated part arrives.

## Design tokens

Defined in `frontend/src/index.css` (`@theme`):

| Token | Value | Used for |
|---|---|---|
| `bg` / `surface` / `card-hi` | `#060D17` / `#091422` / `#102234` | Page background, panels, raised panels |
| `cyan` / `cyan-hi` | `#65D9FF` / `#39C4FF` | Live signal, original speech, primary actions |
| `teal` | `#78E3CC` | Translation and AI output |
| `ink` / `muted` / `faint` | `#E4F5FF` / `#91AEC2` / `#5D7A8F` | Text |
| `line` / `line-hi` | `#193449` / `#24506B` | Borders |
| `danger` / `warn` / `success` | `#F16D79` / `#F2C46D` / `#6FE0B0` | Stop and error, paused, connected |

Typography: Inter (falling back to the system sans-serif font) for text, and a monospace font for times, IDs and small HUD labels (`.hud-label`). Panels share one glass style (`.surface-card`). Glow is reserved for things that are active: the core while listening and the record or stop control.

## Components

| Component | File |
|---|---|
| `NeuralCore` (SVG rings, ticks, sweep, pulse) | `components/core/NeuralCore.tsx` |
| `AudioReactiveWaveform` (canvas, real microphone) | `components/core/AudioReactiveWaveform.tsx` |
| `SystemStatus` (backend, providers, session, parts) | `components/core/SystemStatus.tsx` |
| `MeetingControls` (control dock) | `components/meeting/MeetingControls.tsx` |
| `TranscriptPanels` (translation workspace) | `components/meeting/TranscriptPanels.tsx` |
| `SummaryPanel`, `ActionItemList` (meeting intelligence) | `components/summary/` |
| `SessionList` (archive rows) | `components/meeting/SessionList.tsx` |
| `AppShell` (navigation, backend connection indicator) | `components/layout/AppShell.tsx` |

### Meeting intelligence (`components/intelligence/`)

- **Summary panel**: short summary, detailed discussion points, then the extracted details (`InsightsView`): decisions with "decided by", proposals that were not agreed, action items with owner, deadline and status, deadlines and dates, unresolved questions and follow-ups. A missing owner or deadline reads "Not stated". Every item has time chips (`EvidenceChips`) that scroll the transcript to the cited part and flash it (`lib/evidence.ts`, `.evidence-flash`; no animation with reduced motion).
- **Language switch** (English / the meeting's other language): the server translates the summary on request; the panel says "Machine-translated from English" and Persian is laid out right to left.
- **PDF report** button (with an optional transcript); disabled in demo mode with the reason in its tooltip.
- **Ask about this meeting** (`AskPanel`): example questions, a conversation with follow-ups, answers with their cited parts (click to see them in the transcript), a clear "Not found in the transcript", a warning when an answer's words are not in its sources, and a note when Groq receives the question.

## Motion, performance, accessibility

- **Animation:** the rings rotate with CSS animations whose speed depends on the state. The waveform is drawn on a canvas, so React does not re-render on every frame. The animation loop stops when the microphone stops or the page is closed. No animation library is used.
- **Reduced motion:** with "reduce motion" turned on in the operating system, the rings stop, other animations are cut to an instant, and the waveform updates only every 400 ms.
- **Screen readers:**
  - the core has a text name, for example "AI core: Listening. Microphone on.";
  - state changes are announced through a live status region;
  - every control has a visible or spoken label.
- **Keyboard:** Space pauses and resumes the recording, and a "Skip to content" link is provided.
- **Dangerous actions:** ending a meeting, leaving a meeting in progress and deleting a meeting each ask for confirmation.

## Not supported, and not shown

- **Speaker names:** the backend does not identify who is speaking, so no speaker names are shown. The system status panel says so.
- **Owners, deadlines and ticked-off tasks:** action items are shown exactly as the summary wrote them, with no added owners or deadlines. The backend stores no completion state, so there are no checkboxes.
- **Streaming:** text arrives once per recorded part (5–20 s), not word by word.
- **Participant list and screen sharing:** these features don't exist, so the dock has no such buttons.
