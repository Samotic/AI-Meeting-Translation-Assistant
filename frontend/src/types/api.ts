// Types mirroring the backend contract in docs/api.md (app/models/schemas.py).
//
//   session status   active | finished
//   segment status   completed | empty (silence, NO_SPEECH) | failed (error_code set)
//   summary status   pending | completed | failed (error_code set)

export type LanguageCode = 'en' | 'tr' | 'fa'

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
  started_at?: string | null
  summary_status?: SummaryStatus | null
}

export type SummaryStatus = 'pending' | 'completed' | 'failed'

export interface SummaryKeyPoint {
  title: string
  points: string[]
}

/** A transcript part that an extracted item or an answer is based on. */
export interface SourceRef {
  segment_id: string
  sequence_number: number
  start_ms: number
}

export type ActionStatus = 'not_specified' | 'planned' | 'in_progress' | 'done' | 'blocked'

export interface InsightNote {
  description: string
  sources: SourceRef[]
}

export interface InsightDecision extends InsightNote {
  /** Null: the transcript does not say who decided. */
  decided_by: string | null
}

export interface InsightAction {
  task: string
  /** Null: no one is named in the transcript. */
  assignee: string | null
  /** Null: no deadline is stated. */
  deadline: string | null
  status: ActionStatus
  sources: SourceRef[]
}

export interface InsightDate {
  date: string
  description: string
  sources: SourceRef[]
}

export interface InsightQuestion {
  question: string
  sources: SourceRef[]
}

/** Structured facts extracted from the transcript, each with its sources. */
export interface MeetingInsights {
  topics: InsightNote[]
  decisions: InsightDecision[]
  /** Proposed in the meeting but not agreed. */
  suggestions: InsightNote[]
  action_items: InsightAction[]
  important_dates: InsightDate[]
  follow_ups: InsightNote[]
  open_questions: InsightQuestion[]
  /** Items the model wrote that the transcript checks removed. */
  removed: number
  /** Names or dates set to "not stated" because the cited parts do not contain them. */
  cleared: number
}

/** The end-of-meeting AI summary (GET/POST /api/sessions/{id}/summary). */
export interface MeetingSummary {
  session_id: string
  status: SummaryStatus
  overview: string | null
  key_points: SummaryKeyPoint[]
  decisions: string[]
  action_items: string[]
  open_questions: string[]
  provider: string | null
  model: string | null
  /** False for the labelled mock/demo summarizer. */
  ai_generated: boolean
  error_code: string | null
  message: string | null
  updated_at: string | null
  /** Null when extraction was not run or failed (see insights_error). */
  insights: MeetingInsights | null
  insights_error: string | null
  /** Language of the text: summaries are written in English, other languages are machine translations. */
  language: LanguageCode
  translated_by: string | null
}

export interface AskTurn {
  question: string
  answer: string
}

export interface Citation extends SourceRef {
  text: string
  translation: string
}

/** POST /api/sessions/{id}/ask: an answer from this meeting's transcript only. */
export interface AskAnswer {
  question: string
  found: boolean
  /** Null when the transcript does not answer the question. */
  answer: string | null
  citations: Citation[]
  /** False: some words of the answer are not in the cited parts. Null: not checkable. */
  grounded: boolean | null
  scope: 'full' | 'retrieved'
  provider: string
  model: string
  /** True for the labelled demo adapter (no AI). */
  demo?: boolean
}

export interface ReportOptions {
  language: LanguageCode
  includeTranscript: boolean
}

/** What GET /health says about the backend (used by the privacy notice). */
export interface ServerInfo {
  mode: 'real' | 'mock' | (string & {})
  asr: string | null
  translation: string | null
  summary: string | null
  /** True when any configured provider is a cloud service (Groq). */
  cloud: boolean
  /** Null when the backend does not say. */
  providers: Record<string, string | null> | null
  /** Languages a new meeting may use (Persian only when the server can translate it). */
  languages: LanguageCode[]
  /** The model that answers questions; null when questions are not available. */
  questions: string | null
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
  asr_provider?: string | null
  mt_provider?: string | null
}

export interface CreateSessionRequest {
  source_language: LanguageCode
  target_language: LanguageCode
  title?: string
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
   * The meetings this browser created (it holds their tokens), newest first:
   * POST /api/sessions/lookup. If the backend has no such endpoint, an
   * ApiError with status 404/405 is thrown and the UI says history is unavailable.
   */
  listSessions(signal?: AbortSignal): Promise<MeetingSession[]>
  /** The stored summary, or null when none was generated yet. `language`: machine-translated to it. */
  getSummary(sessionId: string, signal?: AbortSignal, language?: LanguageCode): Promise<MeetingSummary | null>
  /** Generate (or regenerate) the summary of a finished meeting. Can take minutes. */
  generateSummary(sessionId: string, signal?: AbortSignal): Promise<MeetingSummary>
  /** Where speech recognition, translation and the summary run. */
  getServerInfo(signal?: AbortSignal): Promise<ServerInfo>
  /** Ask about this meeting; answered only from its transcript, with cited parts. */
  ask(sessionId: string, question: string, history: AskTurn[], signal?: AbortSignal): Promise<AskAnswer>
  /** The PDF report (GET /api/sessions/{id}/report.pdf). */
  downloadReport(sessionId: string, opts: ReportOptions, signal?: AbortSignal): Promise<Blob>
}
