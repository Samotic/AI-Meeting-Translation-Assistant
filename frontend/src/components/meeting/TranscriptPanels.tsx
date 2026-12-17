import { AlertCircle, AudioLines, Languages, Loader2, RotateCw, VolumeX } from 'lucide-react'
import { useLayoutEffect, useRef, type ReactNode } from 'react'
import { cx } from '../../lib/cx'
import { formatTimeRange } from '../../lib/format'
import { segmentAnchor } from '../../lib/evidence'
import { languageName, textDir } from '../../lib/languages'
import { CopyButton } from '../ui/CopyButton'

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

function RetryButton({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="inline-flex items-center gap-1 rounded-md border border-cyan/30 px-1.5 py-0.5 text-xs font-medium text-cyan hover:bg-cyan/10">
      <RotateCw aria-hidden className="size-3.5" /> Retry
    </button>
  )
}

function Panel({
  kind,
  language,
  rows,
  emptyText,
  badge,
  live,
}: {
  kind: 'original' | 'translation'
  language: string
  rows: TranscriptRow[]
  emptyText: string
  badge?: ReactNode
  live: boolean
}) {
  const scrollRef = useRef<HTMLDivElement>(null)
  const stickRef = useRef(true)
  const isOriginal = kind === 'original'
  const title = `${isOriginal ? 'Original' : 'Translation'} · ${languageName(language)}`
  // The newest part that has text gets a quiet emphasis while the meeting is live.
  const latest = live ? [...rows].reverse().find((r) => r.state === 'done')?.sequence : undefined

  useLayoutEffect(() => {
    const el = scrollRef.current
    if (el && stickRef.current) el.scrollTop = el.scrollHeight
  }, [rows])

  return (
    <section aria-label={title} className={cx('surface-card flex min-h-[18rem] flex-col overflow-hidden', isOriginal ? 'glow-ring-sky' : 'glow-ring-violet')}>
      <header className="flex items-center gap-2.5 border-b border-line/70 px-4 py-3">
        <span className={cx('grid size-8 place-items-center rounded-lg border', isOriginal ? 'border-cyan/30 bg-cyan/10 text-cyan' : 'border-teal/30 bg-teal/10 text-teal')}>
          {isOriginal ? <AudioLines aria-hidden className="size-4" /> : <Languages aria-hidden className="size-4" />}
        </span>
        <div className="min-w-0">
          <p className="hud-label">{isOriginal ? 'Original speech' : 'Translated speech'}</p>
          <h2 className="text-sm font-semibold">{title}</h2>
        </div>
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
        className="max-h-[30rem] min-h-0 flex-1 space-y-2 overflow-y-auto px-3 py-3"
        aria-live={isOriginal ? undefined : 'polite'}
        aria-relevant="additions"
        tabIndex={0}
      >
        {rows.length === 0 ? (
          <p className="py-8 text-center text-sm text-muted">{emptyText}</p>
        ) : (
          rows.map((r) => {
            const time = formatTimeRange(r.startMs, r.endMs)
            const active = r.sequence === latest
            return (
              <article
                key={r.sequence}
                id={isOriginal ? segmentAnchor(r.sequence) : undefined}
                tabIndex={isOriginal ? -1 : undefined}
                className={cx(
                  'enter-up rounded-xl border px-3 py-2.5 transition-colors',
                  active ? (isOriginal ? 'border-cyan/35 bg-cyan/[0.06]' : 'border-teal/35 bg-teal/[0.06]') : 'border-transparent',
                )}
              >
                <p className="mb-1 flex items-center gap-2 font-mono text-[11px] text-faint">
                  <span className={isOriginal ? 'text-cyan/80' : 'text-teal/80'}>#{r.sequence}</span>
                  {time && <span>{time}</span>}
                  <span className="ml-auto uppercase">{language}</span>
                  {!isOriginal && r.state === 'done' && r.translation && <CopyButton text={r.translation} label={`Translation of part ${r.sequence}`} className="-my-1 p-1" />}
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
                    <AlertCircle aria-hidden className="size-4 shrink-0 text-danger" />
                    <span>{r.error ?? 'Processing failed.'}</span>
                    {isOriginal && r.onRetry && <RetryButton onClick={r.onRetry} />}
                  </div>
                )}
                {r.state === 'translation-failed' && isOriginal && (
                  <p lang={language} dir={textDir(language)} className="text-[15px] leading-relaxed text-ink sm:text-base">
                    {r.original}
                  </p>
                )}
                {r.state === 'translation-failed' && !isOriginal && (
                  <div className="flex flex-wrap items-center gap-2 text-sm text-rose-200">
                    <AlertCircle aria-hidden className="size-4 shrink-0 text-danger" />
                    <span>{r.error ?? 'Translation failed for this part.'}</span>
                    {r.onRetry && <RetryButton onClick={r.onRetry} />}
                  </div>
                )}
                {r.state === 'done' && (
                  <p lang={language} dir={textDir(language)} className="text-[15px] leading-relaxed text-ink sm:text-base">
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
  live = false,
}: {
  rows: TranscriptRow[]
  source: string
  target: string
  emptyText?: string
  badge?: ReactNode
  /** True during a meeting: the newest part is emphasised. */
  live?: boolean
}) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel kind="original" language={source} rows={rows} emptyText={emptyText} badge={badge} live={live} />
      <Panel kind="translation" language={target} rows={rows} emptyText={emptyText} badge={badge} live={live} />
    </div>
  )
}

export function DemoBadge() {
  return <span className="rounded-md bg-amber-400/15 px-1.5 py-0.5 text-[10px] font-semibold tracking-wide text-amber-200 uppercase">Demo</span>
}
