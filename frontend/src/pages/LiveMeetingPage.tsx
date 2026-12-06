import { CheckCircle2, Download, FileText, Info, Mic, Pause, Play, RotateCw, Square } from 'lucide-react'
import { PrivacyNotice } from '../components/meeting/PrivacyNotice'
import { ackKey, readAck, writeAck } from '../lib/privacy'
import { SummaryPanel } from '../components/summary/SummaryPanel'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useBlocker } from 'react-router-dom'
import { useApi } from '../api'
import { ModeBadge } from '../components/layout/AppShell'
import { AudioVisualizer } from '../components/meeting/AudioVisualizer'
import { LanguageControls } from '../components/meeting/LanguageControls'
import { RecordingStatus } from '../components/meeting/RecordingStatus'
import { rowFromLive } from '../components/meeting/rows'
import { DemoBadge, TranscriptPanels } from '../components/meeting/TranscriptPanels'
import { Button, ButtonLink } from '../components/ui/Button'
import { ConfirmDialog } from '../components/ui/Dialog'
import { ErrorState, Spinner } from '../components/ui/StateViews'
import { useToast } from '../components/ui/toastContext'
import { useLiveMeeting } from '../hooks/useLiveMeeting'
import { config } from '../lib/config'
import { downloadTranscript } from '../lib/exportTranscript'
import { shortId } from '../lib/format'
import type { LanguagePair } from '../lib/languages'
import { isBusy, isCapturing, pendingUploads, phaseLabel } from '../lib/meetingMachine'
import type { ServerInfo, TranscriptSegment } from '../types/api'

