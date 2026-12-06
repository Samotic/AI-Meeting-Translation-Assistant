import type { LiveSegment } from '../../lib/segments'
import { errorMessageFor, isFailedSegment, isSilentSegment, isTranslationFailed } from '../../lib/segments'
import type { TranscriptSegment } from '../../types/api'
import type { TranscriptRow } from './TranscriptPanels'

export function rowFromSegment(seg: TranscriptSegment): TranscriptRow {
  const state = isSilentSegment(seg) ? 'silent' : isTranslationFailed(seg) ? 'translation-failed' : isFailedSegment(seg) ? 'failed' : 'done'
  return {
    sequence: seg.sequence_number,
    startMs: seg.start_ms,
    endMs: seg.end_ms,
    state,
    original: seg.original_text,
    translation: seg.translated_text,
    error: state === 'failed' || state === 'translation-failed' ? errorMessageFor(seg.error_code) : undefined,
  }
}

export function rowFromLive(seg: LiveSegment, onRetry?: (sequence: number) => void): TranscriptRow {
  if (seg.state === 'done' && seg.result) {
    const row = rowFromSegment(seg.result)
    return { ...row, startMs: row.startMs ?? seg.chunk_start_ms, endMs: row.endMs ?? seg.chunk_start_ms + seg.duration_ms }
  }
  const retry = seg.state === 'failed' && seg.retryable && onRetry ? () => onRetry(seg.sequence_number) : undefined
  if (seg.state === 'failed' && seg.result && isTranslationFailed(seg.result)) {
    const row = rowFromSegment(seg.result)
    return { ...row, startMs: row.startMs ?? seg.chunk_start_ms, endMs: row.endMs ?? seg.chunk_start_ms + seg.duration_ms, error: seg.error ?? row.error, onRetry: retry }
  }
  return {
    sequence: seg.sequence_number,
    startMs: seg.chunk_start_ms,
    endMs: seg.chunk_start_ms + seg.duration_ms,
    state: seg.state === 'uploading' ? 'pending' : 'failed',
    error: seg.error,
    onRetry: retry,
  }
}
