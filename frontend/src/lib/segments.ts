import type { SegmentErrorCode, TranscriptSegment } from '../types/api'

/**
 * A segment as the Live Meeting page tracks it. Before the backend answers,
 * only the local fields exist; `result` holds the backend's response.
 */
export interface LiveSegment {
  sequence_number: number
  chunk_start_ms: number
  duration_ms: number
  state: 'uploading' | 'done' | 'failed'
  result?: TranscriptSegment
  /** Error shown to the user when the upload or processing failed. */
  error?: string
  errorCode?: SegmentErrorCode | null
  retryable?: boolean
}

/** Sort by sequence number and keep only the last entry per sequence number. */
export function orderSegments<T extends { sequence_number: number }>(segments: readonly T[]): T[] {
  const bySeq = new Map<number, T>()
  for (const s of segments) bySeq.set(s.sequence_number, s)
  return [...bySeq.values()].sort((a, b) => a.sequence_number - b.sequence_number)
}

/** Insert or replace a segment, keyed by sequence number, keeping order. */
export function upsertSegment<T extends { sequence_number: number }>(segments: readonly T[], next: T): T[] {
  return orderSegments([...segments.filter((s) => s.sequence_number !== next.sequence_number), next])
}

/** User-facing messages for error codes (texts suggested by T04). */
const ERROR_MESSAGES: Record<string, string> = {
  EMPTY_AUDIO: 'No audio was recorded.',
  INVALID_AUDIO: 'The audio could not be read.',
  NO_SPEECH: 'No speech detected.',
  ASR_FAILED: 'Speech recognition failed for this part.',
  ASR_TIMEOUT: 'Speech recognition is slow. Try again.',
  ASR_RATE_LIMITED: 'Too many requests, please wait and try again.',
  ASR_AUTH_FAILED: 'Speech recognition is not configured on the server.',
  ASR_UNAVAILABLE: 'Speech recognition is unavailable.',
  MT_FAILED: 'Translation failed for this part.',
  RATE_LIMIT_EXCEEDED: 'Too many requests to the server, please wait a moment and retry.',
  SERVICE_UNAVAILABLE: 'Speech recognition is not configured on the server.',
  SESSION_NOT_FOUND: 'This meeting session no longer exists on the server.',
  SESSION_FORBIDDEN: 'This browser has no access to the meeting.',
  SESSION_FINISHED: 'The meeting has already ended.',
  TIMEOUT: 'The server took too long to answer. Try again.',
}

const RETRYABLE = new Set(['ASR_TIMEOUT', 'ASR_RATE_LIMITED', 'ASR_UNAVAILABLE', 'MT_FAILED', 'RATE_LIMIT_EXCEEDED', 'TIMEOUT'])

export function errorMessageFor(code: string | null | undefined): string {
  if (!code) return 'Processing failed for this part.'
  return ERROR_MESSAGES[code] ?? `Processing failed (${code}).`
}

export function isRetryableCode(code: string | null | undefined): boolean {
  return !!code && RETRYABLE.has(code)
}

/** A segment the backend reports as silent: shown quietly, never as text. */
export function isSilentSegment(seg: TranscriptSegment): boolean {
  return seg.status === 'empty' || seg.error_code === 'NO_SPEECH'
}

/** Speech was recognised but not translated: the original text is still shown. */
export function isTranslationFailed(seg: TranscriptSegment): boolean {
  return seg.status === 'failed' && !!seg.original_text?.trim() && (!seg.error_code || seg.error_code.startsWith('MT_'))
}

export function isFailedSegment(seg: TranscriptSegment): boolean {
  return seg.status === 'failed' || (!!seg.error_code && seg.error_code !== 'NO_SPEECH')
}
