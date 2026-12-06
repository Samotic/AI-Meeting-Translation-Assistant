# Demo script (about 8 minutes)

A step-by-step script for presenting the live meeting MVP. Setup and troubleshooting are in [LIVE_MEETING_MVP.md](LIVE_MEETING_MVP.md).

## Before the demo (10 minutes earlier)

1. Start the backend and the website (two terminals):

   ```
   cd backend && ../.venv/bin/python -m uvicorn app.main:app --port 8000
   cd frontend && npm run dev
   ```

2. Open `http://127.0.0.1:8000/health` and check where processing happens:
   - `"cloud": false`: everything runs on this laptop (local Whisper, OPUS-MT, Qwen summary).
   - `"cloud": true`: Groq is used. Say so during the demo.
3. Open `http://localhost:5173` in Chrome, allow the microphone once, and run a 20-second test meeting. The first run loads the models.
4. Close other apps that use the microphone. Use a headset or a quiet room.

## The demo

| Time | Show | Say |
|---|---|---|
| 0:00 | Dashboard | "This assistant records a meeting, transcribes it, translates it between English and Turkish, and writes a summary when the meeting ends." |
| 0:30 | **Start New Meeting** → privacy notice | "Before the microphone turns on, the app says where the audio is processed. Here it all runs on this laptop / here Groq's cloud service is used. Raw audio is not stored." Tick the box. |
| 1:00 | Type the title "Release planning", keep English → Turkish, press **Start recording** | "The browser asks for the microphone only now." |
| 1:15 | Speak the meeting text below (about 60 seconds) | Point at the two panels as each part appears, every few seconds: original on the left, Turkish on the right. |
| 2:30 | **Pause**, wait, **Resume** | "Pausing stops the microphone; nothing is sent while paused." |
| 3:00 | **End meeting** → confirm | "The last part is processed, the meeting is saved, and the summary is written from the transcript." |
| 3:30 | Summary panel | Read the overview and the action items. "It is labelled AI-generated with the model name. It only uses what was said: statements that are not in the transcript are removed, and a very short meeting is not summarised at all." |
| 4:30 | **Export .txt** | Open the file: both languages with times. |
| 5:00 | **Meeting history** → open the meeting | "Meetings are stored in a database, so they are still here after a restart." Optionally restart the backend now and refresh the page. |
| 6:00 | **Settings** | Where processing happens, what is stored, and that only this browser holds the meeting keys. |
| 6:30 | Delete the meeting from History | "Delete removes the meeting, its transcript and its summary from the server." |
| 7:00 | Questions | |

### Text to read (English → Turkish)

> Good morning everyone. Today we decide when to release version two of the mobile app.
> Testing is finished and all critical bugs are fixed, so we agreed to release on Friday.
> Daniel, can you write the release notes by Thursday? Yes, I will write them by Thursday.
> We still do not know if the Android build is ready. Maria will check the Android build tomorrow.
> The marketing email goes out on Monday after the release. Thank you all, see you next week.

For Turkish → English, swap the languages and read a Turkish text.

## If something goes wrong

| Problem | What to do |
|---|---|
| "Microphone access was blocked" | Click the lock icon in the address bar, allow the microphone, and press Start again. |
| A part says "Speech recognition is not configured on the server" | No Groq key, and ASR_PROVIDER=groq without a fallback. Restart the backend without `ASR_PROVIDER` (local is used). |
| "Translation failed for this part" | The original text is kept. Press **Retry** next to it. |
| Summary failed | Press **Try again**. "Too short to summarise" means fewer than 25 words were recognised. |
| Backend not reachable | Check terminal 1, and that `VITE_API_BASE_URL` points to it. |
| No network during the demo | Without a Groq key everything runs offline. |

Be honest about the limits: speech recognition and translation can make mistakes, and the offline summary model is small (1.5B parameters), so check its summary against the transcript.
