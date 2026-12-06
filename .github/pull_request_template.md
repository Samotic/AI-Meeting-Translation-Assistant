## What does this change?

<!-- One or two sentences. Link the task (T02-T07) or issue. -->

## How was it tested?

<!-- Commands you ran and their result, e.g. `cd backend && pytest -q`, `cd frontend && npm test`. -->

## Privacy and security checklist

- [ ] No raw audio is written to disk, the database or logs (audio stays in memory for one request).
- [ ] No new personal data is stored; if a new column holds personal data, it is listed in `docs/privacy.md` section 3.
- [ ] Every new `/api/sessions/{id}` route checks the `X-Session-Token`, and `DELETE /api/sessions/{id}` still removes the meeting with its transcript and summary.
- [ ] No transcript text, token or API key is written to a log message (`SensitiveDataFilter` is a safety net, not a licence).
- [ ] No secret, `.env` file, API key or private recording is committed; keys are read from environment variables on the backend only.
- [ ] No API key or privileged secret is exposed to browser code (no `VITE_*` secret).
- [ ] Error responses use `{"error_code", "message"}` and do not leak stack traces or provider details.
- [ ] If a cloud provider (e.g. Groq) is added or its use changes, the privacy notice and `docs/privacy.md` section 2 say so.
- [ ] Fake or mock output is clearly labelled and never shown as a real transcript, translation or summary.
- [ ] Tests were added or updated, and no test was removed or weakened to make the suite pass.
- [ ] The documentation states technical controls only and makes no legal compliance claim.
