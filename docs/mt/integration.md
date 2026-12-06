# Machine translation (T05): English <-> Turkish

Text of one audio chunk in, translated text out. Used by the live meeting
pipeline after T04 speech recognition.

```python
from app.services.translation import get_translator, TranslationError

mt = get_translator()                      # MT_PROVIDER / MT_FALLBACK
result = mt.translate("Good morning, everyone.", "en", "tr", context=previous_text)
result.text        # "Herkese günaydın."
result.provider    # "groq", "local" or "mock"; fallback_from is set after a fallback
# FastAPI: result = await mt.atranslate(...)
```

## Providers

| Provider | Needs | Quality / speed | Notes |
|---|---|---|---|
| `groq` (primary) | `GROQ_API_KEY` (free, same key as T04) | Best; uses meeting context | Model `openai/gpt-oss-120b` (`MT_GROQ_MODEL`). Text is sent to Groq. |
| `local` (offline fallback) | Models prepared once (below) | Good; ~0.2 s per 20 s chunk on an M5 MacBook Air | Helsinki-NLP OPUS-MT tc-big on CTranslate2, CC-BY-4.0. Nothing leaves the machine. |
| `mock` | nothing | none | Returns `[MOCK TR] <text>`; for UI and tests. |

`MT_FALLBACK=local` switches to the offline model when Groq hits its limit,
times out, is unreachable or has no key. Errors about the text itself are not
retried with another provider.

## Offline models (one-time)

```
.venv/bin/python -m pip install -r backend/requirements-mt.txt
.venv/bin/python -m pip install -r backend/requirements-mt-convert.txt   # conversion only
.venv/bin/python scripts/mt/prepare_local_models.py
```

This downloads `Helsinki-NLP/opus-mt-tc-big-en-tr` and `opus-mt-tc-big-tr-en`
and converts them to `model_cache/mt/` (git-ignored, ~230 MB each). PyTorch and
Transformers are needed only for this step and can be uninstalled afterwards.

## Errors

`TranslationError.code`: `EMPTY_TEXT`, `TEXT_TOO_LONG`, `UNSUPPORTED_LANGUAGE_PAIR`,
`MT_FAILED`, `MT_TIMEOUT`, `MT_RATE_LIMITED`, `MT_AUTH_FAILED`, `MT_UNAVAILABLE`.
The session API reports every translation failure to the browser as `MT_FAILED`,
which the frontend already shows with a retry button.

## Known limits

- Translation is per 20 s chunk, so a sentence cut at a chunk border is
  translated in two halves.
- The local model works sentence by sentence (it drops sentences when given
  several at once). Speech without punctuation can be translated less fully.
- Groq quality was not measured: the integration was tested without a key.
  Quality on the FLORES+/FLEURS sets (data/README.md) is still to be measured.
