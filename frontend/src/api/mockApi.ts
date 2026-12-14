import type { AskAnswer, LanguageCode, MeetingApi, MeetingInsights, MeetingSession, MeetingSummary, TranscriptSegment } from '../types/api'
import { ApiError } from './http'

/**
 * DEMO ADAPTER — NOT REAL AI.
 *
 * Used only when VITE_API_MODE=mock. It ignores the audio content and returns
 * fixed sample sentences so the interface can be shown before the backend
 * exists. The UI labels everything from this adapter as "Demo mode". Data is
 * kept in memory only and disappears on page reload.
 */

const SAMPLE_PAIRS: ReadonlyArray<Record<LanguageCode, string>> = [
  { en: "Welcome to today's meeting. Let's discuss our project progress.", tr: 'Bugünkü toplantıya hoş geldiniz. Projemizin ilerlemesini konuşalım.', fa: 'به جلسه امروز خوش آمدید. بیایید درباره پیشرفت پروژه صحبت کنیم.' },
  { en: 'The speech recognition service is ready for integration.', tr: 'Konuşma tanıma servisi entegrasyona hazır.', fa: 'سرویس تشخیص گفتار برای یکپارچه‌سازی آماده است.' },
  { en: 'Next week we will connect the frontend to the backend.', tr: 'Gelecek hafta ön yüzü arka uca bağlayacağız.', fa: 'هفته آینده فرانت‌اند را به بک‌اند متصل می‌کنیم.' },
  { en: 'Please review the pull request before Friday.', tr: 'Lütfen çekme isteğini cuma gününden önce inceleyin.', fa: 'لطفاً درخواست ادغام را قبل از جمعه بررسی کنید.' },
  { en: 'Translation quality looks good for short sentences.', tr: 'Kısa cümlelerde çeviri kalitesi iyi görünüyor.', fa: 'کیفیت ترجمه برای جمله‌های کوتاه خوب به نظر می‌رسد.' },
  { en: 'Thank you everyone, see you at the next meeting.', tr: 'Herkese teşekkürler, bir sonraki toplantıda görüşürüz.', fa: 'از همه متشکرم، در جلسه بعدی می‌بینمتان.' },
]

const words = (text: string) => new Set(text.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter((w) => w.length >= 4))

/** Demo "insights": found by fixed rules in the sample sentences, not by AI. */
function demoInsights(spoken: TranscriptSegment[]): MeetingInsights {
  const ref = (s: TranscriptSegment) => [{ segment_id: s.segment_id, sequence_number: s.sequence_number, start_ms: s.start_ms ?? 0 }]
  const review = spoken.find((s) => /pull request/i.test(s.original_text + s.translated_text) || /Friday|cuma|جمعه/i.test(s.original_text))
  const connect = spoken.find((s) => /frontend|ön yüz|فرانت/i.test(s.original_text))
  return {
    topics: spoken.slice(0, 1).map((s) => ({ description: 'Project progress (demo)', sources: ref(s) })),
    decisions: [],
    suggestions: [],
    action_items: [
      ...(review ? [{ task: 'Review the pull request (demo)', assignee: null, deadline: 'before Friday', status: 'not_specified' as const, sources: ref(review) }] : []),
      ...(connect ? [{ task: 'Connect the frontend to the backend (demo)', assignee: null, deadline: 'next week', status: 'planned' as const, sources: ref(connect) }] : []),
    ],
    important_dates: [],
    follow_ups: [],
    open_questions: [],
    removed: 0,
    cleared: 0,
  }
}

export interface MockOptions {
  /** Simulated processing delay per segment, in ms. */
  latencyMs?: number
  now?: () => Date
}

const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    if (signal?.aborted) return reject(new ApiError('Request was cancelled.', { kind: 'aborted' }))
    const t = setTimeout(resolve, ms)
    signal?.addEventListener('abort', () => {
      clearTimeout(t)
      reject(new ApiError('Request was cancelled.', { kind: 'aborted' }))
    }, { once: true })
  })

