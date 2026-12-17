import { ChevronRight, Clock, FileText, Sparkles, Trash2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { cx } from '../../lib/cx'
import { durationBetween, formatDateTime, formatDuration, sessionTitle } from '../../lib/format'
import type { MeetingSession } from '../../types/api'
import { LanguagePairBadge } from '../ui/LanguagePair'

const STATUS_TEXT: Record<string, string> = { finished: 'Finished', completed: 'Finished', active: 'Not finished', failed: 'Failed' }

function StatusPill({ status }: { status: string }) {
  const tone =
    status === 'finished' || status === 'completed'
      ? 'border-teal/30 bg-teal/10 text-teal'
      : status === 'active'
        ? 'border-cyan/30 bg-cyan/10 text-cyan'
        : status === 'failed'
          ? 'border-danger/30 bg-danger/10 text-danger'
          : 'border-line bg-white/5 text-muted'
  return <span className={cx('rounded-full border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap', tone)}>{STATUS_TEXT[status] ?? status}</span>
}

function SummaryMark({ status }: { status: MeetingSession['summary_status'] }) {
  if (status === 'completed')
    return (
      <span className="inline-flex items-center gap-1 text-[11px] text-teal" title="Summary available">
        <Sparkles aria-hidden className="size-3.5" /> Summary
      </span>
    )
  if (status === 'pending') return <span className="text-[11px] text-muted">Summary in progress</span>
  if (status === 'failed') return <span className="text-[11px] text-danger/90">Summary failed</span>
  return <span className="text-[11px] text-faint">No summary</span>
}

export function SessionList({ sessions, onDelete }: { sessions: MeetingSession[]; onDelete?: (s: MeetingSession) => void }) {
  return (
    <ul className="space-y-2">
      {sessions.map((s) => {
        const date = formatDateTime(s.created_at)
        const duration = formatDuration(s.duration_ms ?? durationBetween(s.created_at, s.ended_at))
        const href = `/history/${encodeURIComponent(s.session_id)}`
        return (
          <li
            key={s.session_id}
            className="surface-card group relative flex items-center gap-3 px-4 py-3.5 transition-[border-color,background] hover:border-line-hi focus-within:border-cyan/50 sm:gap-4 sm:px-5"
          >
            <span className="grid size-10 shrink-0 place-items-center rounded-xl border border-cyan/20 bg-cyan/[0.07] text-cyan" aria-hidden>
              <FileText className="size-4" />
            </span>
            <div className="min-w-0 flex-1">
              <Link to={href} className="block truncate text-sm font-semibold after:absolute after:inset-0 after:rounded-2xl focus:outline-none">
                {sessionTitle(s)}
              </Link>
              <p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-muted">
                <span>{date ?? <span className="font-mono">{s.session_id}</span>}</span>
                {duration && (
                  <span className="inline-flex items-center gap-1">
                    <Clock aria-hidden className="size-3" /> {duration}
                  </span>
                )}
                <SummaryMark status={s.summary_status} />
              </p>
            </div>
            <div className="hidden sm:block">
              <LanguagePairBadge source={s.source_language} target={s.target_language} />
            </div>
            <StatusPill status={s.status} />
            {onDelete && (
              <button
                type="button"
                onClick={() => onDelete(s)}
                className="relative z-10 rounded-lg p-2 text-muted hover:bg-danger/10 hover:text-danger"
                aria-label={`Delete ${sessionTitle(s)}`}
              >
                <Trash2 aria-hidden className="size-4" />
              </button>
            )}
            <ChevronRight aria-hidden className="size-4 text-muted transition-transform group-hover:translate-x-0.5" />
          </li>
        )
      })}
    </ul>
  )
}
