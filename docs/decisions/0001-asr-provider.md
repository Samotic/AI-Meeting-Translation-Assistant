# 0001 – ASR provider: Groq Whisper with local faster-whisper fallback

- **Status:** accepted (T04); confirmed by the evaluation in `docs/asr/evaluation.md`
  (29 Nov 2026: Groq turbo 5.3% WER in 20 s chunks, 3.2% on whole files; local base.en 10.6% / 6.4%)
- **Date:** 2026-11-29
- **Owner:** T04 – AI Speech Recognition & Transcription

## Context

- The app must turn English meeting speech into a timestamped transcript
  ("take notes like a secretary"). Live captions are not required.
- The browser sends short audio chunks over HTTPS (README §3).
- External APIs are allowed; the solution should be **free** and must not
  need a credit card.
- Demo risk: the internet or an API quota may fail during the presentation.
- Team laptops have no GPU.

## Options considered

| Option | Free part | Card | Notes |
|---|---|---|---|
| **Groq** Whisper large-v3-turbo | free plan, daily quotas (about 20 req/min, 2,000 req/day, 7,200 audio s/hour; per organization) | no | very fast, same Whisper family as the README's plan |
| Deepgram Nova-3 | one-time $200 credit | no | real streaming; credit runs out |
| AssemblyAI | $50 credit | no | credit runs out |
| Cloudflare Workers AI (Whisper) | 10,000 neurons/day (~214 audio min) | no | smaller daily budget |
| ElevenLabs Scribe | unclear (sources disagree) | ? | not verified |
| Google / Azure / Amazon | limited free tiers | yes | card required |
| OpenAI transcription | none | yes | paid |
| Local faster-whisper | free | no | offline, but slower and less accurate on CPU |

## Decision

1. **Primary: Groq `whisper-large-v3-turbo`**, 20-second chunks, `language="en"`,
   `verbose_json` with segment timestamps, previous text as `prompt`.
2. **Fallback: local faster-whisper `base.en`** (`ASR_FALLBACK=local`), used
   automatically on rate limit, timeout, network/provider failure or key problems.
3. **Mock adapter** for tests and for teammates working without a key or model.
4. One adapter interface (`transcribe(audio, language, offset_ms, prompt)`),
   selected by `ASR_PROVIDER`, so providers can be swapped without changing
   the API or the frontend (README design principle "swappable AI providers").

## Consequences

- Free, no card; exceeding the quota returns HTTP 429, never a charge.
- Audio is sent to a third party when Groq is used → must be disclosed (T06, UI).
- Groq quotas are per organization: each developer should use their own key.
- The local fallback needs ~145 MB model download once and is slower on CPU.
- 20 s chunks: transcript text appears ~20 s after speech (acceptable for a
  transcript, not for live captions).
- Licences are all permissive: groq SDK (Apache-2.0), faster-whisper and
  CTranslate2 (MIT), the local model Systran/faster-whisper-base.en (MIT), PyAV (BSD-3-Clause; its
  wheels bundle FFmpeg libraries under LGPL), numpy (BSD), onnxruntime (MIT),
  jiwer (Apache-2.0), python-dotenv (BSD-3-Clause), sounddevice (MIT).

## Revisit if

- Groq changes or removes the free plan, or measured WER is clearly worse than expected.
- The team decides to build live captions (then Deepgram streaming is the first candidate).
- Turkish is added (Groq supports `language="tr"`; local fallback switches to the multilingual model).
