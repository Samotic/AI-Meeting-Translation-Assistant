import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiContext, ApiError } from '../../api'
import { createMockApi } from '../../api/mockApi'
import { toAskAnswer, toInsights, toServerInfo, toSummary } from '../../api/normalize'
import { buildSummaryMarkdown } from '../../lib/exportSummary'
import { selectLanguage } from '../../lib/languages'
import { routes } from '../../routes'
import type { AskAnswer, MeetingApi, MeetingInsights, MeetingSummary } from '../../types/api'
import { LanguageControls } from '../meeting/LanguageControls'
import { TranscriptPanels } from '../meeting/TranscriptPanels'
import { SummaryPanel } from '../summary/SummaryPanel'
import { ToastProvider } from '../ui/Toast'
import { AskPanel } from './AskPanel'
import { InsightsView } from './InsightsView'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  window.localStorage.clear()
})

function withApi(api: MeetingApi, ui: ReactNode) {
  return render(
    <ApiContext.Provider value={api}>
      <ToastProvider>{ui}</ToastProvider>
    </ApiContext.Provider>,
  )
}

const ref = (n: number, ms = (n - 1) * 20_000) => ({ segment_id: `seg-${n}`, sequence_number: n, start_ms: ms })

const INSIGHTS: MeetingInsights = {
  topics: [{ description: 'Release of version two', sources: [ref(1)] }],
  decisions: [{ description: 'Release version two on Friday', decided_by: null, sources: [ref(2)] }],
  suggestions: [{ description: 'A beta for iPad users', sources: [ref(5)] }],
  action_items: [
    { task: 'Write the release notes', assignee: 'Daniel', deadline: 'Thursday', status: 'planned', sources: [ref(3)] },
    { task: 'Check the Android build', assignee: null, deadline: null, status: 'not_specified', sources: [ref(4)] },
  ],
  important_dates: [{ date: 'Monday', description: 'Marketing email goes out', sources: [ref(6)] }],
  follow_ups: [],
  open_questions: [{ question: 'Is the Android build ready?', sources: [ref(4)] }],
  removed: 2,
  cleared: 1,
}

const SUMMARY: MeetingSummary = {
  session_id: 's1',
  status: 'completed',
  overview: 'The team agreed to release version two on Friday.',
  key_points: [{ title: 'Release', points: ['Testing is finished.'] }],
  decisions: ['Release on Friday'],
  action_items: ['Daniel - write the release notes - Thursday'],
  open_questions: [],
  provider: 'groq',
  model: 'openai/gpt-oss-120b',
  ai_generated: true,
  error_code: null,
  message: null,
  updated_at: null,
  insights: INSIGHTS,
  insights_error: null,
  language: 'en',
  translated_by: null,
}

describe('normalising intelligence answers', () => {
  it('keeps only extracted items that cite a transcript part and leaves missing details empty', () => {
    const out = toInsights({
      decisions: [{ description: 'Ship on Friday', sources: [ref(2)] }, { description: 'No source', sources: [] }],
      action_items: [{ task: 'Notes', assignee: '  ', deadline: null, status: 'whatever', sources: [ref(3)] }],
    })!
    expect(out.decisions).toHaveLength(1)
    expect(out.decisions[0].decided_by).toBeNull()
    expect(out.action_items[0]).toMatchObject({ assignee: null, deadline: null, status: 'not_specified' })
    expect(toInsights(null)).toBeNull()
  })

  it('never shows an answer without a cited part as found', () => {
    const a = toAskAnswer({ found: true, answer: 'The budget is 1M.', citations: [], provider: 'groq', model: 'm' }, 'Budget?')
    expect(a).toMatchObject({ found: false, answer: null })
    expect(() => toAskAnswer({ answer: 'x' }, 'q')).toThrow(ApiError)
  })

  it('reads Persian summaries and the server languages', () => {
    expect(toSummary({ ...SUMMARY, language: 'fa' }, 's1').language).toBe('fa')
    expect(toServerInfo({ mode: 'real', languages: ['en', 'tr', 'fa', 'xx'] }).languages).toEqual(['en', 'tr', 'fa'])
    expect(toServerInfo({ mode: 'real' }).languages).toEqual(['en', 'tr'])
  })
})

describe('languages', () => {
  it('keeps English on one side of every meeting', () => {
    expect(selectLanguage({ source: 'en', target: 'tr' }, 'source', 'fa')).toEqual({ source: 'fa', target: 'en' })
    expect(selectLanguage({ source: 'tr', target: 'en' }, 'target', 'fa')).toEqual({ source: 'en', target: 'fa' })
    expect(selectLanguage({ source: 'en', target: 'tr' }, 'target', 'fa')).toEqual({ source: 'en', target: 'fa' })
  })

  it('offers Persian only when the server can translate it', () => {
    const { rerender } = render(<LanguageControls pair={{ source: 'en', target: 'tr' }} onChange={() => undefined} available={['en', 'tr']} />)
    expect(screen.queryAllByRole('option', { name: 'Persian (Farsi)' })).toHaveLength(0)
    rerender(<LanguageControls pair={{ source: 'en', target: 'tr' }} onChange={() => undefined} available={['en', 'tr', 'fa']} />)
    expect(screen.getAllByRole('option', { name: 'Persian (Farsi)' })).toHaveLength(2)
  })

  it('writes Persian transcript text right to left', () => {
    render(<TranscriptPanels rows={[{ sequence: 1, startMs: 0, endMs: 5000, state: 'done', original: 'سلام به همه', translation: 'Hello everyone' }]} source="fa" target="en" />)
    expect(screen.getByText('سلام به همه')).toHaveAttribute('dir', 'rtl')
    expect(screen.getByText('Hello everyone')).toHaveAttribute('dir', 'ltr')
    expect(document.getElementById('seg-1')).not.toBeNull()
  })
})

