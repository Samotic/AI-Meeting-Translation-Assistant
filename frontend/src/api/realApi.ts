import type { MeetingApi } from '../types/api'
import { sessionTokens } from '../lib/sessionTokens'
import { ApiError, request, requestBlob } from './http'
import { toAskAnswer, toSegment, toSegmentList, toServerInfo, toSession, toSessionList, toSummary } from './normalize'

/** File extension for an audio MIME type, so the backend can recognise the format. */
export function extensionFor(mimeType: string): string {
  const t = mimeType.toLowerCase()
  if (t.includes('webm')) return 'webm'
  if (t.includes('ogg')) return 'ogg'
  if (t.includes('mp4') || t.includes('aac') || t.includes('m4a')) return 'm4a'
  if (t.includes('wav')) return 'wav'
  if (t.includes('mpeg')) return 'mp3'
  return 'bin'
}

/** A summary is written by a model after the meeting; long meetings take minutes. */
const SUMMARY_TIMEOUT_MS = 15 * 60_000

/**
 * HTTP client for the session API (docs/api.md). Each meeting's token is
 * kept in this browser (lib/sessionTokens.ts) and sent as X-Session-Token.
 * Upload fields follow docs/asr/integration.md: the file in `audio` and the
 * chunk start in `chunk_start_ms`.
 */
export function createRealApi(baseUrl: string): MeetingApi {
  const enc = encodeURIComponent
  const auth = (sessionId: string): Record<string, string> => {
    const token = sessionTokens.get(sessionId)
    return token ? { 'X-Session-Token': token } : {}
  }
  /** A meeting that is gone, or that this browser has no access to, is forgotten. */
  const forgetOnGone = (sessionId: string) => (err: unknown): never => {
    if (err instanceof ApiError && (err.code === 'SESSION_NOT_FOUND' || err.code === 'SESSION_FORBIDDEN')) {
      sessionTokens.remove(sessionId)
    }
    throw err
  }

  return {
    mode: 'real',

    async createSession(req, signal) {
      const raw = await request(baseUrl, '/api/sessions', { method: 'POST', json: req, signal })
      const session = toSession(raw)
      const token = (raw as { session_token?: unknown }).session_token
      if (typeof token === 'string' && token) sessionTokens.set(session.session_id, token)
      return session
    },

    async uploadSegment(sessionId, req, signal) {
      const form = new FormData()
      const ext = extensionFor(req.audio.type)
      form.append('audio', req.audio, `chunk-${String(req.sequence_number).padStart(4, '0')}.${ext}`)
      form.append('chunk_start_ms', String(Math.round(req.chunk_start_ms)))
      form.append('sequence_number', String(req.sequence_number))
      form.append('duration_ms', String(Math.round(req.duration_ms)))
      const raw = await request(baseUrl, `/api/sessions/${enc(sessionId)}/segments`, {
        method: 'POST',
        body: form,
        signal,
        headers: auth(sessionId),
        // ASR + translation of a 20 s chunk can take a while on a laptop.
        timeoutMs: 120_000,
      })
      return toSegment(raw, { sessionId, sequence: req.sequence_number })
    },

    async getSession(sessionId, signal) {
      return toSession(await request(baseUrl, `/api/sessions/${enc(sessionId)}`, { signal, headers: auth(sessionId) }).catch(forgetOnGone(sessionId)))
    },

    async getTranscript(sessionId, signal) {
      const raw = await request(baseUrl, `/api/sessions/${enc(sessionId)}/transcript`, { signal, headers: auth(sessionId) })
      return toSegmentList(raw, sessionId)
    },

    async finishSession(sessionId, signal) {
      return toSession(await request(baseUrl, `/api/sessions/${enc(sessionId)}/finish`, { method: 'POST', signal, headers: auth(sessionId) }))
    },

    async deleteSession(sessionId, signal) {
      try {
        await request(baseUrl, `/api/sessions/${enc(sessionId)}`, { method: 'DELETE', signal, headers: auth(sessionId) })
      } catch (err) {
        if (err instanceof ApiError && err.code === 'SESSION_NOT_FOUND') {
          sessionTokens.remove(sessionId) // already gone: same outcome for the user
          return
        }
        throw err
      }
      sessionTokens.remove(sessionId)
    },

    async listSessions(signal) {
      const held = sessionTokens.all()
      const sessions = toSessionList(await request(baseUrl, '/api/sessions/lookup', { method: 'POST', json: { sessions: held }, signal }))
      sessionTokens.forgetMissing(held.map((h) => h.session_id), sessions.map((s) => s.session_id))
      return sessions
    },

    async getSummary(sessionId, signal, language) {
      const query = language && language !== 'en' ? `?language=${enc(language)}` : ''
      try {
        return toSummary(await request(baseUrl, `/api/sessions/${enc(sessionId)}/summary${query}`, {
          signal,
          headers: auth(sessionId),
          timeoutMs: query ? 200_000 : undefined, // a translation is written on request (server limit 180 s)
        }), sessionId)
      } catch (err) {
        if (err instanceof ApiError && err.code === 'SUMMARY_NOT_FOUND') return null
        throw err
      }
    },

    async generateSummary(sessionId, signal) {
      const raw = await request(baseUrl, `/api/sessions/${enc(sessionId)}/summary`, {
        method: 'POST',
        signal,
        headers: auth(sessionId),
        timeoutMs: SUMMARY_TIMEOUT_MS,
      })
      return toSummary(raw, sessionId)
    },

    async getServerInfo(signal) {
      return toServerInfo(await request(baseUrl, '/health', { signal, timeoutMs: 10_000 }))
    },

    async ask(sessionId, question, history, signal) {
      const raw = await request(baseUrl, `/api/sessions/${enc(sessionId)}/ask`, {
        method: 'POST',
        json: { question, history: history.slice(-4) },
        signal,
        headers: auth(sessionId),
        timeoutMs: 200_000, // server limit 180 s, including waits for the provider's per-minute limit
      })
      return toAskAnswer(raw, question)
    },

    async downloadReport(sessionId, opts, signal) {
      const query = `?language=${enc(opts.language)}&transcript=${opts.includeTranscript ? 'true' : 'false'}`
      return requestBlob(baseUrl, `/api/sessions/${enc(sessionId)}/report.pdf${query}`, {
        signal,
        headers: { ...auth(sessionId), Accept: 'application/pdf' },
        timeoutMs: 180_000,
      })
    },
  }
}
