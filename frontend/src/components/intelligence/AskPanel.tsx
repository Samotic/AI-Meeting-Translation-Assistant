import { AlertTriangle, MessageSquareText, SearchX, Send } from 'lucide-react'
import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { ApiError, isAbortError, useApi } from '../../api'
import { showEvidence, sourceTime } from '../../lib/evidence'
import { textDir } from '../../lib/languages'
import type { AskAnswer, AskTurn } from '../../types/api'
import { Button } from '../ui/Button'
import { Spinner } from '../ui/StateViews'

type Entry = { id: number; question: string } & (
  | { kind: 'pending' }
  | { kind: 'answer'; answer: AskAnswer }
  | { kind: 'error'; message: string }
)

const MAX_CHARS = 500
const EXAMPLES = ['What decisions did we make?', 'What tasks were assigned, and to whom?', 'What deadlines were mentioned?', 'What is still unresolved?']

function errorText(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.code === 'AI_REQUEST_LIMIT') return err.message
    if (err.code === 'AI_RATE_LIMITED') return 'The AI service is busy right now. Wait a minute and ask again.'
    if (err.code === 'AI_NOT_CONFIGURED') return 'Questions are not available: no AI model is configured on the server.'
    if (err.code === 'EMPTY_TRANSCRIPT') return 'There is no recognised speech to ask about yet.'
    if (err.code === 'DEMO_UNAVAILABLE') return err.message
    return err.message
  }
  return 'The question could not be answered.'
}

function providerText(a: AskAnswer): string {
  if (a.demo) return 'Demo · not AI'
  const where = a.provider === 'groq' ? 'Groq (cloud)' : a.provider === 'local' ? 'offline model' : a.provider
  return a.model && a.model !== a.provider ? `${where} · ${a.model}` : where
}

