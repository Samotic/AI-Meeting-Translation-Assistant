# Meeting summary service (T04)

> **Owner: T04.** Please ask T04 before changing anything in this folder.

Finished transcript in → English summary with headings out (Markdown):
`# Meeting summary`, `## Overview`, `## Topics discussed` (one `###` per topic),
`## Decisions`, `## Action items` (owner – task – due date), `## Open questions`.

```python
from app.services.summary import get_summarizer, SummaryError

summarizer = get_summarizer()                 # SUMMARY_PROVIDER=groq|mock
result = await summarizer.asummarize(segments)
result.markdown                               # store / show
```

| File | Purpose |
|---|---|
| `base.py` | `SummaryResult`, `SummaryError` + codes, input handling (`transcript_lines`), interface |
| `groq_summarizer.py` | Groq chat model (free tier): one request, or parts + merge for long meetings; waits for the token limit |
| `mock_summarizer.py` | summary-shaped text without AI, for building UI/API without a key |

- How to use it (T03, T06, T02): `docs/asr/integration.md`, section 9
- Measured quality and time: `docs/asr/evaluation.md`
- Tests: `python -m pytest backend/tests/summary` (offline)
- Command line: `python scripts/asr/summarize_meeting.py transcript.txt`
