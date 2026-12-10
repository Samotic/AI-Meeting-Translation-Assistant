import { FlaskConical, Server, ShieldCheck } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { useApi } from '../api'
import { processingText } from '../lib/privacy'
import { config } from '../lib/config'
import type { ServerInfo } from '../types/api'

function Row({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex flex-col gap-1 py-3 sm:flex-row sm:items-center sm:justify-between">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="text-sm font-medium">{value}</dd>
    </div>
  )
}

export function SettingsPage() {
  const api = useApi()
  const mock = config.apiMode === 'mock'
  const [info, setInfo] = useState<ServerInfo | null>(null)
  const [reachable, setReachable] = useState<boolean | null>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    api.getServerInfo(ctrl.signal).then(
      (i) => {
        setInfo(i)
        setReachable(true)
      },
      () => !ctrl.signal.aborted && setReachable(false),
    )
    return () => ctrl.abort()
  }, [api])

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <p className="hud-label">Configuration</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">Settings</h1>
        <p className="mt-1 text-sm text-muted">The frontend values come from its environment file; the processing details come from the backend.</p>
      </div>

      <section className="surface-card p-5">
        <h2 className="flex items-center gap-2 font-semibold">
          {mock ? <FlaskConical aria-hidden className="size-4 text-amber-300" /> : <Server aria-hidden className="size-4 text-cyan" />}
          Backend connection
        </h2>
        <dl className="mt-2 divide-y divide-line/70">
          <Row label="Mode (VITE_API_MODE)" value={mock ? <span className="text-amber-200">Demo: simulated results</span> : 'Real backend'} />
          <Row label="Backend URL (VITE_API_BASE_URL)" value={<span className="font-mono">{mock ? '— (not used in demo mode)' : config.apiBaseUrl}</span>} />
          {!mock && (
            <Row
              label="Backend status"
              value={reachable === null ? 'Checking…' : reachable ? <span className="text-emerald-200">Reachable</span> : <span className="text-rose-200">Not reachable</span>}
            />
          )}
          {!mock && info && (
            <>
              <Row label="Speech recognition" value={<span className="font-mono">{info.asr ?? 'not configured'}</span>} />
              <Row label="Translation" value={<span className="font-mono">{info.translation ?? 'not configured'}</span>} />
              <Row label="Summary" value={<span className="font-mono">{info.summary ?? 'not configured'}</span>} />
            </>
          )}
          <Row label="Audio part length (VITE_SEGMENT_MS)" value={`${Math.round(config.segmentMs / 1000)} seconds`} />
          <Row label="Languages" value="English, Turkish" />
        </dl>
      </section>

      <section className="surface-card p-5">
        <h2 className="flex items-center gap-2 font-semibold">
          <ShieldCheck aria-hidden className="size-4 text-emerald-300" />
          Privacy
        </h2>
        <ul className="mt-3 list-disc space-y-2 pl-5 text-sm text-muted">
          <li>The microphone is only turned on after you confirm the privacy notice and press “Start recording”. It is released when the meeting ends or you leave the page.</li>
          <li>{processingText(reachable === false ? null : info, mock)}</li>
          <li>Raw audio is not stored by this app. A part that failed is kept in this tab’s memory only, so it can be retried, and is dropped when you leave the page.</li>
          <li>
            {mock
              ? 'Demo meetings are kept in this tab’s memory and disappear on reload.'
              : 'Transcripts, translations and summaries are stored in the backend database so they are still there after a restart. They stay until you delete the meeting, or until the server’s retention clean-up removes finished meetings.'}
          </li>
          <li>
            Each meeting can be opened only with a key that the backend gives this browser; the keys are kept in this browser’s local storage. Clearing site data removes access to those meetings from this
            browser.
          </li>
          <li>Meetings can be deleted at any time from Meeting history or the meeting page.</li>
          <li>Summaries are written by an AI model from the transcript only; they can contain mistakes.</li>
        </ul>
      </section>
    </div>
  )
}
