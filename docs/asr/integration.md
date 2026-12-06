# ASR integration guide (T04)

How the other roles use the speech recognition (ASR) service and the meeting
summary service. Owner of both: **T04**.
Code: `backend/app/services/asr/` and `backend/app/services/summary/`. Please ask
T04 before editing anything in those folders, `backend/tests/asr/`,
`backend/tests/summary/`, `scripts/asr/` or `docs/asr/`.

---

## 0. Most important rule (T02 – frontend)

**Every uploaded audio chunk must be a complete, standalone file.**

`MediaRecorder.start(timeslice)` does **not** produce standalone files: only
the first blob contains the WebM/MP4 header, so every later blob is
undecodable on its own. The backend will answer those with
`INVALID_AUDIO` ("If this is a browser MediaRecorder chunk, ...").

Instead, stop and restart the recorder for every chunk:

```js
// One standalone file per chunk (20 s). Works in Chrome, Firefox and Safari.
function recordChunk(stream, ms = 20000) {
  return new Promise((resolve, reject) => {
    const rec = new MediaRecorder(stream);          // let the browser choose webm/opus or mp4/aac
    const parts = [];
    rec.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
    rec.onstop = () => resolve(new Blob(parts, { type: rec.mimeType }));
    rec.onerror = (e) => reject(e.error);
    rec.start();                                     // no timeslice!
    setTimeout(() => rec.state !== "inactive" && rec.stop(), ms);
  });
}

// Session loop (simplified): send each chunk with its start time in the session.
const sessionStart = performance.now();
while (recording) {
  const chunkStartMs = Math.round(performance.now() - sessionStart);
  const blob = await recordChunk(stream);
  upload(blob, chunkStartMs);                        // do not await: keep recording
}
```

- Chunk length: **20 seconds** (decided for T04: fewer requests, fewer cut words;
  the product is a meeting transcript, not live captions).
- Send `chunk_start_ms` (time since session start) with every upload; the
  backend passes it as `offset_ms`, so timestamps stay correct even if a
  chunk fails.
- Accepted formats: webm/opus (Chrome, Firefox), mp4/aac (Safari), ogg, m4a,
  mp3, wav, flac. Max 25 MB per chunk (20 s is ~0.3 MB).

## 1. T03 – backend

```python
from app.services.asr import ASRError, ErrorCode, get_asr_adapter

asr = get_asr_adapter()   # create once at startup; reads ASR_* env variables


@router.post("/api/sessions/{session_id}/segments")
async def upload_segment(session_id: str, audio: UploadFile, chunk_start_ms: int = Form(...)):
    data = await audio.read()
    prompt = previous_text(session_id)[-600:]    # text of the previous chunk(s); "" for the first
    try:
        result = await asr.atranscribe(          # async: does not block the event loop
            data, language="en", offset_ms=chunk_start_ms, prompt=prompt
        )
    except ASRError as err:
        if err.code == ErrorCode.NO_SPEECH:
            ...  # silent chunk: nothing to store or show (or status "empty")
        else:
            ...  # store/return status="failed", error_code=err.code.value
        ...
    # success: result.text, result.segments (session-relative start_ms/end_ms)
```

**Contract**

| | |
|---|---|
| Call | `transcribe(audio, language="en", offset_ms=0, prompt=None)` / `await atranscribe(...)` |
| `audio` | `bytes`, file path, binary file object |
| Success | `ASRResult` (never empty: no text means `NO_SPEECH` is raised) |
| Failure | raises `ASRError` with `.code` (see table below), `.message`, `.retryable`, `.retry_after_s` |
| `ASRResult` | `text`, `segments[]`, `language`, `offset_ms`, `duration_ms`, `end_ms`, `processing_ms`, `provider`, `model`, `fallback_from`, `fallback_reason`, `to_dict()` |
| `ASRSegment` | `start_ms`, `end_ms`, `text` (ms relative to the **session**, offset already added) |

**Mapping to the README's `TranscriptSegment`** (T03/T06 decide; suggestion):
one row per chunk is simplest: `start_ms = result.segments[0].start_ms`,
`end_ms = result.segments[-1].end_ms`, `original_text = result.text`,
`source_language = result.language`. If finer rows are wanted, store one row
per `ASRSegment`.

Other notes:

- `prompt`: passing the previous text helps Whisper keep names and sentences
  across chunk borders. Optional; 600 characters are enough. Whisper copies
  the prompt's writing style, so for English the Groq adapter only forwards
  previous text that has punctuation and otherwise sends a neutral punctuated
  sentence (without this, Groq returned lower-case text without punctuation in
  our tests).
