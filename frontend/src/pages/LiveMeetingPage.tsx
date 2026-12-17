import { CheckCircle2, Download, FileText, Info, Mic } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useBlocker } from 'react-router-dom'
import { useApi } from '../api'
import { NeuralCore } from '../components/core/NeuralCore'
import { SystemStatus } from '../components/core/SystemStatus'
import type { Reachability } from '../lib/providers'
import { ModeBadge } from '../components/layout/AppShell'
import { LanguageControls } from '../components/meeting/LanguageControls'
import { MeetingControls } from '../components/meeting/MeetingControls'
import { PrivacyNotice } from '../components/meeting/PrivacyNotice'
import { rowFromLive } from '../components/meeting/rows'
import { DemoBadge, TranscriptPanels } from '../components/meeting/TranscriptPanels'
import { AskPanel } from '../components/intelligence/AskPanel'
import { SummaryPanel } from '../components/summary/SummaryPanel'
import { Button, ButtonLink } from '../components/ui/Button'
import { ConfirmDialog } from '../components/ui/Dialog'
import { ErrorState, Spinner } from '../components/ui/StateViews'
import { useToast } from '../components/ui/toastContext'
import { useLiveMeeting } from '../hooks/useLiveMeeting'
import { config } from '../lib/config'
import { coreView, type SummaryActivity } from '../lib/coreState'
import { downloadTranscript } from '../lib/exportTranscript'
import { formatDuration } from '../lib/format'
import type { LanguagePair } from '../lib/languages'
import { isBusy, isCapturing, pendingUploads } from '../lib/meetingMachine'
import { ackKey, readAck, writeAck } from '../lib/privacy'
import type { ServerInfo, TranscriptSegment } from '../types/api'

