import { describe, expect, it } from 'vitest'
import type { MeetingSession, TranscriptSegment } from '../types/api'
import { parseConfig } from './config'
import { buildTranscriptText, transcriptBlob, transcriptFileName } from './exportTranscript'
import { durationBetween, formatClock, formatDuration, formatTimeRange, sessionTitle } from './format'
import { selectLanguage, swapPair } from './languages'
import { errorMessageFor, isRetryableCode, orderSegments, upsertSegment } from './segments'

const seg = (n: number, extra: Partial<TranscriptSegment> = {}): TranscriptSegment => ({
  segment_id: `s${n}`,
  session_id: 'abc',
  sequence_number: n,
  start_ms: (n - 1) * 20000,
  end_ms: n * 20000,
  source_language: 'en',
  target_language: 'tr',
  original_text: `Sentence ${n}.`,
  translated_text: `Cümle ${n}.`,
  status: 'completed',
  error_code: null,
  ...extra,
})

describe('languages', () => {
  it('swaps source and target', () => {
    expect(swapPair({ source: 'en', target: 'tr' })).toEqual({ source: 'tr', target: 'en' })
  })
  it('swaps instead of allowing the same language on both sides', () => {
    expect(selectLanguage({ source: 'en', target: 'tr' }, 'source', 'tr')).toEqual({ source: 'tr', target: 'en' })
    expect(selectLanguage({ source: 'en', target: 'tr' }, 'target', 'en')).toEqual({ source: 'tr', target: 'en' })
  })
  it('keeps a valid selection unchanged', () => {
    expect(selectLanguage({ source: 'en', target: 'tr' }, 'source', 'en')).toEqual({ source: 'en', target: 'tr' })
  })
})

describe('format', () => {
  it('formats the timer', () => {
    expect(formatClock(0)).toBe('00:00')
    expect(formatClock(83_400)).toBe('01:23')
    expect(formatClock(3_723_000)).toBe('1:02:03')
    expect(formatClock(-5)).toBe('00:00')
    expect(formatClock(Number.NaN)).toBe('00:00')
  })
  it('formats durations and ranges', () => {
    expect(formatDuration(45_000)).toBe('45 s')
    expect(formatDuration(14 * 60_000)).toBe('14 min')
    expect(formatDuration(65 * 60_000)).toBe('1 h 05 min')
    expect(formatDuration(null)).toBeNull()
    expect(formatTimeRange(0, 20_000)).toBe('00:00 – 00:20')
    expect(formatTimeRange(null, 5)).toBeNull()
  })
  it('computes duration only for valid dates', () => {
    expect(durationBetween('2026-12-01T10:00:00Z', '2026-12-01T10:14:00Z')).toBe(14 * 60_000)
    expect(durationBetween('2026-12-01T10:00:00Z', null)).toBeNull()
    expect(durationBetween('2026-12-01T10:00:00Z', '2026-12-01T09:00:00Z')).toBeNull()
  })
  it('falls back to a short id for untitled sessions', () => {
    expect(sessionTitle({ session_id: '1234567890ab' })).toBe('Meeting 12345678')
    expect(sessionTitle({ session_id: 'x', title: ' Sprint review ' })).toBe('Sprint review')
  })
})

describe('segments', () => {
  it('orders by sequence and removes duplicates (last one wins)', () => {
    const out = orderSegments([seg(3), seg(1), seg(2), seg(1, { original_text: 'new' })])
    expect(out.map((s) => s.sequence_number)).toEqual([1, 2, 3])
    expect(out[0].original_text).toBe('new')
  })
  it('upserts without breaking order', () => {
    const out = upsertSegment([seg(1), seg(3)], seg(2))
    expect(out.map((s) => s.sequence_number)).toEqual([1, 2, 3])
  })
  it('maps error codes to user messages', () => {
    expect(errorMessageFor('INVALID_AUDIO')).toBe('The audio could not be read.')
    expect(errorMessageFor('WHATEVER')).toContain('WHATEVER')
    expect(isRetryableCode('ASR_TIMEOUT')).toBe(true)
    expect(isRetryableCode('RATE_LIMIT_EXCEEDED')).toBe(true)
    expect(isRetryableCode('ASR_AUTH_FAILED')).toBe(false)
    expect(isRetryableCode('INVALID_AUDIO')).toBe(false)
  })
})

describe('export', () => {
  const session: MeetingSession = {
    session_id: 'abc-123',
    source_language: 'en',
    target_language: 'tr',
    status: 'finished',
    created_at: '2026-12-01T10:00:00Z',
    ended_at: '2026-12-01T10:01:00Z',
  }

  it('writes ordered segments and keeps Turkish characters', () => {
    const text = buildTranscriptText(
      session,
      [seg(2, { translated_text: 'Şimdi İstanbul’da çalışıyoruz; ğüöı.' }), seg(1)],
      { exportedAt: new Date('2026-12-01T11:00:00Z') },
    )
    expect(text.indexOf('[#1')).toBeLessThan(text.indexOf('[#2'))
    expect(text).toContain('TR: Şimdi İstanbul’da çalışıyoruz; ğüöı.')
    expect(text).toContain('Languages: English (en) -> Turkish (tr)')
    expect(text).not.toContain('DEMO')
  })

  it('marks demo output and failed / silent parts', () => {
    const text = buildTranscriptText(session, [seg(1, { status: 'failed', error_code: 'ASR_FAILED' }), seg(2, { status: 'empty', error_code: 'NO_SPEECH' })], { demo: true })
    expect(text).toContain('DEMO MODE')
    expect(text).toContain('(Processing failed: ASR_FAILED)')
    expect(text).not.toContain('[#2')
  })

  it('produces a UTF-8 file with a byte order mark', async () => {
    const blob = transcriptBlob('çğış')
    const bytes = new Uint8Array(await blob.arrayBuffer())
    expect([...bytes.slice(0, 3)]).toEqual([0xef, 0xbb, 0xbf])
    expect(new TextDecoder().decode(bytes.slice(3))).toBe('çğış')
    expect(transcriptFileName(session, new Date('2026-12-01T00:00:00Z'))).toBe('transcript-2026-12-01-abc-123.txt')
  })
})

describe('config', () => {
  it('defaults to the real backend and 20 s chunks', () => {
    expect(parseConfig({})).toEqual({ apiMode: 'real', apiBaseUrl: 'http://localhost:8000', segmentMs: 20_000 })
  })
  it('reads mock mode, trims the URL and clamps the chunk length', () => {
    const c = parseConfig({ VITE_API_MODE: 'MOCK', VITE_API_BASE_URL: 'http://x:9000///', VITE_SEGMENT_MS: '500' })
    expect(c).toEqual({ apiMode: 'mock', apiBaseUrl: 'http://x:9000', segmentMs: 2_000 })
  })
  it('uses demo mode with 6 s parts for `vite --mode mock`', () => {
    expect(parseConfig({ MODE: 'mock' })).toMatchObject({ apiMode: 'mock', segmentMs: 6_000 })
  })
})
