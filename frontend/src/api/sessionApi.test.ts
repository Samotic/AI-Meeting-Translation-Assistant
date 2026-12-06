import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { sessionTokens } from '../lib/sessionTokens'
import { toServerInfo, toSummary } from './normalize'
import { createRealApi } from './realApi'

type Call = [string, RequestInit]

function respond(...bodies: Array<[number, unknown]>) {
  const queue = [...bodies]
  const fn = vi.fn(async () => {
    const [status, body] = queue.shift() ?? [500, {}]
    return new Response(body === undefined ? null : JSON.stringify(body), { status })
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

const session = { session_id: 's1', source_language: 'en', target_language: 'tr', status: 'active' }

beforeEach(() => window.localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('meeting tokens', () => {
  it('stores the token from createSession and sends it on every meeting request', async () => {
    const fetchFn = respond([201, { ...session, session_token: 'tok-1' }], [200, session], [200, []], [200, { ...session, status: 'finished' }])
    const api = createRealApi('http://api')
    await api.createSession({ source_language: 'en', target_language: 'tr', title: 'Weekly sync' })
    const [, createInit] = fetchFn.mock.calls[0] as unknown as Call
    expect(JSON.parse(createInit.body as string)).toEqual({ source_language: 'en', target_language: 'tr', title: 'Weekly sync' })
    expect(sessionTokens.get('s1')).toBe('tok-1')
    await api.getSession('s1')
    await api.getTranscript('s1')
    await api.finishSession('s1')
    for (const call of fetchFn.mock.calls.slice(1)) {
      const [, init] = call as unknown as Call
      expect((init.headers as Record<string, string>)['X-Session-Token']).toBe('tok-1')
    }
  })

  it('lists history with POST /lookup and forgets meetings the server no longer has', async () => {
    sessionTokens.set('s1', 'tok-1')
    sessionTokens.set('gone', 'tok-2')
    const fetchFn = respond([200, [session]])
    const list = await createRealApi('http://api').listSessions()
    expect(list.map((s) => s.session_id)).toEqual(['s1'])
    const [url, init] = fetchFn.mock.calls[0] as unknown as Call
    expect(url).toBe('http://api/api/sessions/lookup')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string).sessions).toHaveLength(2)
    expect(sessionTokens.get('gone')).toBeNull()
    expect(sessionTokens.get('s1')).toBe('tok-1')
  })

  it('removes the token when a meeting is deleted, also when it was already gone', async () => {
    sessionTokens.set('s1', 'tok-1')
    sessionTokens.set('s2', 'tok-2')
    respond([204, undefined], [404, { error_code: 'SESSION_NOT_FOUND', message: 'gone' }])
    const api = createRealApi('http://api')
    await api.deleteSession('s1')
    await api.deleteSession('s2')
    expect(sessionTokens.all()).toEqual([])
  })

  it('keeps the token when deletion fails for another reason', async () => {
    sessionTokens.set('s1', 'tok-1')
    respond([500, { error_code: 'STORAGE_FAILURE', message: 'Storage operation failed.' }])
    await expect(createRealApi('http://api').deleteSession('s1')).rejects.toMatchObject({ code: 'STORAGE_FAILURE' })
    expect(sessionTokens.get('s1')).toBe('tok-1')
  })
})

describe('summary and server info', () => {
  it('returns null when no summary exists yet and posts to generate one', async () => {
    sessionTokens.set('s1', 'tok-1')
    const fetchFn = respond(
      [404, { error_code: 'SUMMARY_NOT_FOUND', message: 'none' }],
      [200, { session_id: 's1', status: 'completed', overview: 'We planned.', key_points: [{ title: 'Plan', points: ['Ship'] }], decisions: ['Ship Friday'], action_items: [], open_questions: [], provider: 'local', model: 'Qwen', ai_generated: true }],
    )
    const api = createRealApi('http://api')
    expect(await api.getSummary('s1')).toBeNull()
    const summary = await api.generateSummary('s1')
    expect(summary).toMatchObject({ status: 'completed', overview: 'We planned.', decisions: ['Ship Friday'], provider: 'local' })
    const [url, init] = fetchFn.mock.calls[1] as unknown as Call
    expect(url).toBe('http://api/api/sessions/s1/summary')
    expect(init.method).toBe('POST')
  })

  it('reads failed summaries and rejects malformed ones', () => {
    expect(toSummary({ status: 'failed', error_code: 'SUMMARY_TIMEOUT', message: 'slow' }, 's').error_code).toBe('SUMMARY_TIMEOUT')
    expect(() => toSummary({ overview: 'x' }, 's')).toThrow()
  })

  it('knows when a cloud provider is configured', () => {
    expect(toServerInfo({ mode: 'real', asr: 'local:base.en', translation: 'local', providers: { cloud: false } }).cloud).toBe(false)
    expect(toServerInfo({ mode: 'real', asr: 'groq', translation: 'local', providers: { cloud: true } }).cloud).toBe(true)
    expect(toServerInfo({ mode: 'real', asr: 'groq:whisper', translation: 'local' }).cloud).toBe(true)
  })
})
