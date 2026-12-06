import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { ApiError, isAbortError, useApi } from '../api'
import { SegmentRecorder, type AudioChunk } from '../lib/audioRecorder'
import { config } from '../lib/config'
import type { LanguagePair } from '../lib/languages'
import { initialMeetingState, meetingReducer } from '../lib/meetingMachine'
import { errorMessageFor, isFailedSegment, isRetryableCode, isSilentSegment } from '../lib/segments'
import type { TranscriptSegment } from '../types/api'

function uploadErrorMessage(err: unknown): { message: string; code: string | null; retryable: boolean } {
  if (err instanceof ApiError) {
    if (err.code) return { message: errorMessageFor(err.code), code: err.code, retryable: isRetryableCode(err.code) }
    if (err.kind === 'network') return { message: err.message, code: null, retryable: true }
    if (err.status != null && err.status >= 500) return { message: 'The server failed to process this part.', code: null, retryable: true }
    return { message: err.message, code: null, retryable: false }
  }
  return { message: 'Upload failed.', code: null, retryable: true }
}

function finishErrorMessage(err: unknown): string {
  if (err instanceof ApiError && err.kind === 'network') {
    return 'Could not reach the backend to save the meeting. Your transcript is still shown below. Check the connection and try again.'
  }
  const detail = err instanceof Error ? ` (${err.message})` : ''
  return `The meeting could not be finalised on the server${detail}. Try again.`
}

export interface UseLiveMeetingOptions {
  /** Called when something happens the user should hear about (toasts). */
  onNotice?: (message: string, tone: 'info' | 'warning' | 'error') => void
}

