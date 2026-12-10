import type { MeetingSession } from '../types/api'
import { formatDateTime, sessionTitle } from './format'

export type ArchiveFilter = 'all' | 'finished' | 'active' | 'summary'

/**
 * Lower-case and fold Turkish dotted/dotless i (I ı İ i → i) and accents, so
 * "HAFTALIK" finds "Haftalık" whatever the browser's locale is.
 */
export function foldText(text: string): string {
  return text
    .toLowerCase()
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/ı/g, 'i')
}

/** Search by title or shown date (case- and accent-insensitive), then filter by status. */
export function filterSessions(sessions: readonly MeetingSession[], query: string, filter: ArchiveFilter): MeetingSession[] {
  const q = foldText(query.trim())
  return sessions.filter((s) => {
    if (filter === 'finished' && s.status !== 'finished') return false
    if (filter === 'active' && s.status !== 'active') return false
    if (filter === 'summary' && s.summary_status !== 'completed') return false
    if (!q) return true
    const haystack = foldText(`${sessionTitle(s)} ${formatDateTime(s.created_at) ?? ''} ${s.source_language} ${s.target_language}`)
    return haystack.includes(q)
  })
}
