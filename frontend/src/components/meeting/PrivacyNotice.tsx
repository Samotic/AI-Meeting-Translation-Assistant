import { Cloud, HardDrive, ShieldCheck } from 'lucide-react'
import { processingText } from '../../lib/privacy'
import type { ServerInfo } from '../../types/api'

/**
 * Shown before the microphone is turned on. "Start recording" stays disabled
 * until the user confirms they have read it.
 */
export function PrivacyNotice({
  info,
  demo,
  accepted,
  onAcceptedChange,
}: {
  info: ServerInfo | null
  demo: boolean
  accepted: boolean
  onAcceptedChange: (v: boolean) => void
}) {
  const cloud = !demo && (info?.cloud ?? true)
  return (
    <section aria-label="Privacy notice" className="surface-card flex flex-col gap-3 p-4 text-sm sm:p-5">
      <h2 className="flex items-center gap-2 font-semibold">
        <ShieldCheck aria-hidden className="size-4 text-emerald-300" /> Before you record
      </h2>
      <ul className="space-y-2 text-muted">
        <li>The microphone is used only while this meeting is recording. Tell the other participants that you are recording.</li>
        <li className="flex gap-2">
          {cloud ? <Cloud aria-hidden className="mt-0.5 size-4 shrink-0 text-amber-300" /> : <HardDrive aria-hidden className="mt-0.5 size-4 shrink-0 text-sky-300" />}
          <span>{processingText(info, demo)}</span>
        </li>
        <li>
          Raw audio is not stored by this app. The transcript, translation and summary are {demo ? 'kept in this tab until you reload it' : 'saved on the backend'} so you can open them
          later from History, and you can delete the meeting there at any time.
        </li>
      </ul>
      <label className="flex items-center gap-2 font-medium text-ink">
        <input type="checkbox" className="size-4 accent-indigo-500" checked={accepted} onChange={(e) => onAcceptedChange(e.target.checked)} />
        I understand and the participants agree to be recorded
      </label>
    </section>
  )
}
