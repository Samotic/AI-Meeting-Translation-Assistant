import { ChevronRight, Clock, Play, Trash2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { durationBetween, formatDateTime, formatDuration, sessionTitle } from '../../lib/format'
import { cx } from '../../lib/cx'
import type { MeetingSession } from '../../types/api'
import { LanguagePairBadge } from '../ui/LanguagePair'

function StatusPill({ status }: { status: string }) {
  const tone =
    status === 'finished' || status === 'completed'
      ? 'bg-emerald-400/10 text-emerald-200 border-emerald-400/25'
      : status === 'active'
        ? 'bg-sky-400/10 text-sky-200 border-sky-400/25'
        : status === 'failed'
          ? 'bg-rose-400/10 text-rose-200 border-rose-400/25'
          : 'bg-white/5 text-muted border-line'
  return <span className={cx('rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize', tone)}>{status}</span>
}

export function SessionList({ sessions, onDelete }: { sessions: MeetingSession[]; onDelete?: (s: MeetingSession) => void }) {
  return (
    <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-card/70">
      {sessions.map((s) => {
        const date = formatDateTime(s.created_at)
        const duration = formatDuration(s.duration_ms ?? durationBetween(s.created_at, s.ended_at))
        const href = `/history/${encodeURIComponent(s.session_id)}`
        return (
          <li key={s.session_id} className="group relative flex items-center gap-3 px-4 py-3.5 transition-colors hover:bg-white/[0.03] sm:gap-4 sm:px-5">
            <span className="grid size-9 shrink-0 place-items-center rounded-full bg-indigo-500/15 text-indigo-200" aria-hidden>
              <Play className="size-4 fill-current" />
            </span>
            <div className="min-w-0 flex-1">
              <Link to={href} className="block truncate text-sm font-semibold after:absolute after:inset-0 hover:underline">
                {sessionTitle(s)}
              </Link>
              <p className="mt-0.5 truncate text-xs text-muted">{date ?? <span className="font-mono">{s.session_id}</span>}</p>
            </div>
            <div className="hidden sm:block">
              <LanguagePairBadge source={s.source_language} target={s.target_language} />
            </div>
            <div className="hidden w-20 items-center gap-1.5 text-xs text-muted md:flex">
              {duration && (
                <>
                  <Clock aria-hidden className="size-3.5" /> {duration}
                </>
              )}
            </div>
            <StatusPill status={s.status} />
            {onDelete && (
              <button
                type="button"
                onClick={() => onDelete(s)}
                className="relative z-10 rounded-lg p-2 text-muted hover:bg-rose-500/10 hover:text-rose-300"
                aria-label={`Delete ${sessionTitle(s)}`}
              >
                <Trash2 aria-hidden className="size-4" />
              </button>
            )}
            <ChevronRight aria-hidden className="size-4 text-muted" />
          </li>
        )
      })}
    </ul>
  )
}