- Concurrency: `atranscribe` runs in a worker thread. The local model runs
  one chunk at a time per process.
- Local fallback: call `get_asr_adapter().fallback.warm_up()` at startup if you
  want the local model loaded before the first request (only with `ASR_FALLBACK=local`).
- The module does **not** read `.env` itself. Load configuration the way the
  backend does it (e.g. `python-dotenv` or pydantic settings) before calling
  `get_asr_adapter()`.
- Never return `err.message` from `ASR_AUTH_FAILED` to end users; it is for logs.
  No message ever contains the API key.

### After the meeting: timing and Groq limits (measured 30 Nov 2026)

The course asks for the timestamped transcript (and a summary) when the
meeting ends. There are two ways to get there; both work with this module.

Use A: it is also the flow in the project README ("Segment processing data
flow": each uploaded segment is transcribed, translated and saved right away).

| | A. Chunks transcribed as they arrive (recommended) | B. Everything transcribed after the meeting |
|---|---|---|
| Groq requests | 3 per minute (one per 20 s chunk) | as fast as possible, back to back |
| Free-tier limit (20 requests/min) | never reached | reached after ~20 chunks; Groq answers HTTP 429 |
| Transcript ready | right when the meeting ends | a few minutes later |

Measured for B with a 24.9-minute recording (75 chunks, `whisper-large-v3-turbo`,
no fallback): 55 of 75 requests got HTTP 429 first; the Groq SDK waited the
3 s Groq asked for (`retry-after`) and the retry succeeded every time. All 75
chunks were transcribed in 3.5 minutes; 0 failed. Throughput was the free-tier
limit of about 20 chunks per minute, so a 60-minute meeting needs about 9
minutes in mode B. Timestamps stayed correct over the whole 25 minutes (no
drift that grows over time). Script: `private/long_meeting.py` (not committed; results in
`docs/asr/evaluation.md`).

Free-tier limits for `whisper-large-v3-turbo` (console.groq.com/docs/rate-limits,
30 Nov 2026; your own numbers are on the Limits page of your Groq account):
20 requests/minute, 2,000 requests/day, 7,200 audio seconds/hour,
28,800 audio seconds/day. Keep `ASR_GROQ_MAX_RETRIES` at 2 or more for mode B.

Segments: both Groq and the local fallback return **one segment per sentence**
(`segmenting.py`), so the transcript looks the same whichever provider
answered. Groq: from word timestamps, split after `.` `?` `!` and after pauses
over 1 s. Local: Whisper's own segments split at `.` `?` `!`, with the time
span shared out by characters (inner borders are estimates). Word timestamps
were tried for the local model and rejected: in 20 s chunks they made it about
5x slower and repeat phrases (WER 31% instead of 9% on one recording). Segments that Whisper
times after the end of the chunk are dropped (`result.extra["dropped_after_end"]`):
in the 25-minute test, one chunk ended in a loop of repeated, garbled sentences
timed past its end.

For a text export, `format_transcript(segments)` in `chunking.py` gives one
`[mm:ss.s - mm:ss.s] text` line per segment. The summary service takes the
segments directly (section 9).

## 2. Error codes

| `error_code` | Meaning | Retry? | Suggested UI text |
|---|---|---|---|
| `EMPTY_AUDIO` | 0 bytes / no samples | no | "No audio was recorded." |
| `INVALID_AUDIO` | cannot be decoded, no audio stream, over 25 MB | no | "The audio could not be read." |
| `NO_SPEECH` | silent, or nothing recognisable was said | no | (show nothing, or "No speech detected") |
| `ASR_FAILED` | provider rejected the request | no | "Speech recognition failed for this part." |
| `ASR_TIMEOUT` | provider did not answer in time | yes | "Speech recognition is slow, retrying..." |
| `ASR_RATE_LIMITED` | free-tier quota reached (HTTP 429); see `retry_after_s` | yes, later | "Too many requests, please wait." |
| `ASR_AUTH_FAILED` | API key missing or wrong | no (fix config) | "Speech recognition is not configured." |
| `ASR_UNAVAILABLE` | no internet, provider down, local model missing | yes | "Speech recognition is unavailable." |

With `ASR_FALLBACK=local`, the last four (`TIMEOUT`, `RATE_LIMITED`,
`AUTH_FAILED`, `UNAVAILABLE`) are retried automatically with the local model;
`result.fallback_from == "groq"` then tells you it happened.

## 3. Configuration (T07 – please add to `.env.example`)

```dotenv
# Speech recognition (T04)
ASR_PROVIDER=groq            # groq | local | mock
ASR_FALLBACK=local           # none | local   (local = offline Whisper when Groq fails)
GROQ_API_KEY=                # https://console.groq.com/keys  (never commit a real key)
# ASR_GROQ_MODEL=whisper-large-v3-turbo
# ASR_LOCAL_MODEL=base.en    # small.en = more accurate, slower
SUMMARY_PROVIDER=groq        # groq | mock   (meeting summary, section 9; same GROQ_API_KEY)
# SUMMARY_GROQ_MODEL=openai/gpt-oss-120b
```

All variables: `ASR_PROVIDER`, `ASR_FALLBACK`, `GROQ_API_KEY`,
`ASR_GROQ_MODEL`, `ASR_GROQ_TIMEOUT_S` (30), `ASR_GROQ_MAX_RETRIES` (2),
`ASR_LOCAL_MODEL` (base.en), `ASR_LOCAL_DEVICE` (cpu),
`ASR_LOCAL_COMPUTE_TYPE` (int8), `ASR_LOCAL_MODEL_DIR` (HF cache),
`ASR_MOCK_TEXT`, `ASR_SILENCE_DBFS` (-50).
Summary: `SUMMARY_PROVIDER` (groq), `SUMMARY_GROQ_MODEL` (openai/gpt-oss-120b),
`SUMMARY_TPM` (7000 tokens/minute it allows itself; free tier is 8000),
`SUMMARY_TIMEOUT_S` (60), `SUMMARY_MAX_RETRIES` (3).

**Working without a key or model:** `ASR_PROVIDER=mock` returns a fixed text
with realistic timestamps and still validates the audio. Use it to build the
UI, API and translation flow in parallel.

**Groq key:** each developer should use their own free key (limits are per
Groq organization, so one shared key runs out faster). The key stays on the
backend only (never in the frontend, never with a `VITE_` prefix).

## 4. Installation, tests, CI (T07)

```bash
pip install -r backend/requirements-asr.txt   # Python 3.10+, 64-bit; prebuilt wheels only
python -m pytest backend/tests/asr backend/tests/summary   # offline: no network, no key, no model
```

- T03 can include the ASR requirements in the shared file with `-r requirements-asr.txt`.
- No system `ffmpeg` is needed (PyAV bundles it).
- `ASR_RUN_SLOW=1` also runs the real local model (downloads base.en, ~145 MB).
- `ASR_RUN_LIVE=1` also calls the real Groq API, for the ASR and the summary
  (needs `GROQ_API_KEY`; uses quota). Keep both off in CI.
- The tests do not need `backend/__init__.py`, `backend/app/__init__.py`,
  `pytest.ini` or a shared `conftest.py`; they keep working when those are added.

## 5. T05 – translation

Input for MT is `result.text` (or each `segment.text`), language
`result.language` ("en"). The ASR text has punctuation and casing from Whisper.
If T05 needs a different split (sentences), split `result.text`; timestamps
come from `result.segments`.

## 6. T06 – privacy (README section 13)

Please reflect this in `docs/privacy.md` and the UI:

- With `ASR_PROVIDER=groq`, each audio chunk is **sent to Groq** (third-party API)
  as 16 kHz mono WAV. According to Groq's documentation, Groq does not retain
  inference inputs by default; data may be logged for up to 30 days only for
  reliability troubleshooting or abuse investigation. Zero Data Retention can
  be enabled in the Groq console (Data Controls). Source: https://console.groq.com/docs/your-data
- With `local`, audio never leaves the server.
- The ASR module does **not store** audio or transcripts; it only returns text.
- README requires naming the provider in the interface: e.g. "Speech
  recognition: Groq (Whisper) / local Whisper".

## 7. Turkish (later)

`language="tr"` works with Groq out of the box. With the local fallback, a
non-English language automatically switches `base.en` to the multilingual
`base` model (separate download on first use). Evaluation so far covers
English only.

## 8. Tools for trying it

```bash
python scripts/asr/transcribe_demo.py path/to/meeting.webm      # file -> timestamped transcript
python scripts/asr/transcribe_demo.py --mic                      # microphone, Enter to stop
python scripts/asr/evaluate.py                                    # WER / latency report
python scripts/asr/transcribe_demo.py meeting.m4a --out t.txt     # then:
python scripts/asr/summarize_meeting.py t.txt --out summary.md    # summary with headings
```

These are T04 test tools, not part of the app UI.

## 9. Meeting summary (T04)

The course asks for a summary with headings at the end of the meeting. The
project README lists it as `Summary` / "Summarization and action items"
(optional, post-MVP) with no owner; T04 owns it.

Finished transcript in → English Markdown out, always with these headings:
`# Meeting summary`, `## Overview`, `## Topics discussed` (one `###` per topic),
`## Decisions`, `## Action items` (owner – task – due date, `[mm:ss]`),
`## Open questions`. Groq `openai/gpt-oss-120b`, same free `GROQ_API_KEY`.

### T03 – backend (when a session is finished)

```python
from app.services.summary import SummaryError, get_summarizer

summarizer = get_summarizer()          # create once; SUMMARY_PROVIDER=groq|mock


async def make_summary(session_id: str) -> None:      # run as a background task
    segments = load_segments(session_id)               # rows with start_ms + original_text, in order
    try:
        result = await summarizer.asummarize(segments)
    except SummaryError as err:
        save_summary(session_id, status="failed", error_code=err.code.value)
        return                                         # err.retryable -> offer "try again"
    save_summary(session_id, status="ready", markdown=result.markdown, model=result.model)
```

- Call it from `POST /api/sessions/{id}/finish` as a **background task**
  (e.g. FastAPI `BackgroundTasks`) and return at once with
  `summary_status="generating"`. A long meeting takes minutes (below).
- Input: `ASRSegment` objects, rows/dicts with `start_ms` and `text` or
  `original_text`, or transcript text. Only the English original text.
- Failures raise `SummaryError` (never an empty summary):

| `error_code` | Meaning | Retry? |
|---|---|---|
| `EMPTY_TRANSCRIPT` | no text in the session | no |
| `SUMMARY_FAILED` | request rejected, or empty answer | no |
| `SUMMARY_TIMEOUT` | Groq did not answer in time | yes |
| `SUMMARY_RATE_LIMITED` | free-tier limit; `retry_after_s` | yes, later |
| `SUMMARY_AUTH_FAILED` | key missing or wrong | no (fix config) |
| `SUMMARY_UNAVAILABLE` | no internet, Groq down | yes |

- `result.missing_headings` should be empty; if not, the model skipped a
  heading. Show it anyway, or log it.
- No key yet: `SUMMARY_PROVIDER=mock` returns a summary-shaped text
  (clearly marked "MOCK SUMMARY"), so the flow can be built without Groq.

### T06 – storage, privacy

The README's optional `Summary` entity fits: `session_id`, `status`
(generating / ready / failed), `markdown`, `model`, `error_code`, `created_at`.
Privacy: the transcript text is sent to Groq once more for the summary (the
same third party as the ASR); deleting a session should delete its summary.

### T02 – frontend

Show the Markdown as it comes (headings, bullets). While `summary_status` is
`generating`, show "Summary is being prepared"; on `failed`, show a short
message and, if retryable, a "Try again" button. Add a note that the summary
is AI-generated and may contain mistakes.

### T05 – translation (optional)

The summary is in English. Translating it to Turkish is possible with the
translation service, like a segment; Markdown headings should stay as they are.

### Timing, quality, limits

- Short meeting (up to about 8 minutes of speech): 1 request, about 2-3 s.
  Longer: cut into parts of ~9,000 characters, each part becomes notes, the
  notes become the summary; the service waits between requests to stay under
  the free tier's 8,000 tokens/minute (every Groq chat model has this limit,
  30 Nov 2026), which comes to about one request per minute.
- Measured: a 25-minute meeting took 3.2 minutes (3 parts + merge, about
  15,400 tokens, 3 minutes of it waiting). Estimate for 60 minutes: about
  9 requests, about 8 minutes, ~37,000 tokens; with 200,000 tokens/day that is
  about 5 one-hour meetings per day per Groq account.
- The model is told to use only what the transcript says. There are no
  speaker labels, so an owner should be named only when the text says who
  ("James, please focus on it tomorrow"); otherwise "owner not stated".
  This is not perfect (see `docs/asr/evaluation.md`): in long meetings a task
  was once given to the person addressed in the next line, and a few items
  appeared twice. Recognition errors stay (e.g. "test with prompt" for
  "test with Chrome"). Show the summary as AI-generated, to be checked.
- Command line: `python scripts/asr/summarize_meeting.py transcript.txt`
  (`--provider mock` without a key).