describe('InsightsView', () => {
  it('shows missing owners and deadlines as "Not stated" and links every item to its evidence', async () => {
    const row = document.createElement('article')
    row.id = 'seg-3'
    row.scrollIntoView = vi.fn()
    document.body.appendChild(row)
    render(<InsightsView insights={INSIGHTS} dir="ltr" />)
    const actions = screen.getByRole('region', { name: 'Action items' })
    expect(within(actions).getByText('Daniel')).toBeInTheDocument()
    expect(within(actions).getAllByText('Not stated')).toHaveLength(2) // the Android task has neither
    expect(within(actions).getByText('Status not stated')).toBeInTheDocument()
    expect(screen.getByText('Proposed, not agreed')).toBeInTheDocument()
    expect(within(screen.getByRole('region', { name: 'Decisions' })).getByText('Not stated')).toBeInTheDocument() // decided by
    await userEvent.click(within(actions).getByRole('button', { name: 'Show transcript part 3 at 00:40' }))
    expect(row.scrollIntoView).toHaveBeenCalled()
    expect(row.classList.contains('evidence-flash')).toBe(true)
    expect(screen.getByText(/were removed \(2 this time\)/)).toBeInTheDocument()
    row.remove()
  })

  it('exports the details with "not stated" and source times, never invented ones', () => {
    const md = buildSummaryMarkdown(SUMMARY, { title: 'Release' })
    expect(md).toContain('Check the Android build — owner: not stated; deadline: not stated; status: not stated [01:00]')
    expect(md).toContain('Write the release notes — owner: Daniel; deadline: Thursday; status: planned [00:40]')
    expect(md).toContain('## Proposed, not agreed')
  })
})

const answer = (over: Partial<AskAnswer> = {}): AskAnswer => ({
  question: 'q',
  found: true,
  answer: 'The release is on Friday.',
  citations: [{ ...ref(2), text: 'We agreed to release on Friday.', translation: 'Cuma günü yayınlamaya karar verdik.' }],
  grounded: true,
  scope: 'full',
  provider: 'groq',
  model: 'openai/gpt-oss-120b',
  ...over,
})