export function LiveMeetingPage() {
  const api = useApi()
  const toast = useToast()
  const [pair, setPair] = useState<LanguagePair>({ source: 'en', target: 'tr' })
  const [confirmEnd, setConfirmEnd] = useState(false)
  const [title, setTitle] = useState('')
  const [serverInfo, setServerInfo] = useState<ServerInfo | null>(null)
  const [reachability, setReachability] = useState<Reachability>('checking')
  const [answers, setAnswers] = useState<Record<string, boolean>>({})
  const [summaryActivity, setSummaryActivity] = useState<SummaryActivity>('idle')
  const meeting = useLiveMeeting({ onNotice: (m, tone) => toast(m, tone) })
  const { state, elapsedMs } = meeting
  const { phase, session } = state
  const demo = api.mode === 'mock'
  const busy = isBusy(phase)
  const capturing = isCapturing(phase)
  const pending = pendingUploads(state)
  const canStart = phase === 'idle' || (phase === 'error' && !session)

  // Where audio is processed, for the privacy notice and the status panel.
  useEffect(() => {
    const ctrl = new AbortController()
    api.getServerInfo(ctrl.signal).then(
      (info) => {
        setServerInfo(info)
        setReachability('online')
      },
      () => {
        if (ctrl.signal.aborted) return
        setServerInfo(null)
        setReachability('offline')
      },
    )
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
      if (el && el.closest('button, a, input, select, textarea, [role="dialog"]')) return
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
  const completedSegments = useMemo(() => state.segments.filter((s) => s.result).map((s) => s.result as TranscriptSegment), [state.segments])
  const counts = useMemo(
    () => ({
      done: state.segments.filter((s) => s.state === 'done').length,
      pending,
      failed: state.segments.filter((s) => s.state === 'failed').length,
    }),
    [state.segments, pending],
  )
  // One pulse per part the backend answered with text (a real event).
  const translatedCount = useMemo(() => rows.filter((r) => r.state === 'done' && r.translation).length, [rows])

  const view = coreView(phase, pending, phase === 'completed' ? summaryActivity : 'idle')
  const micBlocked = state.error?.recover === 'start' && /microphone/i.test(state.error.message)

  const newMeeting = useCallback(() => {
    setTitle('')
    meeting.reset()
  }, [meeting])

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
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="hud-label">AI core · live session</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">{session?.title || (session ? 'Meeting in progress' : 'Meeting Translator')}</h1>
        </div>
        <ModeBadge />
      </div>

      {/* Live status for screen readers */}
      <p className="sr-only" role="status" aria-live="assertive">
        {view.label}
      </p>

      {demo && (
        <div className="flex items-start gap-3 rounded-xl border border-amber-400/30 bg-amber-400/[0.07] px-4 py-3 text-sm text-amber-100">
          <Info aria-hidden className="mt-0.5 size-4 shrink-0" />
          <p>
            <strong className="font-semibold">Demo mode.</strong> The microphone is recorded, but the text below is <em>sample text</em> from the built-in demo
            adapter, not speech recognition or translation. Set <code className="font-mono text-xs">VITE_API_MODE=real</code> to use the backend.
          </p>
        </div>
      )}

      {/* Core stage: setup · core · status */}
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,20rem)_minmax(0,1fr)_minmax(0,20rem)]">
        <div className="order-2 space-y-4 xl:order-1">
          <section aria-label="Session setup" className="surface-card space-y-4 p-4 sm:p-5">
            <h2 className="hud-label">Session setup</h2>
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="text-[11px] font-medium tracking-wide text-muted uppercase">Meeting title (optional)</span>
              <input
                type="text"
                value={session ? (session.title ?? '') : title}
                onChange={(e) => setTitle(e.target.value)}
                maxLength={200}
                disabled={!canStart}
                placeholder="e.g. Weekly sync"
                className="h-11 w-full rounded-xl border border-line bg-surface/70 px-3 text-ink placeholder:text-faint hover:border-line-hi disabled:opacity-60"
              />
            </label>
            <LanguageControls pair={sessionLangs} onChange={setPair} disabled={!canStart} available={serverInfo?.languages ?? ['en', 'tr']} />
            {!canStart && <p className="text-xs text-muted">Title and languages are fixed for this meeting.</p>}
          </section>
          {canStart && <PrivacyNotice info={serverInfo} demo={demo} accepted={accepted} onAcceptedChange={changeAccepted} />}
        </div>

        <div className="relative order-1 flex flex-col items-center gap-5 xl:order-2">
          <div aria-hidden className="hud-grid pointer-events-none absolute inset-x-0 top-0 -z-10 mx-auto aspect-square w-full max-w-[34rem]" />
          <NeuralCore view={view} analyser={meeting.analyser} pulseKey={translatedCount} className="w-[min(86vw,26rem)] sm:w-[min(70vw,28rem)]" />
          <div className="sticky bottom-3 z-20 w-full xl:static">
            <MeetingControls
              phase={phase}
              elapsedMs={elapsedMs}
              source={sessionLangs.source}
              target={sessionLangs.target}
              canStart={canStart && accepted}
              startBlockedReason="Read and confirm the privacy notice first"
              micBlocked={micBlocked}
              onStart={startMeeting}
              onPause={() => void meeting.pause()}
              onResume={meeting.resume}
              onEnd={() => setConfirmEnd(true)}
              onRetryFinish={phase === 'error' && session && state.error?.recover === 'finish' ? () => void meeting.retryFinish() : undefined}
              onNewMeeting={newMeeting}
            />
          </div>
          {capturing && <p className="text-center text-xs text-muted">Press Space to pause or resume.</p>}
          {canStart && !accepted && <p className="text-center text-xs text-muted">Confirm the privacy notice to enable the microphone.</p>}
        </div>

        <div className="order-3">
          <SystemStatus session={session} counts={counts} info={serverInfo} reachability={reachability} demo={demo} />
        </div>
      </div>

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
        <div role="status" className="enter-up flex flex-col gap-4 rounded-2xl border border-teal/30 bg-teal/[0.06] p-5 sm:flex-row sm:items-center">
          <CheckCircle2 aria-hidden className="size-6 shrink-0 text-teal" />
          <div className="flex-1">
            <p className="font-semibold text-ink">Meeting finished</p>
            <p className="text-sm text-muted">
              {demo ? 'The demo session is kept in memory until you reload the page.' : 'The server confirmed the session is finished and saved.'}
              {formatDuration(elapsedMs) && ` Duration ${formatDuration(elapsedMs)}.`}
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
              onClick={newMeeting}
              icon={<Mic aria-hidden className="size-4" />}
            >
              New meeting
            </Button>
          </div>
        </div>
      )}

      <TranscriptPanels
        rows={rows}
        source={sessionLangs.source}
        target={sessionLangs.target}
        live={capturing}
        badge={demo ? <DemoBadge /> : undefined}
        emptyText={
          capturing
            ? `Listening… text appears after each ${Math.round(config.segmentMs / 1000)}-second part is processed.`
            : 'Text will appear here once you start recording.'
        }
      />

      {phase === 'completed' && session && (
        <SummaryPanel
          key={session.session_id}
          sessionId={session.session_id}
          finished
          autoGenerate
          meta={{ title: session.title, duration: formatDuration(elapsedMs) }}
          onActivity={setSummaryActivity}
          languages={[session.source_language, session.target_language]}
        />
      )}

      {phase === 'completed' && session && completedSegments.some((s) => s.original_text.trim()) && (
        <AskPanel sessionId={session.session_id} source={session.source_language} target={session.target_language} cloud={!!serverInfo?.cloud} />
      )}

      <p className="text-center text-xs text-faint">
        Audio is sent in {Math.round(config.segmentMs / 1000)}-second parts{' '}
        {demo
          ? 'to the in-browser demo adapter only'
          : serverInfo?.cloud
            ? 'to the backend, which uses Groq’s cloud service for part of the processing (see the privacy notice)'
            : 'to the backend for speech recognition and translation'}
        . It is not stored in your browser.
      </p>

      <ConfirmDialog open={confirmEnd} title="End the meeting?" confirmLabel="End meeting" tone="danger" onCancel={() => setConfirmEnd(false)} onConfirm={handleEnd}>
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
