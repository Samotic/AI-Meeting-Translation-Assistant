import { History, Mic } from 'lucide-react'
import { useState } from 'react'
import { ApiError, useApi } from '../api'
import { SessionList } from '../components/meeting/SessionList'
import { sessionTitle } from '../lib/format'
import { ButtonLink } from '../components/ui/Button'
import { ConfirmDialog } from '../components/ui/Dialog'
import { EmptyState, ErrorState, LoadingState } from '../components/ui/StateViews'
import { useToast } from '../components/ui/toastContext'
import { useAsync } from '../hooks/useAsync'
import type { MeetingSession } from '../types/api'

export function HistoryPage() {
  const api = useApi()
  const toast = useToast()
  const result = useAsync((signal) => api.listSessions(signal), [api])
  const [toDelete, setToDelete] = useState<MeetingSession | null>(null)
  const [deleting, setDeleting] = useState(false)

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
          icon={<History aria-hidden className="size-6" />}
          title="Meeting history is not available yet"
          description="The backend does not provide a session list (GET /api/sessions) yet. A finished meeting can still be opened from the Live Meeting page right after it ends."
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
    body = <SessionList sessions={result.data} onDelete={setToDelete} />
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Meeting history</h1>
        <p className="mt-1 text-sm text-muted">Open a meeting to read its transcript or download it as a text file.</p>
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
        “{toDelete ? sessionTitle(toDelete) : ''}” and its transcript will be permanently deleted from the server.
      </ConfirmDialog>
    </div>
  )
}
