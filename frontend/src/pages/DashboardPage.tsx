import { ArrowRight, FileText, History, Languages, Mic } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ApiError, useApi } from '../api'
import { ModeBadge } from '../components/layout/AppShell'
import { SessionList } from '../components/meeting/SessionList'
import { ButtonLink } from '../components/ui/Button'
import { EmptyState, ErrorState, LoadingState } from '../components/ui/StateViews'
import { useAsync } from '../hooks/useAsync'

const FEATURES = [
  { to: '/meeting', icon: Mic, title: 'Live transcription', text: 'Speech is recorded in short parts and converted to text.' },
  { to: '/meeting', icon: Languages, title: 'AI translation', text: 'Each part is translated between English and Turkish.' },
  { to: '/history', icon: FileText, title: 'Meeting history', text: 'Review finished meetings and download transcripts.' },
]

function HeroWave() {
  return (
    <svg viewBox="0 0 420 160" aria-hidden className="pointer-events-none absolute -top-6 right-0 hidden h-44 w-auto opacity-90 md:block">
      <defs>
        <linearGradient id="wave" x1="0" x2="1">
          <stop offset="0" stopColor="#38BDF8" stopOpacity="0" />
          <stop offset=".35" stopColor="#38BDF8" />
          <stop offset=".7" stopColor="#6366F1" />
          <stop offset="1" stopColor="#A78BFA" stopOpacity=".2" />
        </linearGradient>
      </defs>
      {[0, 1, 2, 3, 4].map((i) => (
        <path
          key={i}
          d={`M0 ${80 + i * 2} C 70 ${80 - 50 + i * 8}, 120 ${80 + 60 - i * 10}, 200 ${80 - i * 3} S 330 ${80 - 55 + i * 9}, 420 ${80 + i * 2}`}
          fill="none"
          stroke="url(#wave)"
          strokeWidth={2.2 - i * 0.3}
          opacity={1 - i * 0.16}
        />
      ))}
    </svg>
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
          icon={<History aria-hidden className="size-6" />}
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
  return <SessionList sessions={result.data.slice(0, 5)} />
}

export function DashboardPage() {
  return (
    <div className="space-y-10">
      <section className="relative">
        <HeroWave />
        <div className="relative max-w-xl">
          <ModeBadge className="mb-4" />
          <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">Your AI Meeting Assistant</h1>
          <p className="mt-3 text-base text-muted sm:text-lg">Transcribe, translate and review meetings in one place.</p>
          <div className="mt-6 flex flex-wrap gap-3">
            <ButtonLink to="/meeting" variant="primary" size="lg" icon={<Mic aria-hidden className="size-5" />}>
              Start New Meeting
              <ArrowRight aria-hidden className="size-4" />
            </ButtonLink>
            <ButtonLink to="/history" size="lg" icon={<History aria-hidden className="size-5" />}>
              Meeting History
            </ButtonLink>
          </div>
        </div>
      </section>

      <section aria-label="Features" className="grid gap-4 sm:grid-cols-3">
        {FEATURES.map(({ to, icon: Icon, title, text }) => (
          <Link key={title} to={to} className="surface-card group flex gap-4 p-5 transition-colors hover:border-indigo-400/40">
            <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-indigo-500/15 text-indigo-200 group-hover:bg-indigo-500/25">
              <Icon aria-hidden className="size-5" />
            </span>
            <span>
              <span className="block text-sm font-semibold">{title}</span>
              <span className="mt-1 block text-xs leading-relaxed text-muted">{text}</span>
            </span>
          </Link>
        ))}
      </section>

      <section aria-labelledby="recent-heading">
        <div className="mb-4 flex items-center justify-between">
          <h2 id="recent-heading" className="text-lg font-semibold">
            Recent meetings
          </h2>
          <Link to="/history" className="inline-flex items-center gap-1 text-sm font-medium text-sky-300 hover:text-sky-200">
            View all <ArrowRight aria-hidden className="size-4" />
          </Link>
        </div>
        <RecentMeetings />
      </section>
    </div>
  )
}
