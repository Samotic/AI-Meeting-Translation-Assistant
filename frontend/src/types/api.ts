// Types mirroring the API contract proposed in the repository README
// (section 7) and the ASR integration notes in docs/asr/integration.md.
// The backend (T03) is not implemented yet; keep these in sync with
// docs/api.md once it exists.

export type LanguageCode = 'en' | 'tr'

export type SessionStatus = 'active' | 'finished' | 'failed' | (string & {})

export type SegmentStatus =
  | 'completed'
  | 'failed'
  | 'empty'
  | (string & {})

/** Error codes defined by T04 (ASR) plus translation / session errors. */
export type SegmentErrorCode =
  | 'EMPTY_AUDIO'
  | 'INVALID_AUDIO'
  | 'NO_SPEECH'
  | 'ASR_FAILED'
  | 'ASR_TIMEOUT'
  | 'ASR_RATE_LIMITED'
  | 'ASR_AUTH_FAILED'
  | 'ASR_UNAVAILABLE'
  | 'MT_FAILED'
  | 'SESSION_NOT_FOUND'
  | (string & {})

export interface MeetingSession {
  session_id: string
  source_language: LanguageCode
  target_language: LanguageCode
  status: SessionStatus
  created_at?: string | null
  ended_at?: string | null
  title?: string | null
  /** Optional: total duration if the backend reports it. */
  duration_ms?: number | null
}

export interface TranscriptSegment {
  segment_id: string
  session_id: string
  sequence_number: number
  start_ms: number | null
  end_ms: number | null
  source_language: LanguageCode
  target_language: LanguageCode
  original_text: string
  translated_text: string
  status: SegmentStatus
  error_code?: SegmentErrorCode | null
  /** Optional ASR provider name, e.g. "groq" or "local" (see integration.md). */
  provider?: string | null
}

export interface CreateSessionRequest {
  source_language: LanguageCode
  target_language: LanguageCode
}

export interface UploadSegmentRequest {
  audio: Blob
  /** Position of the chunk within the session, starting at 1. */
  sequence_number: number
  /** Time since the session started, in ms (T04: `chunk_start_ms`). */
  chunk_start_ms: number
  /** Duration of the recorded chunk, in ms. */
  duration_ms: number
}

/**
 * The boundary between the UI and a backend. There are two implementations:
 * the real HTTP client and an explicitly labelled demo adapter.
 */
export interface MeetingApi {
  readonly mode: 'real' | 'mock'
  createSession(req: CreateSessionRequest, signal?: AbortSignal): Promise<MeetingSession>
  uploadSegment(
    sessionId: string,
    req: UploadSegmentRequest,
    signal?: AbortSignal,
  ): Promise<TranscriptSegment>
  getSession(sessionId: string, signal?: AbortSignal): Promise<MeetingSession>
  getTranscript(sessionId: string, signal?: AbortSignal): Promise<TranscriptSegment[]>
  finishSession(sessionId: string, signal?: AbortSignal): Promise<MeetingSession>
  deleteSession(sessionId: string, signal?: AbortSignal): Promise<void>
  /**
   * Not part of the README's proposed contract. Called as GET /api/sessions;
   * if the backend does not provide it, an ApiError with status 404/405 is
   * thrown and the UI explains that history is unavailable.
   */
  listSessions(signal?: AbortSignal): Promise<MeetingSession[]>
}