describe('AskPanel', () => {
  it('answers with the cited transcript parts and sends earlier questions for follow-ups', async () => {
    const ask = vi.fn().mockResolvedValueOnce(answer()).mockResolvedValueOnce(answer({ answer: 'Daniel.', citations: [{ ...ref(3), text: 'Daniel, can you write them?', translation: '' }] }))
    withApi({ ...createMockApi(), mode: 'real', ask }, <AskPanel sessionId="s1" source="en" target="tr" cloud />)
    await userEvent.type(screen.getByLabelText('Your question about this meeting'), 'When is the release?{Enter}')
    expect(await screen.findByText('The release is on Friday.')).toBeInTheDocument()
    expect(screen.getByText('“We agreed to release on Friday.”')).toBeInTheDocument()
    expect(screen.getByText(/sent to Groq’s cloud service/)).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Your question about this meeting'), 'Who writes the notes?{Enter}')
    expect(await screen.findByText('Daniel.')).toBeInTheDocument()
    expect(ask.mock.calls[1][2]).toEqual([{ question: 'When is the release?', answer: 'The release is on Friday.' }])
  })

  it('says clearly when the transcript has no answer, and warns about unsupported words', async () => {
    const ask = vi.fn().mockResolvedValueOnce(answer({ found: false, answer: null, citations: [] })).mockResolvedValueOnce(answer({ grounded: false }))
    withApi({ ...createMockApi(), mode: 'real', ask }, <AskPanel sessionId="s1" source="en" target="tr" cloud={false} />)
    await userEvent.type(screen.getByLabelText('Your question about this meeting'), 'What is the budget?{Enter}')
    expect(await screen.findByText('Not found in the transcript.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Ask' }))
    await userEvent.type(screen.getByLabelText('Your question about this meeting'), 'And the date?{Enter}')
    expect(await screen.findByText(/do not appear in the cited parts/)).toBeInTheDocument()
  })

  it('shows provider errors with a way to ask again', async () => {
    const ask = vi.fn().mockRejectedValueOnce(new ApiError('busy', { kind: 'http', status: 429, code: 'AI_RATE_LIMITED' })).mockResolvedValueOnce(answer())
    withApi({ ...createMockApi(), mode: 'real', ask }, <AskPanel sessionId="s1" source="en" target="tr" cloud={false} />)
    await userEvent.click(screen.getByRole('button', { name: 'What decisions did we make?' }))
    expect(await screen.findByText(/AI service is busy/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Ask again' }))
    expect(await screen.findByText('The release is on Friday.')).toBeInTheDocument()
  })
})

describe('SummaryPanel intelligence', () => {
  it('shows the summary in the meeting’s other language, labelled as a machine translation', async () => {
    const tr: MeetingSummary = { ...SUMMARY, language: 'tr', translated_by: 'groq:openai/gpt-oss-120b', overview: 'Ekip, sürüm ikiyi cuma günü yayınlamayı kabul etti.' }
    const getSummary = vi.fn(async (_id: string, _signal?: AbortSignal, language?: string) => (language === 'tr' ? tr : SUMMARY))
    withApi({ ...createMockApi(), mode: 'real', getSummary }, <SummaryPanel sessionId="s1" finished languages={['en', 'tr']} />)
    expect(await screen.findByText(SUMMARY.overview!)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Türkçe' }))
    expect(await screen.findByText(tr.overview!)).toBeInTheDocument()
    expect(screen.getByText(/Machine-translated from English/)).toBeInTheDocument()
    expect(getSummary).toHaveBeenLastCalledWith('s1', expect.anything(), 'tr')
    await userEvent.click(screen.getByRole('button', { name: 'English' }))
    expect(await screen.findByText(SUMMARY.overview!)).toBeInTheDocument()
  })

  it('falls back to English when the translation fails', async () => {
    const getSummary = vi.fn(async (_id: string, _s?: AbortSignal, language?: string) => {
      if (language) throw new ApiError('The summary cannot be translated to this language on this server.', { kind: 'http', status: 422, code: 'LANGUAGE_UNAVAILABLE' })
      return SUMMARY
    })
    withApi({ ...createMockApi(), mode: 'real', getSummary }, <SummaryPanel sessionId="s1" finished languages={['fa', 'en']} />)
    await userEvent.click(await screen.findByRole('button', { name: 'فارسی' }))
    expect(await screen.findByText(/cannot be translated.*Showing English/)).toBeInTheDocument()
    expect(screen.getByText(SUMMARY.overview!)).toBeInTheDocument()
  })

  it('downloads the PDF report in the shown language, with the transcript when asked', async () => {
    const downloadReport = vi.fn(async () => new Blob(['%PDF-1.4'], { type: 'application/pdf' }))
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:x'), revokeObjectURL: vi.fn() }))
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    withApi({ ...createMockApi(), mode: 'real', getSummary: async () => SUMMARY, downloadReport }, <SummaryPanel sessionId="s1" finished languages={['en', 'tr']} />)
    await userEvent.click(await screen.findByLabelText('with transcript'))
    await userEvent.click(screen.getByRole('button', { name: 'PDF report' }))
    await waitFor(() => expect(downloadReport).toHaveBeenCalledWith('s1', { language: 'en', includeTranscript: true }))
    expect(click).toHaveBeenCalled()
  })

  it('explains missing linked details and keeps the plain summary lists', async () => {
    withApi({ ...createMockApi(), mode: 'real', getSummary: async () => ({ ...SUMMARY, insights: null, insights_error: 'AI_RATE_LIMITED' }) }, <SummaryPanel sessionId="s1" finished />)
    expect(await screen.findByText(/not available because the AI service was busy/)).toBeInTheDocument()
    expect(screen.getByText('Daniel - write the release notes - Thursday')).toBeInTheDocument()
  })
})

describe('meeting record page (demo adapter)', () => {
  it('offers questions and a disabled PDF report with its reason', async () => {
    const api = createMockApi({ latencyMs: 0 })
    const s = await api.createSession({ source_language: 'en', target_language: 'tr' })
    for (let n = 1; n <= 4; n++) await api.uploadSegment(s.session_id, { audio: new Blob(['a']), sequence_number: n, chunk_start_ms: (n - 1) * 5000, duration_ms: 5000 })
    await api.finishSession(s.session_id)
    await api.generateSummary(s.session_id)
    const router = createMemoryRouter(routes, { initialEntries: [`/history/${s.session_id}`] })
    render(
      <ApiContext.Provider value={api}>
        <ToastProvider>
          <RouterProvider router={router} />
        </ToastProvider>
      </ApiContext.Provider>,
    )
    const pdf = await screen.findByRole('button', { name: 'PDF report' })
    expect(pdf).toBeDisabled()
    expect(pdf).toHaveAttribute('title', expect.stringMatching(/demo mode has no backend/))
    expect(within(screen.getByRole('region', { name: 'Action items' })).getByText('Review the pull request (demo)')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Your question about this meeting'), 'pull request?{Enter}')
    expect(await screen.findByText(/DEMO \(no AI was used\)/)).toBeInTheDocument()
    expect(screen.getByText('Demo · not AI', { selector: 'p' })).toBeInTheDocument()
  })
})
