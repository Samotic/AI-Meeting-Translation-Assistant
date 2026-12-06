# ASR evaluation (T04)

> Measured on 29 November 2026 on a team laptop. Raw numbers come from
> `scripts/asr/evaluate.py` (`private/eval/results.json`, not committed).

## Question

Which speech recognition setup should the app use for **English meeting
speech sent in 20-second chunks**, considering accuracy, latency, cost and
availability?

## Setup

| Item | Value |
|---|---|
| Providers | Groq `whisper-large-v3-turbo` (primary), Groq `whisper-large-v3`, local faster-whisper `base.en` (fallback) |
| Modes | **chunked**: 20 s chunks, session offsets, previous text as prompt (as in the app); **full**: whole recording in one request (accuracy upper bound) |
| Test data | 3 scripted English meeting dialogues (`scripts/asr/dialogues/`), 529 reference words in total |
| Audio, human | the 3 dialogues read aloud by one team member (non-native English speaker), with consent, laptop microphone, Windows Voice Recorder (m4a); 67–75 s each. Not committed (README §13) |
| Audio, synthetic | the same dialogues spoken by the Windows TTS voice (sanity check only) |
| Hardware | Windows 11 laptop, Intel CPU (Family 6 Model 186), no GPU used |
| Software | Python 3.14.2, groq 1.7.0, faster-whisper 1.2.1, ctranslate2 4.9.1 (int8), av 19.0.2, numpy 2.5.5, onnxruntime 1.32.0, jiwer 4.0.0 |

## Metrics

- **WER** (word error rate) = (substitutions + deletions + insertions) / reference words,
  computed with `jiwer`, pooled over the files of a group.
- **Normalisation** (applied to reference and output): lower case, punctuation
  removed (apostrophes in words kept), hyphens and slashes to spaces,
  contractions expanded ("I'll" → "i will"), number words 0–20 to digits,
  "ok" → "okay", fillers (um, uh) removed.
- **Latency**: time for one recognition request (one 20 s chunk in chunked
  mode, the whole file in full mode), median and p95. This is the ASR part of
  the README's end-to-end latency; it includes the network round trip for Groq.
- **RTF** (real-time factor) = recognition time / audio duration (< 1 is faster than real time).
- **Reliability**: failed requests and fallback use.

## Results

### Human recordings (main result)

| Provider | Mode | WER | Median latency | p95 latency | RTF | Requests | Failed |
|---|---|---|---|---|---|---|---|
| Groq whisper-large-v3-turbo | **chunked** | **5.3%** | 325 ms | 971 ms | 0.025 | 12 | 0 |
| Groq whisper-large-v3-turbo | full | 3.2% | 742 ms | 830 ms | 0.011 | 3 | 0 |
| Groq whisper-large-v3 | chunked | 4.0% | 496 ms | 1051 ms | 0.036 | 12 | 0 |
| Groq whisper-large-v3 | full | 3.8% | 1290 ms | 1391 ms | 0.019 | 3 | 0 |
| local base.en (CPU) | chunked | 10.6% | 1464 ms | 2160 ms | 0.087 | 12 | 0 |
| local base.en (CPU) | full | 6.4% | 5308 ms | 5594 ms | 0.076 | 3 | 0 |

Per file, Groq turbo chunked: 5.6% / 5.8% / 4.5%; full: 4.4% / 2.9% / 2.3%.

### Synthetic TTS speech (sanity check)

| Provider | chunked WER | full WER |
|---|---|---|
| Groq whisper-large-v3-turbo | 1.1% | 1.3% |
| Groq whisper-large-v3 | 0.6% | 1.7% |
| local base.en | 0.8% | 0.0% |

All 60 Groq requests and 30 local runs succeeded; no rate limit was hit and no fallback was needed.

### Functional checks on the laptop

- 96 offline tests pass; the real local model and real Groq tests pass.
- Groq returns both word and segment timestamps with `verbose_json`; the
  words carry punctuation, so the adapter builds one segment per sentence.
