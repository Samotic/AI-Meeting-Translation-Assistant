import { AlertCircle, Check, Copy, FileText, Languages, Loader2, RotateCw, VolumeX } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { cx } from '../../lib/cx'
import { formatTimeRange } from '../../lib/format'
import { languageName } from '../../lib/languages'

export interface TranscriptRow {
  sequence: number
  startMs: number | null
  endMs: number | null
  /** translation-failed: speech was recognised (original shown) but not translated. */
  state: 'pending' | 'done' | 'failed' | 'silent' | 'translation-failed'
  original?: string
  translation?: string
  error?: string
  onRetry?: () => void
}

function rowText(rows: TranscriptRow[], field: 'original' | 'translation') {
  return rows
    .filter((r) => (r.state === 'done' || (r.state === 'translation-failed' && field === 'original')) && r[field])
    .map((r) => r[field])
    .join('\n')
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    if (!copied) return
    const t = setTimeout(() => setCopied(false), 1500)
    return () => clearTimeout(t)
  }, [copied])
  return (
    <button
      type="button"
      disabled={!text}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text)
          setCopied(true)
        } catch {
          /* clipboard blocked; nothing to do */
        }
      }}
      className="rounded-lg p-1.5 text-muted hover:bg-white/5 hover:text-ink disabled:opacity-40"
      aria-label={copied ? `${label} copied` : `Copy ${label.toLowerCase()}`}
      title={copied ? 'Copied' : 'Copy'}
    >
      {copied ? <Check aria-hidden className="size-4 text-success" /> : <Copy aria-hidden className="size-4" />}
    </button>
  )
}

function Panel({
  kind,
  language,
  rows,
  emptyText,
  badge,
}: {
  kind: 'original' | 'translation'
  language: string
  rows: TranscriptRow[]
  emptyText: string
  badge?: ReactNode
}) {
  const scrollRef = useRef<HTMLDivElement>(null)
  const stickRef = useRef(true)
  const isOriginal = kind === 'original'
  const title = `${isOriginal ? 'Original' : 'Translation'} · ${languageName(language)}`

  useLayoutEffect(() => {
    const el = scrollRef.current
    if (el && stickRef.current) el.scrollTop = el.scrollHeight
  }, [rows])

  return (
    <section
      aria-label={title}
      className={cx('surface-card flex min-h-[16rem] flex-col overflow-hidden', isOriginal ? 'glow-ring-sky' : 'glow-ring-violet', !isOriginal && 'bg-gradient-to-b from-violet-500/[0.06] to-transparent')}
    >
      <header className="flex items-center gap-2 border-b border-line/70 px-4 py-3">
        <span className={cx('grid size-7 place-items-center rounded-lg', isOriginal ? 'bg-sky-400/15 text-sky-300' : 'bg-violet-400/20 text-violet-200')}>
          {isOriginal ? <FileText aria-hidden className="size-4" /> : <Languages aria-hidden className="size-4" />}
        </span>
        <h2 className="text-sm font-semibold">{title}</h2>
        {badge}
        <span className="ml-auto">
          <CopyButton text={rowText(rows, kind)} label={title} />
        </span>
      </header>
      <div
        ref={scrollRef}
        onScroll={(e) => {
          const el = e.currentTarget
          stickRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48
        }}
        className="max-h-[28rem] min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4"
        aria-live={isOriginal ? undefined : 'polite'}
        aria-relevant="additions"
      >
        {rows.length === 0 ? (
          <p className="py-6 text-center text-sm text-muted">{emptyText}</p>
        ) : (
          rows.map((r) => {
            const time = formatTimeRange(r.startMs, r.endMs)
            return (
              <article key={r.sequence} className="group">
                <p className="mb-1 flex items-center gap-2 font-mono text-[11px] text-muted">
                  <span>#{r.sequence}</span>
                  {time && <span>{time}</span>}
                </p>
                {r.state === 'pending' && (
                  <p className="flex items-center gap-2 text-sm text-muted">
                    <Loader2 aria-hidden className="size-4 animate-spin" />
                    {isOriginal ? 'Transcribing…' : 'Translating…'}
                  </p>
                )}
                {r.state === 'silent' && (
                  <p className="flex items-center gap-2 text-sm text-muted/80 italic">
                    <VolumeX aria-hidden className="size-4" /> No speech detected
                  </p>
                )}
                {r.state === 'failed' && (
                  <div className="flex flex-wrap items-center gap-2 text-sm text-rose-200">
                    <AlertCircle aria-hidden className="size-4 shrink-0 text-rose-400" />
                    <span>{r.error ?? 'Processing failed.'}</span>
                    {isOriginal && r.onRetry && (
                      <button type="button" onClick={r.onRetry} className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium text-sky-300 hover:bg-white/5">
                        <RotateCw aria-hidden className="size-3.5" /> Retry
                      </button>
                    )}
                  </div>
                )}
                {r.state === 'translation-failed' && isOriginal && (
                  <p lang={language} className="text-[15px] leading-relaxed text-ink sm:text-base">
                    {r.original}
                  </p>
                )}
                {r.state === 'translation-failed' && !isOriginal && (
                  <div className="flex flex-wrap items-center gap-2 text-sm text-rose-200">
                    <AlertCircle aria-hidden className="size-4 shrink-0 text-rose-400" />
                    <span>{r.error ?? 'Translation failed for this part.'}</span>
                    {r.onRetry && (
                      <button type="button" onClick={r.onRetry} className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium text-sky-300 hover:bg-white/5">
                        <RotateCw aria-hidden className="size-3.5" /> Retry
                      </button>
                    )}
                  </div>
                )}
                {r.state === 'done' && (
                  <p lang={language} className="text-[15px] leading-relaxed text-ink sm:text-base">
                    {(isOriginal ? r.original : r.translation) || <span className="text-muted italic">(empty)</span>}
                  </p>
                )}
              </article>
            )
          })
        )}
      </div>
    </section>
  )
}

export function TranscriptPanels({
  rows,
  source,
  target,
  emptyText = 'Text will appear here once you start speaking.',
  badge,
}: {
  rows: TranscriptRow[]
  source: string
  target: string
  emptyText?: string
  badge?: ReactNode
}) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel kind="original" language={source} rows={rows} emptyText={emptyText} badge={badge} />
      <Panel kind="translation" language={target} rows={rows} emptyText={emptyText} badge={badge} />
    </div>
  )
}

export function DemoBadge() {
  return <span className="rounded-md bg-amber-400/15 px-1.5 py-0.5 text-[10px] font-semibold tracking-wide text-amber-200 uppercase">Demo</span>
}
