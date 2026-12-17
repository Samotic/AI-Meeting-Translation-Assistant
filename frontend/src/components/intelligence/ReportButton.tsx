import { FileDown } from 'lucide-react'
import { useId, useState } from 'react'
import { ApiError, useApi } from '../../api'
import type { LanguageCode } from '../../types/api'
import { Button } from '../ui/Button'
import { useToast } from '../ui/toastContext'

function reportFileName(sessionId: string, language: LanguageCode, now: Date = new Date()): string {
  const id = sessionId.replace(/[^a-zA-Z0-9_-]/g, '').slice(0, 12) || 'meeting'
  return `meeting-report-${now.toISOString().slice(0, 10)}-${id}-${language}.pdf`
}

function save(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/**
 * Download the meeting report as a PDF, made by the server from this
 * meeting's stored summary, extracted details and (optionally) transcript,
 * in the language shown. Demo mode has no server, so the button is disabled
 * there with the reason.
 */
export function ReportButton({ sessionId, language, demo }: { sessionId: string; language: LanguageCode; demo: boolean }) {
  const api = useApi()
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const [withTranscript, setWithTranscript] = useState(false)
  const checkId = useId()

  async function download() {
    setBusy(true)
    try {
      const blob = await api.downloadReport(sessionId, { language, includeTranscript: withTranscript })
      save(blob, reportFileName(sessionId, language))
      toast('PDF report downloaded.', 'success')
    } catch (err) {
      toast(`Could not create the PDF report. ${err instanceof ApiError ? err.message : ''}`, 'error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button
        size="sm"
        variant="ghost"
        onClick={() => void download()}
        disabled={busy || demo}
        title={demo ? 'PDF reports are made by the backend; demo mode has no backend.' : undefined}
        icon={<FileDown aria-hidden className="size-4" />}
      >
        {busy ? 'Creating PDF…' : 'PDF report'}
      </Button>
      <label htmlFor={checkId} className="inline-flex items-center gap-1.5 text-xs text-muted">
        <input id={checkId} type="checkbox" checked={withTranscript} disabled={demo} onChange={(e) => setWithTranscript(e.target.checked)} className="accent-[var(--color-cyan)]" />
        with transcript
      </label>
    </span>
  )
}
