import type { MeetingApi } from '../types/api'
import { request } from './http'
import { toSegment, toSegmentList, toSession, toSessionList } from './normalize'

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

/**
 * HTTP client for the endpoints proposed in README section 7.
 * Upload fields follow docs/asr/integration.md: the file in `audio` and the
 * chunk start in `chunk_start_ms`. `sequence_number` and `duration_ms` are
 * sent as extra form fields; FastAPI ignores form fields it does not declare.
 */
export function createRealApi(baseUrl: string): MeetingApi {
  const enc = encodeURIComponent
  return {
    mode: 'real',

    async createSession(req, signal) {
      return toSession(await request(baseUrl, '/api/sessions', { method: 'POST', json: req, signal }))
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
        // ASR + translation of a 20 s chunk can take a while on a laptop.
        timeoutMs: 120_000,
      })
      return toSegment(raw, { sessionId, sequence: req.sequence_number })
    },

    async getSession(sessionId, signal) {
      return toSession(await request(baseUrl, `/api/sessions/${enc(sessionId)}`, { signal }))
    },

    async getTranscript(sessionId, signal) {
      return toSegmentList(await request(baseUrl, `/api/sessions/${enc(sessionId)}/transcript`, { signal }), sessionId)
    },

    async finishSession(sessionId, signal) {
      return toSession(await request(baseUrl, `/api/sessions/${enc(sessionId)}/finish`, { method: 'POST', signal }))
    },

    async deleteSession(sessionId, signal) {
      await request(baseUrl, `/api/sessions/${enc(sessionId)}`, { method: 'DELETE', signal })
    },

    async listSessions(signal) {
      return toSessionList(await request(baseUrl, '/api/sessions', { signal }))
    },
  }
}
