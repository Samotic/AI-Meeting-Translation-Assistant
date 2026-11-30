import { formatClock } from '../../lib/format'
import { phaseLabel, type MeetingPhase } from '../../lib/meetingMachine'
import { cx } from '../../lib/cx'

export function RecordingStatus({ phase, elapsedMs }: { phase: MeetingPhase; elapsedMs: number }) {
  const rec = phase === 'recording'
  return (
    <div
      className={cx(
        'inline-flex h-11 items-center gap-2.5 rounded-xl border px-3.5 text-sm font-medium',
        rec ? 'border-rose-500/50 bg-rose-500/10 text-rose-100' : phase === 'paused' ? 'border-amber-400/40 bg-amber-400/10 text-amber-100' : 'border-line bg-card text-muted',
      )}
    >
      <span className="relative flex size-2.5" aria-hidden>
        {rec && <span className="absolute inline-flex size-full animate-ping rounded-full bg-rose-400 opacity-60" />}
        <span className={cx('relative inline-flex size-2.5 rounded-full', rec ? 'bg-rose-500' : phase === 'paused' ? 'bg-amber-400' : 'bg-slate-500')} />
      </span>
      <span>{phaseLabel(phase)}</span>
      <span className="font-mono tabular-nums text-ink/90" aria-label={`Elapsed time ${formatClock(elapsedMs)}`}>
        {formatClock(elapsedMs)}
      </span>
    </div>
  )
}
