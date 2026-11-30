import { describe, expect, it } from 'vitest'
import type { MeetingSession, TranscriptSegment } from '../types/api'
import { initialMeetingState, isBusy, meetingReducer, pendingUploads, type MeetingAction, type MeetingState } from './meetingMachine'

const session: MeetingSession = { session_id: 's1', source_language: 'en', target_language: 'tr', status: 'active' }
const result = (n: number, sessionId = 's1'): TranscriptSegment => ({
  segment_id: `x${n}`,
  session_id: sessionId,
  sequence_number: n,
  start_ms: 0,
  end_ms: 1,
  source_language: 'en',
  target_language: 'tr',
  original_text: 'a',
  translated_text: 'b',
  status: 'completed',
})

const run = (actions: MeetingAction[], from: MeetingState = initialMeetingState) => actions.reduce(meetingReducer, from)

describe('meetingReducer', () => {
  it('goes through the happy path', () => {
    let s = run([{ type: 'START_REQUESTED' }])
    expect(s.phase).toBe('requesting-permission')
    s = run([{ type: 'STARTED', session }], s)
    expect(s.phase).toBe('recording')
    s = run([{ type: 'PAUSE' }, { type: 'RESUME' }, { type: 'STOP_REQUESTED' }], s)
    expect(s.phase).toBe('stopping')
    s = run([{ type: 'CAPTURE_STOPPED' }, { type: 'FINISHED', session: { ...session, status: 'finished' } }], s)
    expect(s.phase).toBe('completed')
    expect(s.session?.status).toBe('finished')
  })

  it('ignores duplicate starts, stops and finishes', () => {
    const recording = run([{ type: 'START_REQUESTED' }, { type: 'STARTED', session }])
    expect(meetingReducer(recording, { type: 'START_REQUESTED' })).toBe(recording)
    const stopping = meetingReducer(recording, { type: 'STOP_REQUESTED' })
    expect(meetingReducer(stopping, { type: 'STOP_REQUESTED' })).toBe(stopping)
    const done = run([{ type: 'CAPTURE_STOPPED' }, { type: 'FINISHED', session }], stopping)
    expect(meetingReducer(done, { type: 'FINISHED', session })).toBe(done)
  })

  it('returns to a retryable error when starting fails', () => {
    const s = run([{ type: 'START_REQUESTED' }, { type: 'START_FAILED', message: 'denied' }])
    expect(s.phase).toBe('error')
    expect(s.error).toEqual({ message: 'denied', recover: 'start' })
    expect(meetingReducer(s, { type: 'START_REQUESTED' }).phase).toBe('requesting-permission')
  })

  it('keeps the session and transcript when finishing fails, and can retry', () => {
    let s = run([
      { type: 'START_REQUESTED' },
      { type: 'STARTED', session },
      { type: 'SEGMENT_UPLOADING', sequence: 1, chunkStartMs: 0, durationMs: 20000 },
      { type: 'SEGMENT_DONE', sequence: 1, result: result(1) },
      { type: 'STOP_REQUESTED' },
      { type: 'CAPTURE_STOPPED' },
      { type: 'FINISH_FAILED', message: 'offline' },
    ])
    expect(s.phase).toBe('error')
    expect(s.session).toBe(session)
    expect(s.segments).toHaveLength(1)
    expect(meetingReducer(s, { type: 'START_REQUESTED' })).toBe(s) // cannot start over by accident
    s = run([{ type: 'FINISH_RETRY' }, { type: 'FINISHED', session }], s)
    expect(s.phase).toBe('completed')
  })

  it('tracks segments in order and ignores stale or unknown results', () => {
    let s = run([{ type: 'START_REQUESTED' }, { type: 'STARTED', session }])
    s = run(
      [
        { type: 'SEGMENT_UPLOADING', sequence: 2, chunkStartMs: 20000, durationMs: 20000 },
        { type: 'SEGMENT_UPLOADING', sequence: 1, chunkStartMs: 0, durationMs: 20000 },
      ],
      s,
    )
    expect(s.segments.map((x) => x.sequence_number)).toEqual([1, 2])
    expect(pendingUploads(s)).toBe(2)
    s = meetingReducer(s, { type: 'SEGMENT_DONE', sequence: 2, result: result(2) })
    s = meetingReducer(s, { type: 'SEGMENT_FAILED', sequence: 1, message: 'x', code: 'ASR_TIMEOUT', retryable: true })
    expect(s.segments.map((x) => x.state)).toEqual(['failed', 'done'])
    expect(pendingUploads(s)).toBe(0)
    expect(meetingReducer(s, { type: 'SEGMENT_DONE', sequence: 9, result: result(9) })).toBe(s)
    expect(meetingReducer(s, { type: 'SEGMENT_DONE', sequence: 1, result: result(1, 'other-session') })).toBe(s)
  })

  it('marks which phases are busy', () => {
    expect(isBusy('recording')).toBe(true)
    expect(isBusy('processing')).toBe(true)
    expect(isBusy('idle')).toBe(false)
    expect(isBusy('completed')).toBe(false)
  })
})
