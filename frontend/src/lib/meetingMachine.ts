import type { MeetingSession, SegmentErrorCode, TranscriptSegment } from '../types/api'
import { upsertSegment, type LiveSegment } from './segments'

/**
 * State of the Live Meeting page.
 *
 *   idle ──start──▶ requesting-permission ──ok──▶ recording ⇄ paused
 *                          │ fail                     │ end
 *                          ▼                          ▼
 *                        error ◀──finish failed── stopping ─▶ processing ─▶ completed
 *
 * Any action that does not fit the current phase is ignored, which is what
 * prevents double starts, double stops and double finalisation.
 */
export type MeetingPhase =
  | 'idle'
  | 'requesting-permission'
  | 'recording'
  | 'paused'
  | 'stopping'
  | 'processing'
  | 'completed'
  | 'error'

export interface MeetingError {
  message: string
  /** What the "try again" button should do. */
  recover: 'start' | 'finish'
}

export interface MeetingState {
  phase: MeetingPhase
  session: MeetingSession | null
  segments: LiveSegment[]
  error: MeetingError | null
}

export type MeetingAction =
  | { type: 'START_REQUESTED' }
  | { type: 'STARTED'; session: MeetingSession }
  | { type: 'START_FAILED'; message: string }
  | { type: 'PAUSE' }
  | { type: 'RESUME' }
  | { type: 'STOP_REQUESTED' }
  | { type: 'CAPTURE_STOPPED' }
  | { type: 'FINISH_RETRY' }
  | { type: 'FINISHED'; session: MeetingSession }
  | { type: 'FINISH_FAILED'; message: string }
  | { type: 'SEGMENT_UPLOADING'; sequence: number; chunkStartMs: number; durationMs: number }
  | { type: 'SEGMENT_DONE'; sequence: number; result: TranscriptSegment }
  | { type: 'SEGMENT_FAILED'; sequence: number; message: string; code?: SegmentErrorCode | null; retryable: boolean; result?: TranscriptSegment }
  | { type: 'RESET' }

export const initialMeetingState: MeetingState = {
  phase: 'idle',
  session: null,
  segments: [],
  error: null,
}

export function meetingReducer(state: MeetingState, action: MeetingAction): MeetingState {
  switch (action.type) {
    case 'START_REQUESTED':
      if (state.phase === 'idle' || (state.phase === 'error' && state.error?.recover === 'start')) {
        return { ...initialMeetingState, phase: 'requesting-permission' }
      }
      return state

    case 'STARTED':
      if (state.phase !== 'requesting-permission') return state
      return { ...state, phase: 'recording', session: action.session, error: null }

    case 'START_FAILED':
      if (state.phase !== 'requesting-permission') return state
      return { ...initialMeetingState, phase: 'error', error: { message: action.message, recover: 'start' } }

    case 'PAUSE':
      return state.phase === 'recording' ? { ...state, phase: 'paused' } : state

    case 'RESUME':
      return state.phase === 'paused' ? { ...state, phase: 'recording' } : state

    case 'STOP_REQUESTED':
      return state.phase === 'recording' || state.phase === 'paused' ? { ...state, phase: 'stopping' } : state

    case 'CAPTURE_STOPPED':
      return state.phase === 'stopping' ? { ...state, phase: 'processing' } : state

    case 'FINISH_RETRY':
      if (state.phase === 'error' && state.error?.recover === 'finish') {
        return { ...state, phase: 'processing', error: null }
      }
      return state

    case 'FINISHED':
      if (state.phase !== 'processing') return state
      return { ...state, phase: 'completed', session: action.session, error: null }

    case 'FINISH_FAILED':
      if (state.phase !== 'processing') return state
      return { ...state, phase: 'error', error: { message: action.message, recover: 'finish' } }

    case 'SEGMENT_UPLOADING':
      if (!state.session) return state
      return {
        ...state,
        segments: upsertSegment(state.segments, {
          sequence_number: action.sequence,
          chunk_start_ms: action.chunkStartMs,
          duration_ms: action.durationMs,
          state: 'uploading',
        }),
      }

    case 'SEGMENT_DONE': {
      const seg = state.segments.find((s) => s.sequence_number === action.sequence)
      // Ignore answers for segments this session never sent (stale responses).
      if (!seg || action.result.session_id && state.session && action.result.session_id !== state.session.session_id) {
        return state
      }
      return {
        ...state,
        segments: upsertSegment(state.segments, { ...seg, state: 'done', result: action.result, error: undefined, errorCode: null }),
      }
    }

    case 'SEGMENT_FAILED': {
      const seg = state.segments.find((s) => s.sequence_number === action.sequence)
      if (!seg) return state
      return {
        ...state,
        segments: upsertSegment(state.segments, {
          ...seg,
          state: 'failed',
          // Kept when the backend stored the part as failed (e.g. MT_FAILED with the original text).
          result: action.result,
          error: action.message,
          errorCode: action.code ?? null,
          retryable: action.retryable,
        }),
      }
    }

    case 'RESET':
      return state.phase === 'completed' || state.phase === 'idle' || (state.phase === 'error' && state.error?.recover === 'start')
        ? initialMeetingState
        : state
  }
}

export function isCapturing(phase: MeetingPhase): boolean {
  return phase === 'recording' || phase === 'paused'
}

/** Phases in which leaving the page would lose work. */
export function isBusy(phase: MeetingPhase): boolean {
  return phase === 'requesting-permission' || phase === 'recording' || phase === 'paused' || phase === 'stopping' || phase === 'processing'
}

export function pendingUploads(state: MeetingState): number {
  return state.segments.filter((s) => s.state === 'uploading').length
}

const PHASE_LABELS: Record<MeetingPhase, string> = {
  idle: 'Not recording',
  'requesting-permission': 'Waiting for microphone',
  recording: 'Recording',
  paused: 'Paused',
  stopping: 'Stopping',
  processing: 'Saving',
  completed: 'Finished',
  error: 'Stopped',
}

export function phaseLabel(phase: MeetingPhase): string {
  return PHASE_LABELS[phase]
}
