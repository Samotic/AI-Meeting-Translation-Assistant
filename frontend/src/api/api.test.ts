import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, readErrorBody } from './http'
import { createMockApi } from './mockApi'
import { toSegmentList, toSession } from './normalize'
import { createRealApi, extensionFor } from './realApi'

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn(async () => new Response(body === undefined ? '' : JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => vi.unstubAllGlobals())

describe('real API client', () => {
  it('creates a session with a JSON body', async () => {
    const fetchFn = mockFetch(200, { session_id: 'abc', source_language: 'en', target_language: 'tr', status: 'active' })
    const api = createRealApi('http://api')
    const s = await api.createSession({ source_language: 'en', target_language: 'tr' })
    expect(s.session_id).toBe('abc')
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('http://api/api/sessions')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ source_language: 'en', target_language: 'tr' })
  })

  it('uploads audio as multipart with the fields from docs/asr/integration.md', async () => {
    const fetchFn = mockFetch(200, { sequence_number: 3, original_text: 'Hi', translated_text: 'Merhaba', status: 'completed' })
    const api = createRealApi('http://api')
    const seg = await api.uploadSegment('abc', {
      audio: new Blob(['x'], { type: 'audio/webm;codecs=opus' }),
      sequence_number: 3,
      chunk_start_ms: 40000.4,
      duration_ms: 20000,
    })
    expect(seg.translated_text).toBe('Merhaba')
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('http://api/api/sessions/abc/segments')
    const form = init.body as FormData
    expect((form.get('audio') as File).name).toBe('chunk-0003.webm')
    expect(form.get('chunk_start_ms')).toBe('40000')
    expect(form.get('sequence_number')).toBe('3')
  })

  it('turns FastAPI errors into ApiError with the error code', async () => {
    mockFetch(422, { detail: { error_code: 'INVALID_AUDIO', message: 'bad audio' } })
    const api = createRealApi('http://api')
    await expect(api.getSession('x')).rejects.toMatchObject({ status: 422, code: 'INVALID_AUDIO', message: 'bad audio' })
  })

  it('reports a missing endpoint as not implemented', async () => {
    mockFetch(404, { detail: 'Not Found' })
    const err = await createRealApi('http://api').listSessions().catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).isNotImplemented).toBe(true)
  })

  it('reports network failures clearly', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))))
    await expect(createRealApi('http://api').getSession('x')).rejects.toMatchObject({ kind: 'network' })
  })

  it('rejects responses that do not match the contract', async () => {
    mockFetch(200, { hello: 'world' })
    await expect(createRealApi('http://api').getSession('x')).rejects.toMatchObject({ kind: 'invalid-response' })
  })
})

describe('response normalisation', () => {
  it('accepts id or session_id, and wrapped or bare lists', () => {
    expect(toSession({ id: 7, source_language: 'TR', target_language: 'en', status: 'finished' }).session_id).toBe('7')
    expect(toSegmentList({ segments: [{ sequence_number: 1 }] }, 's')).toHaveLength(1)
    expect(toSegmentList([{ sequence_number: 1 }, { sequence_number: 2 }], 's')).toHaveLength(2)
  })
  it('reads error bodies in several shapes', () => {
    expect(readErrorBody({ error_code: 'A' }).code).toBe('A')
    expect(readErrorBody({ detail: 'oops' }).message).toBe('oops')
    expect(readErrorBody(null)).toEqual({ code: null, message: null })
  })
  it('picks file extensions for recorded formats', () => {
    expect(extensionFor('audio/webm;codecs=opus')).toBe('webm')
    expect(extensionFor('audio/mp4')).toBe('m4a')
    expect(extensionFor('audio/ogg')).toBe('ogg')
  })
})

describe('mock API', () => {
  it('runs a whole session in memory and is idempotent per sequence number', async () => {
    const api = createMockApi({ latencyMs: 0 })
    const s = await api.createSession({ source_language: 'tr', target_language: 'en' })
    const audio = new Blob(['abc'], { type: 'audio/webm' })
    const a = await api.uploadSegment(s.session_id, { audio, sequence_number: 1, chunk_start_ms: 0, duration_ms: 5000 })
    const again = await api.uploadSegment(s.session_id, { audio, sequence_number: 1, chunk_start_ms: 0, duration_ms: 5000 })
    expect(again.segment_id).toBe(a.segment_id)
    expect(a.original_text).toMatch(/[ğüşıöç]/i) // Turkish source text
    expect(a.provider).toBe('demo')
    const empty = await api.uploadSegment(s.session_id, { audio: new Blob([]), sequence_number: 2, chunk_start_ms: 5000, duration_ms: 1000 })
    expect(empty.error_code).toBe('EMPTY_AUDIO')
    const fin = await api.finishSession(s.session_id)
    expect(fin.status).toBe('finished')
    expect(await api.getTranscript(s.session_id)).toHaveLength(2)
    expect(await api.listSessions()).toHaveLength(1)
    await api.deleteSession(s.session_id)
    await expect(api.getSession(s.session_id)).rejects.toMatchObject({ status: 404 })
  })
})
