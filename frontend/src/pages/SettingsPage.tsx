import { FlaskConical, Server, ShieldCheck } from 'lucide-react'
import type { ReactNode } from 'react'
import { config } from '../lib/config'

function Row({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex flex-col gap-1 py-3 sm:flex-row sm:items-center sm:justify-between">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="text-sm font-medium">{value}</dd>
    </div>
  )
}

export function SettingsPage() {
  const mock = config.apiMode === 'mock'
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Settings</h1>
        <p className="mt-1 text-sm text-muted">These values come from the frontend's environment file and are read when the app starts.</p>
      </div>

      <section className="surface-card p-5">
        <h2 className="flex items-center gap-2 font-semibold">
          {mock ? <FlaskConical aria-hidden className="size-4 text-amber-300" /> : <Server aria-hidden className="size-4 text-sky-300" />}
          Backend connection
        </h2>
        <dl className="mt-2 divide-y divide-line">
          <Row label="Mode (VITE_API_MODE)" value={mock ? <span className="text-amber-200">Demo: simulated results</span> : 'Real backend'} />
          <Row label="Backend URL (VITE_API_BASE_URL)" value={<span className="font-mono">{mock ? '— (not used in demo mode)' : config.apiBaseUrl}</span>} />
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
          <li>The microphone is only turned on after you press “Start recording”, and it is released when the meeting ends or you leave the page.</li>
          <li>Audio and transcripts are not saved in browser storage.</li>
          <li>
            {mock
              ? 'In demo mode no audio leaves this browser tab.'
              : 'Audio parts are sent to the backend. Depending on the backend configuration, speech recognition may run on a third-party service (for example Groq Whisper) or locally on the server.'}
          </li>
          <li>Meetings can be deleted from the meeting history page.</li>
        </ul>
      </section>
    </div>
  )
}