export function LiveMeetingPage() {
  const api = useApi()
  const toast = useToast()
  const [pair, setPair] = useState<LanguagePair>({ source: 'en', target: 'tr' })
  const [confirmEnd, setConfirmEnd] = useState(false)
  const [title, setTitle] = useState('')
  const [serverInfo, setServerInfo] = useState<ServerInfo | null>(null)
  const [answers, setAnswers] = useState<Record<string, boolean>>({})
  const meeting = useLiveMeeting({ onNotice: (m, tone) => toast(m, tone) })
  const { state, elapsedMs } = meeting
  const { phase, session } = state
  const demo = api.mode === 'mock'
  const busy = isBusy(phase)
  const capturing = isCapturing(phase)
  const pending = pendingUploads(state)
  const canStart = phase === 'idle' || (phase === 'error' && !session)

  // Where audio is processed, for the privacy notice (asked once per visit).
  useEffect(() => {
    const ctrl = new AbortController()
    api.getServerInfo(ctrl.signal).then(setServerInfo, () => setServerInfo(null))
    return () => ctrl.abort()
  }, [api])

  // The confirmation is remembered per processing location; a change (e.g. Groq enabled) asks again.
  const key = ackKey(serverInfo, demo)
  const accepted = answers[key] ?? readAck(key)
  const changeAccepted = (v: boolean) => {
    writeAck(key, v)
    setAnswers((a) => ({ ...a, [key]: v }))
  }
  const startMeeting = () => void meeting.start(pair, title)

  // Block in-app navigation and tab close while a meeting is in progress.
  const blocker = useBlocker(({ currentLocation, nextLocation }) => busy && currentLocation.pathname !== nextLocation.pathname)
  useEffect(() => {
    if (!busy) return
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault()
      e.returnValue = ''
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [busy])

  // Space toggles pause/resume when focus is not in a form control.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.code !== 'Space' || e.repeat) return
      const el = e.target as HTMLElement | null
      if (el && (el.closest('button, a, input, select, textarea, [role="dialog"]'))) return
      if (phase === 'recording') {
        e.preventDefault()
        void meeting.pause()
      } else if (phase === 'paused') {
        e.preventDefault()
        meeting.resume()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [phase, meeting])

  const rows = useMemo(() => state.segments.map((s) => rowFromLive(s, meeting.retrySegment)), [state.segments, meeting.retrySegment])
  const sessionLangs = session ? { source: session.source_language, target: session.target_language } : pair
  const completedSegments = useMemo(
    () => state.segments.filter((s) => s.result).map((s) => s.result as TranscriptSegment),
    [state.segments],
  )

  const handleEnd = useCallback(() => {
    setConfirmEnd(false)
    void meeting.end()
  }, [meeting])

  const statusMessage =
    phase === 'requesting-permission'
      ? 'Waiting for microphone permission. Allow access in the browser prompt.'
      : phase === 'processing'
        ? pending > 0
          ? `Finishing: waiting for ${pending} part${pending === 1 ? '' : 's'} to be processed…`
          : 'Saving the meeting…'
        : phase === 'stopping'
          ? 'Stopping the microphone…'
          : null

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Meeting Translator</h1>
          <p className="mt-1 text-sm text-muted">
            {session ? (
              <>
                Session <span className="font-mono text-ink/80">{shortId(session.session_id)}</span>
              </>
            ) : (
              'Choose the languages, then start recording.'
            )}
          </p>
        </div>
        <ModeBadge />
      </div>

      {/* Live status for screen readers */}
      <p className="sr-only" role="status" aria-live="assertive">
        {phaseLabel(phase)}
      </p>

      {/* Controls row */}
      <div className="surface-card flex flex-col gap-4 p-4 sm:p-5 lg:flex-row lg:items-end lg:justify-between">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end">
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="font-medium text-muted">Meeting title (optional)</span>
            <input
              type="text"
              value={session ? (session.title ?? '') : title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={200}
              disabled={!canStart}
              placeholder="e.g. Weekly sync"
              className="h-11 w-full rounded-xl border border-line bg-card px-3 text-ink placeholder:text-muted/60 disabled:opacity-60 sm:w-56"
            />
          </label>
          <LanguageControls pair={sessionLangs} onChange={setPair} disabled={!canStart} />
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <RecordingStatus phase={phase} elapsedMs={elapsedMs} />
        </div>
      </div>

      {demo && (
        <div className="flex items-start gap-3 rounded-xl border border-amber-400/30 bg-amber-400/[0.07] px-4 py-3 text-sm text-amber-100">
          <Info aria-hidden className="mt-0.5 size-4 shrink-0" />
          <p>
            <strong className="font-semibold">Demo mode.</strong> The microphone is recorded, but the text below is <em>sample text</em> from the built-in demo
            adapter, not speech recognition or translation. Set <code className="font-mono text-xs">VITE_API_MODE=real</code> to use the backend.
          </p>
        </div>
      )}

      {state.error && (
        <ErrorState
          title={state.error.recover === 'start' ? 'Could not start the meeting' : 'Could not finish the meeting'}
          message={state.error.message}
          onRetry={state.error.recover === 'start' ? (accepted ? startMeeting : undefined) : () => void meeting.retryFinish()}
        />
      )}

      {statusMessage && (
        <p className="flex items-center gap-2 text-sm text-muted" role="status">
          <Spinner /> {statusMessage}
        </p>
      )}

      {phase === 'completed' && session && (
        <div role="status" className="flex flex-col gap-4 rounded-2xl border border-emerald-400/30 bg-emerald-400/[0.07] p-5 sm:flex-row sm:items-center">
          <CheckCircle2 aria-hidden className="size-6 shrink-0 text-success" />
          <div className="flex-1">
            <p className="font-semibold text-emerald-100">Meeting finished</p>
            <p className="text-sm text-emerald-100/75">
              {demo ? 'The demo session is kept in memory until you reload the page.' : 'The server confirmed the session is finished.'}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <ButtonLink to={`/history/${encodeURIComponent(session.session_id)}`} icon={<FileText aria-hidden className="size-4" />}>
              Open transcript
            </ButtonLink>
            <Button
              icon={<Download aria-hidden className="size-4" />}
              onClick={() => downloadTranscript(session, completedSegments, { demo })}
              disabled={completedSegments.length === 0}
            >
              Export .txt
            </Button>
            <Button
              variant="primary"
              onClick={() => {
                setTitle('')
                meeting.reset()
              }}
              icon={<Mic aria-hidden className="size-4" />}
            >
              New meeting
            </Button>
          </div>
        </div>
      )}

      {canStart && <PrivacyNotice info={serverInfo} demo={demo} accepted={accepted} onAcceptedChange={changeAccepted} />}

      <TranscriptPanels
        rows={rows}
        source={sessionLangs.source}
        target={sessionLangs.target}
        badge={demo ? <DemoBadge /> : undefined}
        emptyText={
          capturing
            ? `Listening… text appears after each ${Math.round(config.segmentMs / 1000)}-second part is processed.`
            : 'Text will appear here once you start recording.'
        }
      />

      {phase === 'completed' && session && <SummaryPanel key={session.session_id} sessionId={session.session_id} finished autoGenerate />}

      <AudioVisualizer
        analyser={meeting.analyser}
        active={phase === 'recording'}
        label={phase === 'recording' ? 'Microphone is on' : phase === 'paused' ? 'Paused, microphone not recording' : 'Microphone is off'}
      />

      {/* Session controls */}
      <div className="flex flex-col items-stretch justify-center gap-3 sm:flex-row sm:items-center">
        {(phase === 'idle' || (phase === 'error' && !session)) && (
          <Button variant="primary" size="lg" onClick={startMeeting} disabled={!accepted} icon={<Mic aria-hidden className="size-5" />} title={accepted ? undefined : 'Read and confirm the privacy notice first'}>
            Start recording
          </Button>
        )}
        {phase === 'requesting-permission' && (
          <Button variant="primary" size="lg" disabled icon={<Spinner />}>
            Starting…
          </Button>
        )}
        {phase === 'recording' && (
          <Button variant="primary" size="lg" onClick={() => void meeting.pause()} icon={<Pause aria-hidden className="size-5" />}>
            Pause
          </Button>
        )}
        {phase === 'paused' && (
          <Button variant="primary" size="lg" onClick={meeting.resume} icon={<Play aria-hidden className="size-5" />}>
            Resume
          </Button>
        )}
        {capturing && (
          <Button size="lg" onClick={() => setConfirmEnd(true)} icon={<Square aria-hidden className="size-4 fill-current" />}>
            End meeting
          </Button>
        )}
        {phase === 'error' && session && state.error?.recover === 'finish' && (
          <Button size="lg" onClick={() => void meeting.retryFinish()} icon={<RotateCw aria-hidden className="size-4" />}>
            Retry saving
          </Button>
        )}
      </div>
      {capturing && <p className="text-center text-xs text-muted">Tip: press Space to pause or resume.</p>}

      <p className="text-center text-xs text-muted/80">
        Audio is sent in {Math.round(config.segmentMs / 1000)}-second parts {demo ? 'to the in-browser demo adapter only' : serverInfo?.cloud ? 'to the backend, which uses Groq’s cloud service for part of the processing (see the privacy notice)' : 'to the backend for speech recognition and translation'}.
        It is not stored in your browser.
      </p>

      <ConfirmDialog
        open={confirmEnd}
        title="End the meeting?"
        confirmLabel="End meeting"
        tone="danger"
        onCancel={() => setConfirmEnd(false)}
        onConfirm={handleEnd}
      >
        Recording stops, the remaining audio is processed and the session is finalised. You cannot add more audio to this meeting.
      </ConfirmDialog>

      <ConfirmDialog
        open={blocker.state === 'blocked'}
        title="Leave this meeting?"
        confirmLabel="Leave"
        cancelLabel="Stay"
        tone="danger"
        onCancel={() => blocker.reset?.()}
        onConfirm={() => {
          meeting.abandon()
          blocker.proceed?.()
        }}
      >
        Recording will stop and parts that are still being processed will be lost. The session will not be finalised. Use “End meeting” to finish it properly.
      </ConfirmDialog>
    </div>
  )
}
