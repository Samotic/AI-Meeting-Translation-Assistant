/** 83_000 -> "01:23", 3_723_000 -> "1:02:03". Negative / invalid -> "00:00". */
export function formatClock(ms: number): string {
  const total = Number.isFinite(ms) && ms > 0 ? Math.floor(ms / 1000) : 0
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  const mm = String(m).padStart(2, '0')
  const ss = String(s).padStart(2, '0')
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`
}

/** Human duration: "45 s", "14 min", "1 h 05 min". */
export function formatDuration(ms: number | null | undefined): string | null {
  if (ms == null || !Number.isFinite(ms) || ms < 0) return null
  const totalSec = Math.round(ms / 1000)
  if (totalSec < 60) return `${totalSec} s`
  const totalMin = Math.round(totalSec / 60)
  if (totalMin < 60) return `${totalMin} min`
  const h = Math.floor(totalMin / 60)
  return `${h} h ${String(totalMin % 60).padStart(2, '0')} min`
}

/** Duration between two ISO dates, if both are present and valid. */
export function durationBetween(start?: string | null, end?: string | null): number | null {
  if (!start || !end) return null
  const a = Date.parse(start)
  const b = Date.parse(end)
  if (Number.isNaN(a) || Number.isNaN(b) || b < a) return null
  return b - a
}

export function formatDateTime(iso: string | null | undefined, locale?: string): string | null {
  if (!iso) return null
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return null
  return d.toLocaleString(locale, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function formatTimeRange(start: number | null, end: number | null): string | null {
  if (start == null) return null
  return end != null ? `${formatClock(start)} – ${formatClock(end)}` : formatClock(start)
}

export function shortId(id: string): string {
  return id.length > 8 ? id.slice(0, 8) : id
}

export function sessionTitle(s: { title?: string | null; session_id: string }): string {
  return s.title?.trim() || `Meeting ${shortId(s.session_id)}`
}
