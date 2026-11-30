import type { LanguageCode, MeetingApi, MeetingSession, TranscriptSegment } from '../types/api'
import { ApiError } from './http'

/**
 * DEMO ADAPTER — NOT REAL AI.
 *
 * Used only when VITE_API_MODE=mock. It ignores the audio content and returns
 * fixed sample sentences so the interface can be shown before the backend
 * exists. The UI labels everything from this adapter as "Demo mode". Data is
 * kept in memory only and disappears on page reload.
 */

const SAMPLE_PAIRS: ReadonlyArray<Record<LanguageCode, string>> = [
  { en: "Welcome to today's meeting. Let's discuss our project progress.", tr: 'Bugünkü toplantıya hoş geldiniz. Projemizin ilerlemesini konuşalım.' },
  { en: 'The speech recognition service is ready for integration.', tr: 'Konuşma tanıma servisi entegrasyona hazır.' },
  { en: 'Next week we will connect the frontend to the backend.', tr: 'Gelecek hafta ön yüzü arka uca bağlayacağız.' },
  { en: 'Please review the pull request before Friday.', tr: 'Lütfen çekme isteğini cuma gününden önce inceleyin.' },
  { en: 'Translation quality looks good for short sentences.', tr: 'Kısa cümlelerde çeviri kalitesi iyi görünüyor.' },
  { en: 'Thank you everyone, see you at the next meeting.', tr: 'Herkese teşekkürler, bir sonraki toplantıda görüşürüz.' },
]

export interface MockOptions {
  /** Simulated processing delay per segment, in ms. */
  latencyMs?: number
  now?: () => Date
}

const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    if (signal?.aborted) return reject(new ApiError('Request was cancelled.', { kind: 'aborted' }))
    const t = setTimeout(resolve, ms)
    signal?.addEventListener('abort', () => {
      clearTimeout(t)
      reject(new ApiError('Request was cancelled.', { kind: 'aborted' }))
    }, { once: true })
  })

export function createMockApi(opts: MockOptions = {}): MeetingApi {
  const latency = opts.latencyMs ?? 900
  const now = opts.now ?? (() => new Date())
  const sessions = new Map<string, MeetingSession>()
  const segments = new Map<string, TranscriptSegment[]>()
  let counter = 0

  const notFound = () =>
    new ApiError('Session not found.', { kind: 'http', status: 404, code: 'SESSION_NOT_FOUND' })

  const get = (id: string) => {
    const s = sessions.get(id)
    if (!s) throw notFound()
    return s
  }

  return {
    mode: 'mock',

    async createSession(req, signal) {
      await sleep(250, signal)
      counter += 1
      const id = `demo-${now().getTime().toString(36)}-${counter}`
      const session: MeetingSession = {
        session_id: id,
        source_language: req.source_language,
        target_language: req.target_language,
        status: 'active',
        created_at: now().toISOString(),
        ended_at: null,
        title: `Demo meeting ${counter}`,
      }
      sessions.set(id, session)
      segments.set(id, [])
      return { ...session }
    },

    async uploadSegment(sessionId, req, signal) {
      await sleep(latency, signal)
      const session = get(sessionId)
      if (session.status !== 'active') {
        throw new ApiError('Session is already finished.', { kind: 'http', status: 409, code: 'SESSION_FINISHED' })
      }
      const list = segments.get(sessionId)!
      const existing = list.find((s) => s.sequence_number === req.sequence_number)
      if (existing) return { ...existing } // idempotent re-upload

      const base = {
        segment_id: `${sessionId}-${req.sequence_number}`,
        session_id: sessionId,
        sequence_number: req.sequence_number,
        start_ms: Math.round(req.chunk_start_ms),
        end_ms: Math.round(req.chunk_start_ms + req.duration_ms),
        source_language: session.source_language,
        target_language: session.target_language,
        provider: 'demo',
      }
      let seg: TranscriptSegment
      if (req.audio.size === 0) {
        seg = { ...base, original_text: '', translated_text: '', status: 'failed', error_code: 'EMPTY_AUDIO' }
      } else {
        const pair = SAMPLE_PAIRS[(list.filter((s) => s.status === 'completed').length) % SAMPLE_PAIRS.length]
        seg = {
          ...base,
          original_text: pair[session.source_language],
          translated_text: pair[session.target_language],
          status: 'completed',
          error_code: null,
        }
      }
      list.push(seg)
      return { ...seg }
    },

    async getSession(sessionId, signal) {
      await sleep(150, signal)
      return { ...get(sessionId) }
    },

    async getTranscript(sessionId, signal) {
      await sleep(200, signal)
      get(sessionId)
      return [...segments.get(sessionId)!].sort((a, b) => a.sequence_number - b.sequence_number)
    },

    async finishSession(sessionId, signal) {
      await sleep(250, signal)
      const s = get(sessionId)
      if (s.status === 'active') {
        s.status = 'finished'
        s.ended_at = now().toISOString()
      }
      return { ...s }
    },

    async deleteSession(sessionId, signal) {
      await sleep(150, signal)
      get(sessionId)
      sessions.delete(sessionId)
      segments.delete(sessionId)
    },

    async listSessions(signal) {
      await sleep(200, signal)
      return [...sessions.values()]
        .map((s) => ({ ...s }))
        .sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? ''))
    },
  }
}
