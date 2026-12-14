import { AlertTriangle, CircleHelp, Download, Gavel, Languages, ListChecks, RotateCw, Sparkles } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { ApiError, isAbortError, useApi } from '../../api'
import type { SummaryActivity } from '../../lib/coreState'
import { cx } from '../../lib/cx'
import { buildSummaryMarkdown, downloadSummary, type SummaryMeta } from '../../lib/exportSummary'
import { nativeName, textDir } from '../../lib/languages'
import type { LanguageCode, MeetingApi, MeetingSummary } from '../../types/api'
import { InsightsView } from '../intelligence/InsightsView'
import { ReportButton } from '../intelligence/ReportButton'
import { Button } from '../ui/Button'
import { CopyButton } from '../ui/CopyButton'
import { Spinner } from '../ui/StateViews'
import { ActionItemList } from './ActionItemList'

type View =
  | { kind: 'loading' }
  | { kind: 'none' }
  | { kind: 'generating' }
  | { kind: 'ready'; summary: MeetingSummary }
  | { kind: 'error'; message: string }

const POLL_MS = 3000

type Localized =
  | { kind: 'idle' }
  | { kind: 'loading'; language: LanguageCode }
  | { kind: 'ready'; summary: MeetingSummary }
  | { kind: 'error'; language: LanguageCode; message: string }

const INSIGHT_ERRORS: Record<string, string> = {
  AI_RATE_LIMITED: 'the AI service was busy',
  AI_TIMEOUT: 'the AI service took too long',
  AI_UNAVAILABLE: 'the AI service was unavailable',
  AI_AUTH_FAILED: 'the AI service is not configured',
  AI_NOT_CONFIGURED: 'no AI model is configured for it',
  INSIGHTS_INVALID: 'the model did not answer in the expected format',
}

/** "local · Qwen2.5-1.5B-Instruct (int8)" → shown next to the summary. */
function providerLabel(s: MeetingSummary): string {
  const where = s.provider === 'groq' ? 'Groq (cloud)' : s.provider === 'local' ? 'offline model on the server' : s.provider ?? 'unknown'
  return s.model && s.model !== s.provider ? `${where} · ${s.model}` : where
}

function requestError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.kind === 'network') return err.message
    if (err.code === 'SESSION_ACTIVE') return 'End the meeting before generating its summary.'
    return err.message
  }
  return 'The summary could not be loaded.'
}

