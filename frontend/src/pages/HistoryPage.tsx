import { Archive, Mic, Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { ApiError, useApi } from '../api'
import { SessionList } from '../components/meeting/SessionList'
import { ButtonLink } from '../components/ui/Button'
import { ConfirmDialog } from '../components/ui/Dialog'
import { EmptyState, ErrorState, LoadingState } from '../components/ui/StateViews'
import { useToast } from '../components/ui/toastContext'
import { useAsync } from '../hooks/useAsync'
import { filterSessions, type ArchiveFilter } from '../lib/archive'
import { sessionTitle } from '../lib/format'
import type { MeetingSession } from '../types/api'

const FILTERS: { value: ArchiveFilter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'finished', label: 'Finished' },
  { value: 'active', label: 'Not finished' },
  { value: 'summary', label: 'With summary' },
]

export function HistoryPage() {
  const api = useApi()
  const toast = useToast()
  const result = useAsync((signal) => api.listSessions(signal), [api])
  const [toDelete, setToDelete] = useState<MeetingSession | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<ArchiveFilter>('all')
  const sessions = result.status === 'success' ? result.data : null
  const visible = useMemo(() => (sessions ? filterSessions(sessions, query, filter) : []), [sessions, query, filter])

  async function confirmDelete() {
    if (!toDelete || deleting) return
    setDeleting(true)
    try {
      await api.deleteSession(toDelete.session_id)
      toast(`Deleted “${sessionTitle(toDelete)}”.`, 'success')
      setToDelete(null)
      result.reload()
    } catch (err) {
      toast(`Could not delete the meeting. ${err instanceof Error ? err.message : ''}`, 'error')
    } finally {
      setDeleting(false)
    }
  }

  let body
  if (result.status === 'loading') body = <LoadingState label="Loading meetings" rows={4} />
  else if (result.status === 'error') {
    body =
      result.error instanceof ApiError && result.error.isNotImplemented ? (
        <EmptyState
          icon={<Archive aria-hidden className="size-6" />}
          title="Meeting history is not available yet"
          description="The backend does not provide the meeting lookup (POST /api/sessions/lookup). A finished meeting can still be opened from the Live Meeting page right after it ends."
        />
      ) : (
        <ErrorState title="Could not load meetings" message={result.error instanceof Error ? result.error.message : 'Unknown error'} onRetry={result.reload} />
      )
  } else if (result.data.length === 0) {
    body = (
      <EmptyState
        title="No meetings yet"
        description="Finished meetings and their transcripts will be listed here."
        action={
          <ButtonLink to="/meeting" variant="primary" icon={<Mic aria-hidden className="size-4" />}>
            Start new meeting
          </ButtonLink>
        }
      />
    )
  } else {
    body = (
      <div className="space-y-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <label className="relative flex-1">
            <span className="sr-only">Search meetings</span>
            <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search by title or date"
              className="h-11 w-full rounded-xl border border-line bg-surface/70 pr-3 pl-9 text-sm text-ink placeholder:text-faint hover:border-line-hi"
            />
          </label>
          <div role="group" aria-label="Filter meetings" className="flex flex-wrap gap-1 rounded-xl border border-line bg-surface/60 p-1">
            {FILTERS.map((f) => (
              <button
                key={f.value}
                type="button"
                aria-pressed={filter === f.value}
                onClick={() => setFilter(f.value)}
                className={
                  filter === f.value
                    ? 'rounded-lg bg-cyan/12 px-3 py-1.5 text-xs font-medium text-cyan'
                    : 'rounded-lg px-3 py-1.5 text-xs font-medium text-muted hover:text-ink'
                }
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>
        <p className="text-xs text-muted" aria-live="polite">
          {visible.length} of {result.data.length} meeting{result.data.length === 1 ? '' : 's'}
        </p>
        {visible.length === 0 ? (
          <EmptyState icon={<Search aria-hidden className="size-6" />} title="No matching meetings" description="Change the search text or the filter." />
        ) : (
          <SessionList sessions={visible} onDelete={setToDelete} />
        )}
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div>
        <p className="hud-label">Archive</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">Meeting archive</h1>
        <p className="mt-1 text-sm text-muted">Meetings recorded in this browser. Open one to read its transcript and summary, or download it.</p>
      </div>
      {body}
      <ConfirmDialog
        open={!!toDelete}
        title="Delete this meeting?"
        confirmLabel={deleting ? 'Deleting…' : 'Delete'}
        tone="danger"
        busy={deleting}
        onCancel={() => setToDelete(null)}
        onConfirm={() => void confirmDelete()}
      >
        “{toDelete ? sessionTitle(toDelete) : ''}”, its transcript and its summary will be permanently deleted from the server.
      </ConfirmDialog>
    </div>
  )
}