- Example output (human recording, chunked):
  `[00:24.6 - 00:30.6] We still need to save each segment in the database and handle errors properly.`

## Discussion

- **Groq turbo is accurate enough for meeting notes**: about 1 word in 19 is
  wrong in the app's chunked mode, 1 in 31 on whole files. It answers a 20 s
  chunk in about a third of a second, so the transcript appears as soon as
  each chunk arrives.
- **Chunking costs about 2 WER points** for turbo (5.3% vs 3.2%). Most of the
  extra errors are in the last second before a 20 s cut, where a word is cut
  in half or the model invents a short phrase, e.g. "test with Chrome" →
  "test with prompt", "done for today" → "done for the next phase", and an
  extra "I am going to do it" in a pause. Cutting chunks at pauses instead of
  at fixed times would reduce this (future work, needs T02).
- **large-v3 vs turbo**: large-v3 was slightly better in chunked mode (4.0% vs
  5.3%), turbo slightly better on whole files. With 529 words a 1.3-point gap
  is about 7 words, so the difference is not reliable. Turbo stays the
  default (faster, same free-tier limits); `ASR_GROQ_MODEL=whisper-large-v3`
  switches it.
- **Local fallback is usable but clearly worse** (10.6% chunked). It runs
  about 11× faster than real time on the laptop CPU, so it can keep up with a
  live meeting when Groq is unavailable.
- **Prompt style matters**: Whisper copies the writing style of the prompt.
  Before the fix, an unpunctuated previous chunk produced unpunctuated,
  single-segment output for the next chunk. The adapter now always sends a
  punctuated prompt (see `groq_adapter.py`, `build_prompt`).
- **Remaining error types**: contractions, homophones ("side" → "site",
  "cause" → "calls"), small words ("the"). Some deletions appear in every
  provider's output (e.g. "format" in dialogue 1), which suggests the reader
  skipped those words; they are still counted as errors.

## Update, 30 November 2026

Changes after a teammate's macOS test report and the course's request for a
transcript and summary at the end of the meeting. Same laptop, same three
human recordings and TTS samples as above.

### Re-run with the new code: accuracy unchanged

| Provider | Mode | Audio | WER before | WER now |
|---|---|---|---|---|
| Groq whisper-large-v3-turbo | chunked | human | 5.3% | 5.3% |
| Groq whisper-large-v3-turbo | full | human | 3.2% | 3.2% |
| local base.en | chunked | human | 10.6% | 10.6% |
| local base.en | full | human | 6.4% | 6.4% |

- Groq's sentence grouping moved into `segmenting.py` (shared code). Before
  the move, 13 new tests pinned its output, and 3,000 random word lists gave
  identical segments with the old and the new function.
- The local fallback now also returns one segment per sentence: Whisper's own
  segments are split at `.` `?` `!` and the time span is shared out by
  characters. The recognised text is exactly the same as before.
- **Rejected:** word timestamps for the local model. In 20 s chunks they made
  faster-whisper re-decode the end of each chunk: WER 19.7% instead of 10.6%
  (human, chunked), RTF 0.45 instead of 0.08, and repeated phrases (dialogue 2:
  43 inserted words, e.g. "No problem." eight times). On whole files they were
  harmless, but the app uses chunks.

### A 25-minute meeting transcribed after it ends (Groq, free tier)

The three recordings were joined 7 times (21 blocks, 24.9 minutes, 75 chunks
of 20 s) and sent back to back with no pause and no fallback.

| | |
|---|---|
| Chunks transcribed | 75 of 75 (0 failed) |
| Time for the whole meeting | 3.5 minutes |
| HTTP 429 (rate limit) answers | 55, each followed by one retry after 3 s that succeeded |
| Throughput | about 20 chunks per minute = the free tier's 20 requests/minute |
| WER over the 25 minutes | 6.1% (blocks: median ~5%, one block 37.8%, see below) |
| Timestamps | in order, inside the audio; no drift that grows over time (block start differences of 0-3 s come from where the 20 s cuts fall) |

