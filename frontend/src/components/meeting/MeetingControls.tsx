import { Loader2, Mic, MicOff, Pause, Play, RotateCw, Square } from 'lucide-react'
import { cx } from '../../lib/cx'
import { formatClock } from '../../lib/format'
import type { MeetingPhase } from '../../lib/meetingMachine'
import { LanguagePairBadge } from '../ui/LanguagePair'

function micStatus(phase: MeetingPhase, micBlocked: boolean): { text: string; on: boolean } {
  if (phase === 'recording') return { text: 'Mic on', on: true }
  if (phase === 'requesting-permission') return { text: 'Waiting for mic', on: false }
  if (phase === 'paused') return { text: 'Mic off', on: false }
  if (micBlocked) return { text: 'Mic blocked', on: false }
  return { text: 'Mic off', on: false }
}

const round =
  'grid place-items-center rounded-full border transition-[background,border-color,box-shadow,transform] duration-200 active:scale-95 disabled:cursor-not-allowed disabled:opacity-45'

/**
 * Floating dock under the core. Every button maps to a real meeting action;
 * buttons that cannot act in the current phase are hidden or disabled with a
 * reason in their title.
 */
export function MeetingControls({
  phase,
  elapsedMs,
  source,
  target,
  canStart,
  startBlockedReason,
  micBlocked,
  onStart,
  onPause,
  onResume,
  onEnd,
  onRetryFinish,
  onNewMeeting,
}: {
  phase: MeetingPhase
  elapsedMs: number
  source: string
  target: string
  canStart: boolean
  /** Why Start is disabled (e.g. the privacy notice is not confirmed yet). */
  startBlockedReason?: string
  micBlocked: boolean
  onStart: () => void
  onPause: () => void
  onResume: () => void
  onEnd: () => void
  onRetryFinish?: () => void
  /** After a finished meeting the main button starts over. */
  onNewMeeting?: () => void
}) {
  const recording = phase === 'recording'
  const paused = phase === 'paused'
  const capturing = recording || paused
  const mic = micStatus(phase, micBlocked)
  const finishing = phase === 'stopping' || phase === 'processing'

  return (
    <div
      role="toolbar"
      aria-label="Meeting controls"
      className="surface-card relative mx-auto flex w-full max-w-2xl items-center gap-2 rounded-full px-3 py-2.5 sm:gap-4 sm:px-5"
    >
      {/* Mic status */}
      <div className="flex min-w-0 flex-1 items-center gap-2.5">
        <span
          aria-hidden
          className={cx(
            'grid size-9 shrink-0 place-items-center rounded-full border',
            mic.on ? 'border-cyan/50 bg-cyan/12 text-cyan' : micBlocked && !capturing ? 'border-danger/50 bg-danger/10 text-danger' : 'border-line text-muted',
          )}
        >
          {mic.on ? <Mic className="size-4" /> : <MicOff className="size-4" />}
        </span>
        <div className="min-w-0">
          <p className="truncate text-xs font-medium text-ink">{mic.text}</p>
          <p className="hidden sm:block">
            <LanguagePairBadge source={source} target={target} />
          </p>
        </div>
      </div>

      {/* Pause / resume */}
      {capturing ? (
        recording ? (
          <button type="button" onClick={onPause} className={cx(round, 'size-12 border-line bg-card-hi/80 text-ink hover:border-line-hi')} aria-label="Pause" title="Pause (Space)">
            <Pause aria-hidden className="size-5" />
          </button>
        ) : (
          <button type="button" onClick={onResume} className={cx(round, 'size-12 border-warn/50 bg-warn/10 text-warn hover:bg-warn/15')} aria-label="Resume" title="Resume (Space)">
            <Play aria-hidden className="size-5" />
          </button>
        )
      ) : (
        <span aria-hidden className="size-12" />
      )}

      {/* Main action */}
      {capturing ? (
        <button
          type="button"
          onClick={onEnd}
          className={cx(round, 'size-16 border-2 border-danger bg-danger/10 text-danger shadow-[0_0_0_6px_rgba(241,109,121,.08),0_0_32px_-6px_rgba(241,109,121,.7)] hover:bg-danger/20')}
          aria-label="End meeting"
          title="End meeting"
        >
          <Square aria-hidden className="size-5 fill-current" />
        </button>
      ) : phase === 'requesting-permission' || finishing ? (
        <button type="button" disabled className={cx(round, 'size-16 border-2 border-cyan/50 text-cyan')} aria-label={finishing ? 'Saving…' : 'Starting…'}>
          <Loader2 aria-hidden className="size-6 animate-spin" />
        </button>
      ) : phase === 'completed' && onNewMeeting ? (
        <button
          type="button"
          onClick={onNewMeeting}
          className={cx(round, 'size-16 border-2 border-teal/70 bg-teal/10 text-teal hover:bg-teal/20')}
          aria-label="Start a new meeting"
          title="Start a new meeting"
        >
          <RotateCw aria-hidden className="size-6" />
        </button>
      ) : phase === 'error' && onRetryFinish ? (
        <button type="button" onClick={onRetryFinish} className={cx(round, 'size-16 border-2 border-warn text-warn hover:bg-warn/10')} aria-label="Retry saving" title="Retry saving">
          <RotateCw aria-hidden className="size-6" />
        </button>
      ) : (
        <button
          type="button"
          onClick={onStart}
          disabled={!canStart}
          title={canStart ? 'Start recording' : startBlockedReason}
          className={cx(
            round,
            'size-16 border-2 border-cyan bg-cyan/10 text-cyan shadow-[0_0_0_6px_rgba(101,217,255,.07),0_0_32px_-8px_rgba(57,196,255,.8)] hover:bg-cyan/20',
          )}
          aria-label="Start recording"
        >
          <Mic aria-hidden className="size-6" />
        </button>
      )}

      {/* Timer */}
      <div className="flex flex-1 justify-end">
        <div className="text-right">
          <p className={cx('font-mono text-lg tabular-nums sm:text-xl', recording ? 'text-ink' : 'text-muted')} aria-label={`Meeting duration ${formatClock(elapsedMs)}`}>
            {formatClock(elapsedMs)}
          </p>
          <p className="hud-label flex items-center justify-end gap-1.5">
            {recording && <span aria-hidden className="size-1.5 rounded-full bg-danger" />}
            {recording ? 'Live' : paused ? 'Paused' : finishing ? 'Saving' : 'Duration'}
          </p>
        </div>
      </div>
    </div>
  )
}
