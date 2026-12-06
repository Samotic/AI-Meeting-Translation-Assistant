import type { MeetingSession, TranscriptSegment } from '../types/api'
import { formatTimeRange } from './format'
import { languageName } from './languages'
import { isFailedSegment, isSilentSegment, isTranslationFailed, orderSegments } from './segments'

export interface ExportOptions {
  /** Shown in the header so demo output is never mistaken for real output. */
  demo?: boolean
  exportedAt?: Date
}

/** Build a plain-text transcript. Lines end with \n; Turkish characters are kept as-is. */
export function buildTranscriptText(
  session: MeetingSession,
  segments: readonly TranscriptSegment[],
  options: ExportOptions = {},
): string {
  const src = session.source_language
  const tgt = session.target_language
  const lines: string[] = [
    'AI Meeting Translation Assistant — Transcript',
    '='.repeat(45),
  ]
  if (options.demo) {
    lines.push('DEMO MODE: simulated results, not produced by speech recognition or translation.')
  }
  if (session.title) lines.push(`Title: ${session.title}`)
  lines.push(`Session: ${session.session_id}`)
  lines.push(`Languages: ${languageName(src)} (${src}) -> ${languageName(tgt)} (${tgt})`)
  if (session.created_at) lines.push(`Started: ${session.created_at}`)
  if (session.ended_at) lines.push(`Ended: ${session.ended_at}`)
  lines.push(`Exported: ${(options.exportedAt ?? new Date()).toISOString()}`)
  lines.push('')

  const ordered = orderSegments(segments)
  const usable = ordered.filter((s) => !isSilentSegment(s))
  if (usable.length === 0) {
    lines.push('(No transcribed segments.)')
  }
  for (const seg of usable) {
    const time = formatTimeRange(seg.start_ms, seg.end_ms)
    lines.push(`[#${seg.sequence_number}${time ? ` · ${time}` : ''}]`)
    if (isTranslationFailed(seg)) {
      // Speech was recognised but the translation failed (MT_FAILED).
      lines.push(`${src.toUpperCase()}: ${seg.original_text}`)
      lines.push(`${tgt.toUpperCase()}: (Translation failed${seg.error_code ? `: ${seg.error_code}` : ''})`)
    } else if (isFailedSegment(seg)) {
      lines.push(`(Processing failed${seg.error_code ? `: ${seg.error_code}` : ''})`)
    } else {
      lines.push(`${src.toUpperCase()}: ${seg.original_text}`)
      lines.push(`${tgt.toUpperCase()}: ${seg.translated_text}`)
    }
    lines.push('')
  }
  return lines.join('\n')
}

export function transcriptFileName(session: MeetingSession, now: Date = new Date()): string {
  const date = now.toISOString().slice(0, 10)
  const id = session.session_id.replace(/[^a-zA-Z0-9_-]/g, '').slice(0, 12) || 'session'
  return `transcript-${date}-${id}.txt`
}

/**
 * Create the export file. A UTF-8 byte order mark is added so editors such
 * as Windows Notepad show Turkish characters (ç, ğ, ı, İ, ö, ş, ü) correctly.
 */
export function transcriptBlob(text: string): Blob {
  return new Blob(['﻿', text], { type: 'text/plain;charset=utf-8' })
}

export function downloadTranscript(session: MeetingSession, segments: readonly TranscriptSegment[], options?: ExportOptions): void {
  const blob = transcriptBlob(buildTranscriptText(session, segments, options))
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = transcriptFileName(session)
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
