import type { LanguageCode, MeetingSession, MeetingSummary, ServerInfo, SummaryStatus, TranscriptSegment } from '../types/api'
import { ApiError } from './http'

// Responses are checked here instead of trusted (docs/api.md). Anything missing a required field is rejected with a
// clear error rather than shown half-filled.

type Obj = Record<string, unknown>

const isObj = (v: unknown): v is Obj => !!v && typeof v === 'object' && !Array.isArray(v)
const str = (v: unknown): string | null => (typeof v === 'string' ? v : typeof v === 'number' ? String(v) : null)
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)

function invalid(what: string): never {
  throw new ApiError(`The server sent an unexpected ${what}.`, { kind: 'invalid-response' })
}

function lang(v: unknown, fallback?: LanguageCode): LanguageCode {
  const s = str(v)?.toLowerCase()
  if (s === 'en' || s === 'tr') return s
  if (fallback) return fallback
  return invalid('language code')
}

export function toSession(raw: unknown): MeetingSession {
  if (!isObj(raw)) return invalid('session')
  const id = str(raw.session_id) ?? str(raw.id)
  if (!id) return invalid('session (missing session_id)')
  return {
    session_id: id,
    source_language: lang(raw.source_language),
    target_language: lang(raw.target_language),
    status: str(raw.status) ?? 'unknown',
    created_at: str(raw.created_at),
    ended_at: str(raw.ended_at),
    title: str(raw.title),
    duration_ms: num(raw.duration_ms),
    started_at: str(raw.started_at),
    summary_status: summaryStatus(raw.summary_status),
  }
}

function summaryStatus(v: unknown): SummaryStatus | null {
  const s = str(v)
  return s === 'pending' || s === 'completed' || s === 'failed' ? s : null
}

const strings = (v: unknown): string[] => (Array.isArray(v) ? v.map(str).filter((x): x is string => !!x && !!x.trim()) : [])

export function toSummary(raw: unknown, sessionId: string): MeetingSummary {
  if (!isObj(raw)) return invalid('summary')
  const status = summaryStatus(raw.status)
  if (!status) return invalid('summary (missing status)')
  return {
    session_id: str(raw.session_id) ?? sessionId,
    status,
    overview: str(raw.overview),
    key_points: Array.isArray(raw.key_points)
      ? raw.key_points.filter(isObj).map((k) => ({ title: str(k.title) ?? '', points: strings(k.points) }))
      : [],
    decisions: strings(raw.decisions),
    action_items: strings(raw.action_items),
    open_questions: strings(raw.open_questions),
    provider: str(raw.provider),
    model: str(raw.model),
    ai_generated: raw.ai_generated !== false,
    error_code: str(raw.error_code),
    message: str(raw.message),
    updated_at: str(raw.updated_at),
  }
}

export function toServerInfo(raw: unknown): ServerInfo {
  if (!isObj(raw)) return invalid('health answer')
  const providers = isObj(raw.providers)
    ? Object.fromEntries(Object.entries(raw.providers).filter(([k]) => k !== 'cloud').map(([k, v]) => [k, str(v)]))
    : null
  const named = [str(raw.asr), str(raw.translation), str(raw.summary)]
  const cloud = isObj(raw.providers) && typeof raw.providers.cloud === 'boolean'
    ? raw.providers.cloud
    : named.some((n) => !!n && n.toLowerCase().startsWith('groq'))
  return {
    mode: str(raw.mode) ?? 'real',
    asr: named[0],
    translation: named[1],
    summary: named[2],
    cloud,
    providers,
  }
}

export function toSegment(raw: unknown, ctx?: { sessionId?: string; sequence?: number; source?: LanguageCode; target?: LanguageCode }): TranscriptSegment {
  if (!isObj(raw)) return invalid('segment')
  const seq = num(raw.sequence_number) ?? ctx?.sequence ?? null
  if (seq == null) return invalid('segment (missing sequence_number)')
  return {
    segment_id: str(raw.segment_id) ?? str(raw.id) ?? `${ctx?.sessionId ?? 'segment'}-${seq}`,
    session_id: str(raw.session_id) ?? ctx?.sessionId ?? '',
    sequence_number: seq,
    start_ms: num(raw.start_ms),
    end_ms: num(raw.end_ms),
    source_language: lang(raw.source_language, ctx?.source ?? 'en'),
    target_language: lang(raw.target_language, ctx?.target ?? 'tr'),
    original_text: str(raw.original_text) ?? '',
    translated_text: str(raw.translated_text) ?? '',
    status: str(raw.status) ?? 'completed',
    error_code: str(raw.error_code),
    provider: str(raw.provider),
    asr_provider: str(raw.asr_provider),
    mt_provider: str(raw.mt_provider),
  }
}

/** Accepts `[...]` or `{ segments: [...] }`. */
export function toSegmentList(raw: unknown, sessionId: string): TranscriptSegment[] {
  const list = Array.isArray(raw) ? raw : isObj(raw) && Array.isArray(raw.segments) ? raw.segments : null
  if (!list) return invalid('transcript')
  return list.map((s) => toSegment(s, { sessionId }))
}

/** Accepts `[...]` or `{ sessions: [...] }`. */
export function toSessionList(raw: unknown): MeetingSession[] {
  const list = Array.isArray(raw) ? raw : isObj(raw) && Array.isArray(raw.sessions) ? raw.sessions : null
  if (!list) return invalid('session list')
  return list.map(toSession)
}
