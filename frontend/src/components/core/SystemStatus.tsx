import { Cloud, HardDrive, Server } from 'lucide-react'
import type { ReactNode } from 'react'
import { cx } from '../../lib/cx'
import { shortId } from '../../lib/format'
import { providerName, type Reachability } from '../../lib/providers'
import type { MeetingSession, ServerInfo } from '../../types/api'

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-2">
      <dt className="hud-label shrink-0">{label}</dt>
      <dd className="min-w-0 truncate text-right text-sm text-ink">{children}</dd>
    </div>
  )
}

export interface PartCounts {
  done: number
  pending: number
  failed: number
}

/**
 * Facts about this session and the backend, all from real sources: the
 * session returned by the API, the part states, and GET /health.
 */
export function SystemStatus({
  session,
  counts,
  info,
  reachability,
  demo,
}: {
  session: MeetingSession | null
  counts: PartCounts
  info: ServerInfo | null
  reachability: Reachability
  demo: boolean
}) {
  const cloud = !!info?.cloud
  return (
    <section aria-label="System status" className="surface-card p-4 sm:p-5">
      <h2 className="hud-label mb-1 flex items-center gap-2">
        <Server aria-hidden className="size-3.5" /> System status
      </h2>
      <dl className="divide-y divide-line/60">
        <Row label="Backend">
          {demo ? (
            <span className="text-amber-200">Demo adapter</span>
          ) : (
            <span className="inline-flex items-center gap-1.5">
              <span
                aria-hidden
                className={cx('size-1.5 rounded-full', reachability === 'online' ? 'bg-success' : reachability === 'offline' ? 'bg-danger' : 'bg-muted')}
              />
              {reachability === 'online' ? 'Connected' : reachability === 'offline' ? 'Not reachable' : 'Checking…'}
            </span>
          )}
        </Row>
        {!demo && info && (
          <>
            <Row label="Speech">{providerName(info.asr)}</Row>
            <Row label="Translation">{providerName(info.translation)}</Row>
            <Row label="Summary">{providerName(info.summary)}</Row>
            <Row label="Processing">
              <span className={cx('inline-flex items-center gap-1.5', cloud ? 'text-warn' : 'text-cyan')}>
                {cloud ? <Cloud aria-hidden className="size-3.5" /> : <HardDrive aria-hidden className="size-3.5" />}
                {cloud ? 'Cloud service used' : 'Backend computer'}
              </span>
            </Row>
          </>
        )}
        <Row label="Session">{session ? <span className="font-mono text-xs">{shortId(session.session_id)}</span> : <span className="text-muted">Not started</span>}</Row>
        <Row label="Parts">
          <span className="font-mono text-xs">
            <span className="text-ink">{counts.done}</span> <span className="text-muted">done</span>
            {counts.pending > 0 && (
              <>
                {' · '}
                <span className="text-cyan">{counts.pending}</span> <span className="text-muted">in progress</span>
              </>
            )}
            {counts.failed > 0 && (
              <>
                {' · '}
                <span className="text-danger">{counts.failed}</span> <span className="text-muted">failed</span>
              </>
            )}
          </span>
        </Row>
      </dl>
      <p className="mt-3 text-xs leading-relaxed text-muted">
        Speaker names are not detected; the transcript is one stream per meeting.
      </p>
    </section>
  )
}