Estimate (combined from the throughput above): a 60-minute meeting takes about
9 minutes when transcribed after it ends; transcribing each chunk as it
arrives uses only 3 requests per minute and is ready when the meeting ends.

The 37.8% block: at 19:58-20:00 Whisper looped at the end of one chunk and
returned repeated, garbled sentences; four of them were timed after the end
of the chunk. Segments that start at or after the end of the audio are now
dropped (`build_result`, `extra["dropped_after_end"]`). This is 1 chunk in 75;
the garbled sentence inside the chunk remains a recognition error.

### Meeting summary (`backend/app/services/summary`)

Groq `openai/gpt-oss-120b`, checked by hand against the scripted dialogues
(final prompts; the input uses short `[mm:ss]` times):

| Transcript | Requests | Tokens | Time | Result |
|---|---|---|---|---|
| dialogue 1-3 (about 70 s each) | 1 each | ~1,100-1,300 | 2.3-2.9 s | topics, tasks and owners match the scripts |
| 25-minute meeting (the 3 dialogues 7 times) | 3 parts + 1 merge | 15,362 | 3.2 min (3.0 min waiting for the 8,000 tokens/minute limit) | complete; see limits below |

The short `[mm:ss]` input times cut the 25-minute run from 22,938 tokens and
4.2 minutes (first version, long times) to 15,362 tokens and 3.2 minutes.

What went wrong and what was changed:

1. **Wrong owner.** The first prompt wrote "Daniel will add the segment
   table"; in the script Emma says it. The transcript has no speaker labels
   and the next line was "Great, Daniel." The prompt now says that a name next
   to a sentence usually addresses someone, and allows an owner only when the
   text says so. After that, the three dialogue summaries had no wrong names
   (e.g. "James - focus on the mobile download button bug - tomorrow").
2. **Repeated items in long meetings.** Merging the notes of the 25-minute
   test first listed 32 action items, the same tasks up to 4 times (the test
   repeats the dialogues). The merge prompt now asks for each item once:
   15 action items.

Still not perfect, in the 25-minute summary:
- one wrong owner again ("Daniel - add segment table and export", said by Emma);
- three tasks listed twice (once with an owner, once "owner not stated");
- two non-decisions under Decisions ("Meeting concluded for the day",
  "Recordings are removed automatically").
The test is a worst case (the same text 7 times), but wrong owners can also
happen in a real meeting because nobody is labelled as speaker. The summary
must be shown as AI-generated and checked; speaker labels (optional for the
course) would fix the owner problem at the source.

### Microphone (`transcribe_demo.py --mic`)

A teammate reported on macOS that the program froze when the recording
stopped and the recording was lost (a PortAudio / Core Audio deadlock). Now
the WAV is written before the stream is stopped, the stop runs with a 3 s time
limit, and a stuck stop no longer blocks the run. Tested on Windows (5 s
recording saved, program exited in 7 s) and with a fake microphone whose stop
never returns. **Not tested on a Mac.**

## How to reproduce

```powershell
pip install -r backend/requirements-asr.txt
# optional synthetic samples (Windows):
powershell -ExecutionPolicy Bypass -File scripts\asr\make_tts_samples.ps1
# recordings: private\recordings\dialogue_1.m4a, dialogue_2.m4a, dialogue_3.m4a
python scripts/asr/evaluate.py --providers groq groq:whisper-large-v3 local
# recompute WER from saved transcripts (no API calls):
python scripts/asr/evaluate.py --rescore private/eval/results.json
```

## Limitations

- Small test set: 3 scripted dialogues, 529 words, one speaker, one
  microphone and room; read speech, not spontaneous conversation with
  overlaps. The numbers show the order of magnitude, not a benchmark.
- Synthetic TTS speech is much easier than real speech; it only shows that
  the pipeline works.
- Groq latency depends on the network and server load at the time of the test.
- English only. Turkish is supported by the code but not evaluated.
