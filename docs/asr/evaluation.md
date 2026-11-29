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
