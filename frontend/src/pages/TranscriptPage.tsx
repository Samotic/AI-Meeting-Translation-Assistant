import { ArrowLeft, Calendar, Clock, Download, Hash, Square, Trash2 } from 'lucide-react'
import { SummaryPanel } from '../components/summary/SummaryPanel'
import { AskPanel } from '../components/intelligence/AskPanel'
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ApiError, useApi } from '../api'
import { rowFromSegment } from '../components/meeting/rows'
import { DemoBadge, TranscriptPanels } from '../components/meeting/TranscriptPanels'
import { Button, ButtonLink } from '../components/ui/Button'
import { ConfirmDialog } from '../components/ui/Dialog'
import { EmptyState, ErrorState, LoadingState } from '../components/ui/StateViews'
import { LanguagePairBadge } from '../components/ui/LanguagePair'
import { useToast } from '../components/ui/toastContext'
import { useAsync } from '../hooks/useAsync'
import { useServerCloud } from '../hooks/useServerCloud'
import { downloadTranscript } from '../lib/exportTranscript'
import { durationBetween, formatDateTime, formatDuration, sessionTitle } from '../lib/format'
import { orderSegments } from '../lib/segments'

export function TranscriptPage() {
  const { sessionId = '' } = useParams()
  const api = useApi()
  const toast = useToast()
  const navigate = useNavigate()
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [finishing, setFinishing] = useState(false)
  const demo = api.mode === 'mock'
  const cloud = useServerCloud()

  const result = useAsync(
    async (signal) => {
      const [session, segments] = await Promise.all([api.getSession(sessionId, signal), api.getTranscript(sessionId, signal)])
      return { session, segments: orderSegments(segments) }
    },
    [api, sessionId],
  )

  const back = (
    <ButtonLink to="/history" variant="ghost" size="sm" icon={<ArrowLeft aria-hidden className="size-4" />} className="-ml-2">
      Meeting archive
    </ButtonLink>
  )

  if (result.status === 'loading') {
    return (
      <div className="space-y-6">
        {back}
        <LoadingState label="Loading transcript" rows={4} />
      </div>
    )
  }
  if (result.status === 'error') {
    const notFound = result.error instanceof ApiError && result.error.status === 404
    return (
      <div className="space-y-6">
        {back}
        {notFound ? (
          <EmptyState title="Meeting not found" description={demo ? 'Demo meetings are kept in memory and disappear when the page is reloaded.' : 'It may have been deleted.'} />
        ) : (
          <ErrorState title="Could not load the transcript" message={result.error instanceof Error ? result.error.message : 'Unknown error'} onRetry={result.reload} />
        )}
      </div>
    )
  }

  const { session, segments } = result.data
  const date = formatDateTime(session.created_at)
  const duration = formatDuration(session.duration_ms ?? durationBetween(session.created_at, session.ended_at))

  /** A meeting left open (e.g. the page was reloaded while recording) can be finished here. */
  async function handleFinish() {
    setFinishing(true)
    try {
      await api.finishSession(session.session_id)
      toast('Meeting finished.', 'success')
      result.reload()
    } catch (err) {
      toast(`Could not finish the meeting. ${err instanceof Error ? err.message : ''}`, 'error')
    } finally {
      setFinishing(false)
    }
  }

  async function handleDelete() {
    setDeleting(true)
    try {
      await api.deleteSession(session.session_id)
      toast('Meeting deleted.', 'success')
      navigate('/history', { replace: true })
    } catch (err) {
      toast(`Could not delete the meeting. ${err instanceof Error ? err.message : ''}`, 'error')
      setDeleting(false)
      setConfirmDelete(false)
    }
  }

  return (
    <div className="space-y-6">
      {back}
      <div className="surface-card flex flex-col gap-4 p-5 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <p className="hud-label">Meeting record</p>
          <h1 className="mt-1 truncate text-2xl font-semibold tracking-tight sm:text-3xl">{sessionTitle(session)}</h1>
          <dl className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-muted">
            <div className="flex items-center gap-1.5">
              <dt className="sr-only">Languages</dt>
              <dd>
                <LanguagePairBadge source={session.source_language} target={session.target_language} />
              </dd>
            </div>
            {date && (
              <div className="flex items-center gap-1.5">
                <dt>
                  <Calendar aria-hidden className="size-4" />
                  <span className="sr-only">Started</span>
                </dt>
                <dd>{date}</dd>
              </div>
            )}
            {duration && (
              <div className="flex items-center gap-1.5">
                <dt>
                  <Clock aria-hidden className="size-4" />
                  <span className="sr-only">Duration</span>
                </dt>
                <dd>{duration}</dd>
              </div>
            )}
            <div className="flex items-center gap-1.5">
              <dt>
                <Hash aria-hidden className="size-4" />
                <span className="sr-only">Session ID</span>
              </dt>
              <dd className="font-mono text-xs">{session.session_id}</dd>
            </div>
            <div>
              <dt className="sr-only">Status</dt>
              <dd>{session.status === 'active' ? 'Not finished' : session.status === 'finished' ? 'Finished' : session.status}</dd>
            </div>
          </dl>
        </div>
        <div className="flex shrink-0 flex-wrap gap-2">
          {session.status === 'active' && (
            <Button onClick={() => void handleFinish()} disabled={finishing} icon={<Square aria-hidden className="size-4 fill-current" />}>
              {finishing ? 'Finishing…' : 'Finish meeting'}
            </Button>
          )}
          <Button
            variant="primary"
            icon={<Download aria-hidden className="size-4" />}
            onClick={() => downloadTranscript(session, segments, { demo })}
            disabled={segments.length === 0}
          >
            Export .txt
          </Button>
          <Button variant="ghost" onClick={() => setConfirmDelete(true)} icon={<Trash2 aria-hidden className="size-4" />} aria-label="Delete meeting">
            <span className="hidden sm:inline">Delete</span>
          </Button>
        </div>
      </div>

      {segments.length === 0 ? (
        <EmptyState title="This meeting has no transcript" description="No audio part was transcribed during this meeting." />
      ) : (
        <TranscriptPanels rows={segments.map(rowFromSegment)} source={session.source_language} target={session.target_language} badge={demo ? <DemoBadge /> : undefined} />
      )}

      {session.status === 'active' ? (
        <p className="rounded-xl border border-cyan/25 bg-cyan/[0.06] px-4 py-3 text-sm text-ink">
          This meeting was not finished (for example, the page was reloaded while recording). Recording cannot continue in a new page; press{' '}
          <strong>Finish meeting</strong> to close it and write its summary.
        </p>
      ) : (
        <SummaryPanel
          key={session.session_id}
          sessionId={session.session_id}
          finished={session.status === 'finished'}
          meta={{ title: sessionTitle(session), date, duration }}
          languages={[session.source_language, session.target_language]}
        />
      )}

      {segments.some((s) => s.original_text.trim()) && (
        <AskPanel sessionId={session.session_id} source={session.source_language} target={session.target_language} cloud={cloud} />
      )}

      <ConfirmDialog
        open={confirmDelete}
        title="Delete this meeting?"
        confirmLabel={deleting ? 'Deleting…' : 'Delete'}
        tone="danger"
        busy={deleting}
        onCancel={() => setConfirmDelete(false)}
        onConfirm={() => void handleDelete()}
      >
        The meeting, its transcript and its summary will be permanently deleted from the server. Export it first if you want to keep a copy.
      </ConfirmDialog>
    </div>
  )
}