function Block({ title, icon, items }: { title: string; icon: ReactNode; items: string[] }) {
  return (
    <section className="rounded-xl border border-line/80 bg-surface/50 p-4">
      <h3 className="flex items-center gap-2 text-sm font-semibold text-ink">
        {icon} {title}
      </h3>
      {items.length === 0 ? (
        <p className="mt-2 text-sm text-muted italic">None stated.</p>
      ) : (
        <ul className="mt-2 space-y-1.5 text-sm leading-relaxed text-ink/90">
          {items.map((item, i) => (
            <li key={i} className="flex gap-2">
              <span aria-hidden className="mt-2 size-1 shrink-0 rounded-full bg-teal" />
              {item}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

const wait = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const t = setTimeout(resolve, ms)
    signal.addEventListener('abort', () => (clearTimeout(t), resolve()), { once: true })
  })

/** Show the stored summary; while the server is still writing it, check again every few seconds. */
async function follow(api: MeetingApi, sessionId: string, signal: AbortSignal, setView: (v: View) => void, first?: MeetingSummary | null): Promise<void> {
  let summary = first === undefined ? await api.getSummary(sessionId, signal) : first
  while (!signal.aborted && summary?.status === 'pending') {
    setView({ kind: 'generating' })
    await wait(POLL_MS, signal)
    if (signal.aborted) return
    summary = await api.getSummary(sessionId, signal)
  }
  if (signal.aborted) return
  setView(summary ? { kind: 'ready', summary } : { kind: 'none' })
}

/**
 * Meeting intelligence: the end-of-meeting summary and its action items.
 * `autoGenerate`: start generating when the meeting has none yet (used right
 * after "End meeting"). A summary that is still being written on the server
 * (for example after a page refresh) is polled until it is done.
 * `onActivity` reports when a summary is being generated (drives the core).
 * Give it `key={sessionId}` when the meeting can change.
 */
export function SummaryPanel({
  sessionId,
  finished,
  autoGenerate = false,
  meta,
  onActivity,
  languages,
}: {
  sessionId: string
  finished: boolean
  autoGenerate?: boolean
  meta?: SummaryMeta
  onActivity?: (a: SummaryActivity) => void
  /** The meeting's two languages: the summary can be shown in either. */
  languages?: [LanguageCode, LanguageCode]
}) {
  const api = useApi()
  const demo = api.mode === 'mock'
  const [view, setView] = useState<View>({ kind: 'loading' })
  const [language, setLanguage] = useState<LanguageCode>('en')
  const [localized, setLocalized] = useState<Localized>({ kind: 'idle' })
  const localRef = useRef<AbortController | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const autoRef = useRef(autoGenerate)

  const fail = useCallback((err: unknown, signal: AbortSignal) => {
    if (!isAbortError(err) && !signal.aborted) setView({ kind: 'error', message: requestError(err) })
  }, [])

  const generate = useCallback(() => {
    abortRef.current?.abort()
    localRef.current?.abort()
    setLanguage('en')
    setLocalized({ kind: 'idle' })
    const ctrl = new AbortController()
    abortRef.current = ctrl
    setView({ kind: 'generating' })
    api
      .generateSummary(sessionId, ctrl.signal)
      .then((s) => follow(api, sessionId, ctrl.signal, setView, s))
      .catch((err: unknown) => {
        // Another tab or request is already writing it: wait for that one.
        if (err instanceof ApiError && err.code === 'SUMMARY_IN_PROGRESS') return follow(api, sessionId, ctrl.signal, setView).catch((e: unknown) => fail(e, ctrl.signal))
        fail(err, ctrl.signal)
      })
  }, [api, sessionId, fail])

  useEffect(() => {
    if (!finished) return
    const ctrl = new AbortController()
    abortRef.current = ctrl
    api
      .getSummary(sessionId, ctrl.signal)
      .then((s) => {
        if (ctrl.signal.aborted) return
        if (!s && autoRef.current) {
          autoRef.current = false
          generate()
          return
        }
        return follow(api, sessionId, ctrl.signal, setView, s)
      })
      .catch((err: unknown) => fail(err, ctrl.signal))
    return () => abortRef.current?.abort()
  }, [api, sessionId, finished, generate, fail])

  const generating = view.kind === 'generating'
  useEffect(() => {
    onActivity?.(generating ? 'generating' : 'idle')
  }, [generating, onActivity])
  useEffect(() => () => onActivity?.('idle'), [onActivity])

  useEffect(() => () => localRef.current?.abort(), [])

  /** Show the summary in one of the meeting's languages (translated by the server, on request). */
  const chooseLanguage = useCallback(
    (code: LanguageCode) => {
      localRef.current?.abort()
      setLanguage(code)
      if (code === 'en') return setLocalized({ kind: 'idle' })
      const ctrl = new AbortController()
      localRef.current = ctrl
      setLocalized({ kind: 'loading', language: code })
      api
        .getSummary(sessionId, ctrl.signal, code)
        .then((s) => {
          if (!ctrl.signal.aborted) setLocalized(s ? { kind: 'ready', summary: s } : { kind: 'error', language: code, message: 'No summary to translate.' })
        })
        .catch((err: unknown) => {
          if (!isAbortError(err) && !ctrl.signal.aborted) setLocalized({ kind: 'error', language: code, message: requestError(err) })
        })
    },
    [api, sessionId],
  )

  if (!finished) return null

  const summary = view.kind === 'ready' ? view.summary : null
  const english = summary?.status === 'completed' ? summary : null
  const completed = english && language !== 'en' && localized.kind === 'ready' ? localized.summary : english
  const dir = textDir(completed?.language)
  const otherLanguage = languages?.find((l) => l !== 'en')
  return (
    <section aria-label="Meeting summary" className="surface-card glow-ring-violet p-5 sm:p-6">
      <header className="flex flex-wrap items-center gap-3">
        <span className="grid size-9 place-items-center rounded-xl border border-teal/30 bg-teal/10 text-teal">
          <Sparkles aria-hidden className="size-4" />
        </span>
        <div>
          <p className="hud-label">Meeting intelligence</p>
          <h2 className="text-base font-semibold">Meeting summary</h2>
        </div>
        {completed && (
          <span
            className={
              completed.ai_generated
                ? 'rounded-md border border-teal/30 bg-teal/10 px-1.5 py-0.5 text-[10px] font-semibold tracking-wide text-teal uppercase'
                : 'rounded-md bg-amber-400/15 px-1.5 py-0.5 text-[10px] font-semibold tracking-wide text-amber-200 uppercase'
            }
          >
            {completed.ai_generated ? 'AI-generated' : 'Demo · not AI'}
          </span>
        )}
        <div className="ml-auto flex flex-wrap items-center gap-1">
          {completed && (
            <>
              <CopyButton text={buildSummaryMarkdown(completed, meta)} label="Summary" showText />
              <Button size="sm" variant="ghost" onClick={() => downloadSummary(completed, meta)} icon={<Download aria-hidden className="size-4" />}>
                Export .md
              </Button>
              <ReportButton sessionId={sessionId} language={completed.language} demo={demo} />
            </>
          )}
          {(view.kind === 'none' || completed) && (
            <Button size="sm" variant={view.kind === 'none' ? 'primary' : 'ghost'} onClick={generate} icon={view.kind === 'none' ? <Sparkles aria-hidden className="size-4" /> : <RotateCw aria-hidden className="size-4" />}>
              {view.kind === 'none' ? 'Generate summary' : 'Regenerate'}
            </Button>
          )}
        </div>
      </header>

      <div className="mt-5" aria-live="polite">
        {view.kind === 'loading' && <Spinner label="Loading summary…" />}
        {view.kind === 'none' && <p className="text-sm text-muted">No summary yet. It is written from this meeting's transcript.</p>}
        {generating && (
          <div role="status" className="space-y-3">
            <p className="flex items-center gap-2 text-sm text-muted">
              <Spinner /> Writing the summary from the transcript… This can take a minute or more for long meetings.
            </p>
            <div aria-hidden className="space-y-2">
              <div className="h-3 w-11/12 animate-pulse rounded bg-card-hi" />
              <div className="h-3 w-9/12 animate-pulse rounded bg-card-hi" />
              <div className="h-3 w-10/12 animate-pulse rounded bg-card-hi" />
            </div>
          </div>
        )}
        {view.kind === 'error' && (
          <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-rose-200">
            <AlertTriangle aria-hidden className="size-4 text-danger" />
            <span>{view.message}</span>
            <Button size="sm" onClick={generate} icon={<RotateCw aria-hidden className="size-4" />}>
              Try again
            </Button>
          </div>
        )}
        {summary?.status === 'failed' && (
          <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-rose-200">
            <AlertTriangle aria-hidden className="size-4 text-danger" />
            <span>
              {summary.message ?? 'The summary could not be generated.'}{' '}
              {summary.error_code && <span className="font-mono text-xs text-rose-200/70">({summary.error_code})</span>}
            </span>
            {summary.error_code !== 'EMPTY_TRANSCRIPT' && summary.error_code !== 'TRANSCRIPT_TOO_SHORT' && (
              <Button size="sm" onClick={generate} icon={<RotateCw aria-hidden className="size-4" />}>
                Try again
              </Button>
            )}
          </div>
        )}
        {english && otherLanguage && !demo && (
          <div className="mb-4 flex flex-wrap items-center gap-2" role="group" aria-label="Summary language">
            <Languages aria-hidden className="size-4 text-muted" />
            {(['en', otherLanguage] as LanguageCode[]).map((code) => (
              <button
                key={code}
                type="button"
                aria-pressed={language === code}
                onClick={() => chooseLanguage(code)}
                className={cx(
                  'rounded-lg border px-2.5 py-1 text-xs font-medium',
                  language === code ? 'border-cyan/50 bg-cyan/10 text-cyan' : 'border-line text-muted hover:text-ink',
                )}
              >
                {nativeName(code)}
              </button>
            ))}
            {localized.kind === 'loading' && (
              <span role="status" className="flex items-center gap-1.5 text-xs text-muted">
                <Spinner /> Translating the summary…
              </span>
            )}
            {localized.kind === 'error' && language !== 'en' && (
              <span role="alert" className="text-xs text-rose-200">
                {localized.message} Showing English.
              </span>
            )}
            {completed && completed.language !== 'en' && (
              <span className="text-xs text-faint">
                Machine-translated from English{completed.translated_by ? ` (${completed.translated_by})` : ''}. Names and sources are unchanged.
              </span>
            )}
          </div>
        )}
        {completed && (
          <div className="enter-up space-y-5" dir={dir} lang={completed.language}>
            {completed.overview && (
              <section>
                <h3 className="hud-label">Short summary</h3>
                <p className="mt-1.5 max-w-3xl text-[15px] leading-relaxed text-ink">{completed.overview}</p>
              </section>
            )}
            {completed.key_points.length > 0 && (
              <section>
                <h3 className="hud-label">Detailed discussion points</h3>
                <div className="mt-2 space-y-3">
                  {completed.key_points.map((k, i) => (
                    <div key={i}>
                      {k.title && k.title !== 'Topics' && <p className="text-sm font-medium text-ink/90">{k.title}</p>}
                      <ul className="mt-1 space-y-1 text-sm leading-relaxed text-ink/90">
                        {k.points.map((p, j) => (
                          <li key={j} className="flex gap-2">
                            <span aria-hidden className="mt-2 size-1 shrink-0 rounded-full bg-cyan" />
                            {p}
                          </li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              </section>
            )}
            {completed.insights ? (
              <InsightsView insights={completed.insights} dir={dir} />
            ) : (
              <>
                <div className="grid gap-4 lg:grid-cols-3">
                  <Block title="Decisions" icon={<Gavel aria-hidden className="size-4 text-teal" />} items={completed.decisions} />
                  <ActionItemList items={completed.action_items} />
                  <Block title="Open questions" icon={<CircleHelp aria-hidden className="size-4 text-teal" />} items={completed.open_questions} />
                </div>
                {completed.insights_error && (
                  <p className="text-xs text-muted" dir="ltr">
                    Linked details (owners, deadlines and transcript sources) are not available because{' '}
                    {INSIGHT_ERRORS[completed.insights_error] ?? 'their extraction failed'}. Press Regenerate to try again.
                  </p>
                )}
              </>
            )}
            <p className="flex items-start gap-2 border-t border-line/70 pt-3 text-xs text-muted" dir="ltr">
              <ListChecks aria-hidden className="mt-0.5 size-3.5 shrink-0" />
              {completed.ai_generated
                ? `Written by ${providerLabel(completed)} from the transcript only. It can miss or misread things; check important points against the transcript.`
                : 'Demo mode: this text was assembled from the sample sentences. No AI model was used.'}
            </p>
          </div>
        )}
      </div>
    </section>
  )
}