export function useLiveMeeting({ onNotice }: UseLiveMeetingOptions = {}) {
  const api = useApi()
  const [state, dispatch] = useReducer(meetingReducer, initialMeetingState)
  const [elapsedMs, setElapsedMs] = useState(0)
  const [analyser, setAnalyser] = useState<AnalyserNode | null>(null)

  const recorderRef = useRef<SegmentRecorder | null>(null)
  const sessionIdRef = useRef<string | null>(null)
  const uploadsRef = useRef(new Map<number, Promise<void>>())
  /** Audio kept in memory only for parts that can be retried; never persisted. */
  const blobsRef = useRef(new Map<number, AudioChunk>())
  const abortRef = useRef(new AbortController())
  const busyRef = useRef(false)
  const mountedRef = useRef(true)
  const noticeRef = useRef(onNotice)
  useEffect(() => {
    noticeRef.current = onNotice
  }, [onNotice])

  const phase = state.phase

  // Tick the timer while recording.
  useEffect(() => {
    if (phase !== 'recording') return
    const id = setInterval(() => setElapsedMs(recorderRef.current?.elapsedMs() ?? 0), 250)
    return () => clearInterval(id)
  }, [phase])

  const sendChunk = useCallback(
    (chunk: AudioChunk) => {
      const sessionId = sessionIdRef.current
      if (!sessionId) return
      dispatch({ type: 'SEGMENT_UPLOADING', sequence: chunk.sequence, chunkStartMs: chunk.startMs, durationMs: chunk.durationMs })
      blobsRef.current.set(chunk.sequence, chunk)
      const signal = abortRef.current.signal
      const task = api
        .uploadSegment(
          sessionId,
          { audio: chunk.blob, sequence_number: chunk.sequence, chunk_start_ms: chunk.startMs, duration_ms: chunk.durationMs },
          signal,
        )
        .then((seg: TranscriptSegment) => {
          if (!mountedRef.current || sessionIdRef.current !== sessionId) return // stale
          if (isFailedSegment(seg) && !isSilentSegment(seg)) {
            const retryable = isRetryableCode(seg.error_code)
            if (!retryable) blobsRef.current.delete(chunk.sequence)
            dispatch({ type: 'SEGMENT_FAILED', sequence: chunk.sequence, message: errorMessageFor(seg.error_code), code: seg.error_code, retryable, result: seg })
          } else {
            blobsRef.current.delete(chunk.sequence)
            dispatch({ type: 'SEGMENT_DONE', sequence: chunk.sequence, result: seg })
          }
        })
        .catch((err: unknown) => {
          if (isAbortError(err) || !mountedRef.current || sessionIdRef.current !== sessionId) return
          const { message, code, retryable } = uploadErrorMessage(err)
          if (!retryable) blobsRef.current.delete(chunk.sequence)
          dispatch({ type: 'SEGMENT_FAILED', sequence: chunk.sequence, message, code, retryable })
        })
        .finally(() => {
          if (uploadsRef.current.get(chunk.sequence) === task) uploadsRef.current.delete(chunk.sequence)
        })
      uploadsRef.current.set(chunk.sequence, task)
    },
    [api],
  )

  const retrySegment = useCallback(
    (sequence: number) => {
      const chunk = blobsRef.current.get(sequence)
      if (!chunk || uploadsRef.current.has(sequence)) return
      sendChunk(chunk)
    },
    [sendChunk],
  )

  const releaseRecorder = useCallback(() => {
    recorderRef.current?.release()
    recorderRef.current = null
    setAnalyser(null)
  }, [])

  const finalize = useCallback(async () => {
    const sessionId = sessionIdRef.current
    if (!sessionId) return
    // Let every in-flight upload settle (success or failure) before finishing.
    await Promise.allSettled([...uploadsRef.current.values()])
    if (!mountedRef.current) return
    try {
      const session = await api.finishSession(sessionId, abortRef.current.signal)
      if (!mountedRef.current) return
      dispatch({ type: 'FINISHED', session })
    } catch (err) {
      if (isAbortError(err) || !mountedRef.current) return
      dispatch({ type: 'FINISH_FAILED', message: finishErrorMessage(err) })
    }
  }, [api])

  const end = useCallback(async () => {
    if (busyRef.current) return
    const rec = recorderRef.current
    if (!rec || !sessionIdRef.current) return
    busyRef.current = true
    dispatch({ type: 'STOP_REQUESTED' })
    try {
      await rec.stop() // flushes the last chunk, then releases the microphone
    } finally {
      releaseRecorder()
      setElapsedMs(rec.elapsedMs())
    }
    dispatch({ type: 'CAPTURE_STOPPED' })
    await finalize()
    busyRef.current = false
  }, [finalize, releaseRecorder])

  const start = useCallback(
    async (pair: LanguagePair, title?: string) => {
      if (busyRef.current || recorderRef.current) return
      busyRef.current = true
      dispatch({ type: 'START_REQUESTED' })
      blobsRef.current.clear()
      uploadsRef.current.clear()
      sessionIdRef.current = null
      setElapsedMs(0)

      const recorder = new SegmentRecorder({
        segmentMs: config.segmentMs,
        onChunk: (chunk) => sendChunk(chunk),
        onDeviceLost: () => {
          noticeRef.current?.('The microphone was disconnected. The meeting was stopped and saved up to this point.', 'warning')
          void end()
        },
      })
      recorderRef.current = recorder
      try {
        await recorder.open() // asks for permission, only now
        if (!mountedRef.current) return recorder.release()
        const session = await api.createSession(
          { source_language: pair.source, target_language: pair.target, ...(title?.trim() ? { title: title.trim() } : {}) },
          abortRef.current.signal,
        )
        if (!mountedRef.current) return recorder.release()
        sessionIdRef.current = session.session_id
        recorder.start()
        setAnalyser(recorder.getAnalyser())
        dispatch({ type: 'STARTED', session })
      } catch (err) {
        releaseRecorder()
        if (isAbortError(err) || !mountedRef.current) return
        let message = err instanceof Error ? err.message : 'The meeting could not be started.'
        if (err instanceof ApiError) message = `The meeting could not be created on the server. ${err.message}`
        dispatch({ type: 'START_FAILED', message })
      } finally {
        busyRef.current = false
      }
    },
    [api, end, releaseRecorder, sendChunk],
  )

  const pause = useCallback(async () => {
    const rec = recorderRef.current
    if (!rec || !rec.isRecording) return
    dispatch({ type: 'PAUSE' })
    await rec.pause()
    setElapsedMs(rec.elapsedMs())
  }, [])

  const resume = useCallback(() => {
    const rec = recorderRef.current
    if (!rec || rec.isRecording) return
    rec.resume()
    dispatch({ type: 'RESUME' })
  }, [])

  const retryFinish = useCallback(async () => {
    if (busyRef.current) return
    busyRef.current = true
    dispatch({ type: 'FINISH_RETRY' })
    await finalize()
    busyRef.current = false
  }, [finalize])

  const reset = useCallback(() => {
    if (busyRef.current) return
    sessionIdRef.current = null
    blobsRef.current.clear()
    setElapsedMs(0)
    dispatch({ type: 'RESET' })
  }, [])

  /** Stop everything immediately (used when the user leaves the page). */
  const abandon = useCallback(() => {
    abortRef.current.abort()
    abortRef.current = new AbortController()
    releaseRecorder()
    blobsRef.current.clear()
  }, [releaseRecorder])

  useEffect(() => {
    mountedRef.current = true
    abortRef.current = new AbortController() // StrictMode remounts after an unmount
    const blobs = blobsRef.current
    return () => {
      mountedRef.current = false
      abortRef.current.abort()
      recorderRef.current?.release()
      recorderRef.current = null
      blobs.clear()
    }
  }, [])

  return {
    state,
    elapsedMs,
    analyser,
    start,
    pause,
    resume,
    end,
    retryFinish,
    retrySegment,
    reset,
    abandon,
  }
}