export function createMockApi(opts: MockOptions = {}): MeetingApi {
  const latency = opts.latencyMs ?? 900
  const now = opts.now ?? (() => new Date())
  const sessions = new Map<string, MeetingSession>()
  const segments = new Map<string, TranscriptSegment[]>()
  const summaries = new Map<string, MeetingSummary>()
  let counter = 0

  const notFound = () =>
    new ApiError('Session not found.', { kind: 'http', status: 404, code: 'SESSION_NOT_FOUND' })

  const get = (id: string) => {
    const s = sessions.get(id)
    if (!s) throw notFound()
    return s
  }

  return {
    mode: 'mock',

    async createSession(req, signal) {
      await sleep(250, signal)
      counter += 1
      const id = `demo-${now().getTime().toString(36)}-${counter}`
      const session: MeetingSession = {
        session_id: id,
        source_language: req.source_language,
        target_language: req.target_language,
        status: 'active',
        created_at: now().toISOString(),
        ended_at: null,
        title: req.title?.trim() || `Demo meeting ${counter}`,
        started_at: now().toISOString(),
        summary_status: null,
      }
      sessions.set(id, session)
      segments.set(id, [])
      return { ...session }
    },

    async uploadSegment(sessionId, req, signal) {
      await sleep(latency, signal)
      const session = get(sessionId)
      if (session.status !== 'active') {
        throw new ApiError('Session is already finished.', { kind: 'http', status: 409, code: 'SESSION_FINISHED' })
      }
      const list = segments.get(sessionId)!
      const existing = list.find((s) => s.sequence_number === req.sequence_number)
      if (existing) return { ...existing } // idempotent re-upload

      const base = {
        segment_id: `${sessionId}-${req.sequence_number}`,
        session_id: sessionId,
        sequence_number: req.sequence_number,
        start_ms: Math.round(req.chunk_start_ms),
        end_ms: Math.round(req.chunk_start_ms + req.duration_ms),
        source_language: session.source_language,
        target_language: session.target_language,
        provider: 'demo',
      }
      let seg: TranscriptSegment
      if (req.audio.size === 0) {
        seg = { ...base, original_text: '', translated_text: '', status: 'failed', error_code: 'EMPTY_AUDIO' }
      } else {
        const pair = SAMPLE_PAIRS[(list.filter((s) => s.status === 'completed').length) % SAMPLE_PAIRS.length]
        seg = {
          ...base,
          original_text: pair[session.source_language],
          translated_text: pair[session.target_language],
          status: 'completed',
          error_code: null,
        }
      }
      list.push(seg)
      return { ...seg }
    },

    async getSession(sessionId, signal) {
      await sleep(150, signal)
      return { ...get(sessionId) }
    },

    async getTranscript(sessionId, signal) {
      await sleep(200, signal)
      get(sessionId)
      return [...segments.get(sessionId)!].sort((a, b) => a.sequence_number - b.sequence_number)
    },

    async finishSession(sessionId, signal) {
      await sleep(250, signal)
      const s = get(sessionId)
      if (s.status === 'active') {
        s.status = 'finished'
        s.ended_at = now().toISOString()
        const ends = segments.get(sessionId)!.map((x) => x.end_ms ?? 0)
        s.duration_ms = ends.length ? Math.max(...ends) : 0
      }
      return { ...s }
    },

    async deleteSession(sessionId, signal) {
      await sleep(150, signal)
      get(sessionId)
      sessions.delete(sessionId)
      segments.delete(sessionId)
      summaries.delete(sessionId)
    },

    async listSessions(signal) {
      await sleep(200, signal)
      return [...sessions.values()]
        .map((s) => ({ ...s }))
        .sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? ''))
    },

    // Demo summaries are not translated: the language argument is ignored.
    async getSummary(sessionId, signal) {
      await sleep(100, signal)
      get(sessionId)
      const found = summaries.get(sessionId)
      return found ? { ...found } : null
    },

    /** A summary-shaped text built from the demo sentences. It is NOT AI and says so. */
    async generateSummary(sessionId, signal) {
      await sleep(latency, signal)
      const s = get(sessionId)
      if (s.status !== 'finished') {
        throw new ApiError('End the meeting before generating its summary.', { kind: 'http', status: 409, code: 'SESSION_ACTIVE' })
      }
      const spoken = segments.get(sessionId)!.filter((x) => x.status === 'completed' && x.original_text)
      const base = {
        session_id: sessionId, provider: 'mock', model: 'mock', ai_generated: false, updated_at: now().toISOString(),
        insights: null, insights_error: null, language: 'en' as const, translated_by: null,
      }
      const summary: MeetingSummary = spoken.length === 0
        ? { ...base, status: 'failed', overview: null, key_points: [], decisions: [], action_items: [], open_questions: [], error_code: 'EMPTY_TRANSCRIPT', message: 'The meeting has no recognised speech to summarise.' }
        : {
            ...base,
            status: 'completed',
            overview: `DEMO SUMMARY (no AI was used). The demo meeting has ${spoken.length} part${spoken.length === 1 ? '' : 's'} of sample text.`,
            key_points: [{ title: 'First lines of the transcript', points: spoken.slice(0, 3).map((x) => x.original_text) }],
            decisions: [],
            action_items: [],
            open_questions: [],
            error_code: null,
            message: null,
            insights: demoInsights(spoken),
          }
      summaries.set(sessionId, summary)
      s.summary_status = summary.status
      return { ...summary }
    },

    async getServerInfo(signal) {
      await sleep(50, signal)
      return { mode: 'mock', asr: 'demo', translation: 'demo', summary: 'demo', cloud: false, providers: null, languages: ['en', 'tr', 'fa'], questions: 'demo' }
    },

    /** DEMO: points at the sample lines that share words with the question. Not AI. */
    async ask(sessionId, question, _history, signal) {
      await sleep(400, signal)
      get(sessionId)
      const asked = words(question)
      const hits = segments.get(sessionId)!.filter((s) => s.status === 'completed' && [...words(`${s.original_text} ${s.translated_text}`)].some((w) => asked.has(w)))
      const base: AskAnswer = { question, found: false, answer: null, citations: [], grounded: null, scope: 'full', provider: 'demo', model: 'demo', demo: true }
      if (hits.length === 0) return base
      return {
        ...base,
        found: true,
        answer: `DEMO (no AI was used): these sample lines share words with your question.`,
        citations: hits.slice(0, 3).map((s) => ({ segment_id: s.segment_id, sequence_number: s.sequence_number, start_ms: s.start_ms ?? 0, text: s.original_text, translation: s.translated_text })),
      }
    },

    async downloadReport() {
      throw new ApiError('PDF reports are made by the backend; demo mode has no backend.', { kind: 'http', status: 501, code: 'DEMO_UNAVAILABLE' })
    },
  }
}