function AnswerView({ answer, languages }: { answer: AskAnswer; languages: [string, string] }) {
  if (!answer.found) {
    return (
      <p className="flex items-start gap-2 text-sm text-muted">
        <SearchX aria-hidden className="mt-0.5 size-4 shrink-0" />
        <span>
          <strong className="font-medium text-ink">Not found in the transcript.</strong> Nothing in this meeting answers the question
          {answer.scope === 'retrieved' ? ' (the parts that best matched it were searched)' : ''}. Try other words, or check the transcript.
        </span>
      </p>
    )
  }
  return (
    <div className="space-y-2">
      <p dir="auto" className="text-[15px] leading-relaxed text-ink">
        {answer.answer}
      </p>
      {answer.grounded === false && (
        <p className="flex items-start gap-1.5 text-xs text-warn">
          <AlertTriangle aria-hidden className="mt-0.5 size-3.5 shrink-0" />
          Some words of this answer do not appear in the cited parts. Read the cited text before relying on it.
        </p>
      )}
      <ul className="space-y-1.5" aria-label="Cited transcript parts">
        {answer.citations.map((c) => (
          <li key={c.segment_id}>
            <button
              type="button"
              onClick={() => showEvidence(c.sequence_number)}
              className="group block w-full rounded-lg border border-line/70 bg-surface/60 px-3 py-2 text-start hover:border-cyan/40"
              title="Show this part in the transcript"
            >
              <span className="font-mono text-[10.5px] text-cyan/90">
                #{c.sequence_number} · {sourceTime(c.start_ms)}
              </span>
              <span dir={textDir(languages[0])} className="mt-0.5 block text-sm text-ink/85">
                “{c.text}”
              </span>
              {c.translation && (
                <span dir="auto" className="mt-0.5 block text-xs text-muted">
                  {c.translation}
                </span>
              )}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

/**
 * Questions about this meeting. The server answers only from this meeting's
 * transcript and cites the parts it used; when the transcript has no answer
 * it says so. Follow-up questions get the last few questions as context.
 */
export function AskPanel({ sessionId, source, target, cloud }: { sessionId: string; source: string; target: string; cloud: boolean }) {
  const api = useApi()
  const [question, setQuestion] = useState('')
  const [entries, setEntries] = useState<Entry[]>([])
  const nextId = useRef(1)
  const ctrlRef = useRef<AbortController | null>(null)
  const inputId = useId()
  const busy = entries.some((e) => e.kind === 'pending')
  // English is listed first: it is the side the answer is based on.
  const languages: [string, string] = source === 'en' ? [source, target] : [target, source]

  useEffect(() => () => ctrlRef.current?.abort(), [])

  async function ask(text: string) {
    const q = text.trim().slice(0, MAX_CHARS)
    if (!q || busy) return
    const history: AskTurn[] = entries
      .filter((e): e is Entry & { kind: 'answer' } => e.kind === 'answer')
      .slice(-4)
      .map((e) => ({ question: e.question, answer: e.answer.answer ?? '' }))
    const id = nextId.current++
    setEntries((list) => [...list, { id, question: q, kind: 'pending' }])
    setQuestion('')
    const ctrl = new AbortController()
    ctrlRef.current = ctrl
    try {
      const answer = await api.ask(sessionId, q, history, ctrl.signal)
      setEntries((list) => list.map((e) => (e.id === id ? { id, question: q, kind: 'answer', answer } : e)))
    } catch (err) {
      if (isAbortError(err)) return
      setEntries((list) => list.map((e) => (e.id === id ? { id, question: q, kind: 'error', message: errorText(err) } : e)))
    }
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    void ask(question)
  }

  return (
    <section aria-label="Ask about this meeting" className="surface-card p-5 sm:p-6">
      <header className="flex items-center gap-3">
        <span className="grid size-9 place-items-center rounded-xl border border-cyan/30 bg-cyan/10 text-cyan">
          <MessageSquareText aria-hidden className="size-4" />
        </span>
        <div>
          <p className="hud-label">Transcript Q&amp;A</p>
          <h2 className="text-base font-semibold">Ask about this meeting</h2>
        </div>
      </header>

      {entries.length === 0 && (
        <div className="mt-4 flex flex-wrap gap-2">
          {EXAMPLES.map((ex) => (
            <button key={ex} type="button" onClick={() => void ask(ex)} className="rounded-full border border-line px-3 py-1 text-xs text-muted hover:border-cyan/40 hover:text-ink">
              {ex}
            </button>
          ))}
        </div>
      )}

      <ol className="mt-4 space-y-4" aria-live="polite">
        {entries.map((e) => (
          <li key={e.id} className="enter-up space-y-2">
            <p dir="auto" className="ms-auto w-fit max-w-[85%] rounded-2xl rounded-ee-sm border border-cyan/25 bg-cyan/[0.07] px-3 py-2 text-sm text-ink">
              {e.question}
            </p>
            <div className="rounded-2xl rounded-es-sm border border-line/70 bg-card/60 px-4 py-3">
              {e.kind === 'pending' && (
                <p role="status" className="flex items-center gap-2 text-sm text-muted">
                  <Spinner /> Searching the transcript…
                </p>
              )}
              {e.kind === 'error' && (
                <p role="alert" className="flex items-start gap-2 text-sm text-rose-200">
                  <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-danger" />
                  <span>{e.message}</span>
                  <button type="button" onClick={() => void ask(e.question)} className="ms-auto shrink-0 text-xs font-medium text-cyan hover:underline" disabled={busy}>
                    Ask again
                  </button>
                </p>
              )}
              {e.kind === 'answer' && (
                <>
                  <AnswerView answer={e.answer} languages={languages} />
                  <p className="mt-2 text-[10.5px] text-faint">{providerText(e.answer)}</p>
                </>
              )}
            </div>
          </li>
        ))}
      </ol>

      <form onSubmit={submit} className="mt-4 flex items-end gap-2">
        <div className="min-w-0 flex-1">
          <label htmlFor={inputId} className="sr-only">
            Your question about this meeting
          </label>
          <input
            id={inputId}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={MAX_CHARS}
            dir="auto"
            placeholder={entries.length ? 'Ask a follow-up question…' : 'e.g. What did the team say about the database?'}
            className="h-11 w-full rounded-xl border border-line bg-surface/70 px-3 text-sm text-ink placeholder:text-faint hover:border-line-hi"
          />
        </div>
        <Button type="submit" variant="primary" disabled={busy || !question.trim()} icon={<Send aria-hidden className="size-4" />}>
          Ask
        </Button>
      </form>
      <p className="mt-2 text-xs text-faint">
        Answers come only from this meeting’s transcript and cite the parts they use. They can still be wrong; check the cited text.
        {cloud ? ' Your question and the relevant transcript parts are sent to Groq’s cloud service.' : ''}
      </p>
    </section>
  )
}
