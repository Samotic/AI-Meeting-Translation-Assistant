import { ArrowRight, Archive, AudioLines, Languages, Mic, Sparkles } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ApiError, useApi } from '../api'
import { NeuralCore } from '../components/core/NeuralCore'
import { ModeBadge } from '../components/layout/AppShell'
import { SessionList } from '../components/meeting/SessionList'
import { ButtonLink } from '../components/ui/Button'
import { EmptyState, ErrorState, LoadingState } from '../components/ui/StateViews'
import { useAsync } from '../hooks/useAsync'
import { useBackendStatus } from '../hooks/useBackendStatus'
import type { CoreView } from '../lib/coreState'
import { durationBetween, formatDuration } from '../lib/format'
import type { MeetingSession } from '../types/api'

const CAPABILITIES = [
  { icon: AudioLines, title: 'Transcription', text: 'Speech is recorded in short parts and turned into text by Whisper.' },
  { icon: Languages, title: 'Translation', text: 'Each part is translated between English and Turkish.' },
  { icon: Sparkles, title: 'Summary', text: 'When the meeting ends, a summary with decisions and action items is written from the transcript.' },
]

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="surface-card px-4 py-3">
      <p className="hud-label">{label}</p>
      <p className="mt-1 font-mono text-xl text-ink tabular-nums">{value}</p>
    </div>
  )
}

function Stats({ sessions }: { sessions: MeetingSession[] }) {
  const total = sessions.reduce((ms, s) => ms + (s.duration_ms ?? durationBetween(s.created_at, s.ended_at) ?? 0), 0)
  const summaries = sessions.filter((s) => s.summary_status === 'completed').length
  return (
    <div className="grid grid-cols-3 gap-3" aria-label="Meeting statistics">
      <Stat label="Meetings" value={String(sessions.length)} />
      <Stat label="Recorded" value={formatDuration(total) ?? '0 s'} />
      <Stat label="Summaries" value={String(summaries)} />
    </div>
  )
}

function RecentMeetings() {
  const api = useApi()
  const result = useAsync((signal) => api.listSessions(signal), [api])

  if (result.status === 'loading') return <LoadingState label="Loading recent meetings" rows={3} />
  if (result.status === 'error') {
    if (result.error instanceof ApiError && result.error.isNotImplemented) {
      return (
        <EmptyState
          icon={<Archive aria-hidden className="size-6" />}
          title="Meeting history is not available yet"
          description="The backend does not provide a session list (GET /api/sessions) yet. Meetings can still be recorded and exported."
        />
      )
    }
    return <ErrorState title="Could not load recent meetings" message={result.error instanceof Error ? result.error.message : 'Unknown error'} onRetry={result.reload} />
  }
  if (result.data.length === 0) {
    return (
      <EmptyState
        icon={<Mic aria-hidden className="size-6" />}
        title="No meetings yet"
        description="Start your first meeting and its transcript will show up here."
        action={
          <ButtonLink to="/meeting" variant="primary" icon={<Mic aria-hidden className="size-4" />}>
            Start new meeting
          </ButtonLink>
        }
      />
    )
  }
  return (
    <div className="space-y-4">
      <Stats sessions={result.data} />
      <SessionList sessions={result.data.slice(0, 5)} />
    </div>
  )
}

export function DashboardPage() {
  const backend = useBackendStatus()
  // The dashboard core never records; it only reflects whether the backend answers.
  const view: CoreView =
    backend === 'offline'
      ? { state: 'error', label: 'Backend offline', detail: 'Start the backend to record' }
      : backend === 'checking'
        ? { state: 'starting', label: 'Connecting', detail: 'Checking the backend' }
        : { state: 'standby', label: 'System ready', detail: 'Microphone off' }

  return (
    <div className="mx-auto max-w-6xl space-y-10">
      <section className="grid items-center gap-8 md:grid-cols-[minmax(0,1fr)_auto]">
        <div className="max-w-xl">
          <ModeBadge className="mb-5" />
          <p className="hud-label">AI meeting translation</p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight text-balance sm:text-5xl">Your AI Meeting Assistant</h1>
          <p className="mt-4 text-base text-muted sm:text-lg">Listen, transcribe and translate meetings between English and Turkish, then keep a summary of what was decided.</p>
          <div className="mt-7 flex flex-wrap gap-3">
            <ButtonLink to="/meeting" variant="primary" size="lg" icon={<Mic aria-hidden className="size-5" />}>
              Start New Meeting
              <ArrowRight aria-hidden className="size-4" />
            </ButtonLink>
            <ButtonLink to="/history" size="lg" icon={<Archive aria-hidden className="size-5" />}>
              Meeting Archive
            </ButtonLink>
          </div>
        </div>
        <div className="relative mx-auto">
          <div aria-hidden className="hud-grid pointer-events-none absolute -inset-10 -z-10" />
          <NeuralCore view={view} analyser={null} className="w-[min(78vw,20rem)]" />
        </div>
      </section>

      <section aria-label="Capabilities" className="grid gap-3 sm:grid-cols-3">
        {CAPABILITIES.map(({ icon: Icon, title, text }) => (
          <div key={title} className="surface-card flex gap-4 p-5">
            <span className="grid size-10 shrink-0 place-items-center rounded-xl border border-cyan/25 bg-cyan/10 text-cyan">
              <Icon aria-hidden className="size-5" />
            </span>
            <span>
              <span className="block text-sm font-semibold">{title}</span>
              <span className="mt-1 block text-xs leading-relaxed text-muted">{text}</span>
            </span>
          </div>
        ))}
      </section>

      <section aria-labelledby="recent-heading">
        <div className="mb-4 flex items-center justify-between">
          <h2 id="recent-heading" className="text-lg font-semibold">
            Recent meetings
          </h2>
          <Link to="/history" className="inline-flex items-center gap-1 text-sm font-medium text-cyan hover:text-ink">
            View all <ArrowRight aria-hidden className="size-4" />
          </Link>
        </div>
        <RecentMeetings />
      </section>
    </div>
  )
}
