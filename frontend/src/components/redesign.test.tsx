import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiContext } from '../api'
import { createMockApi } from '../api/mockApi'
import { filterSessions, foldText } from '../lib/archive'
import { coreView } from '../lib/coreState'
import { buildSummaryMarkdown } from '../lib/exportSummary'
import type { MeetingPhase } from '../lib/meetingMachine'
import { providerName } from '../lib/providers'
import { routes } from '../routes'
import type { MeetingApi, MeetingSession, MeetingSummary } from '../types/api'
import { NeuralCore } from './core/NeuralCore'
import { MeetingControls } from './meeting/MeetingControls'
import { SummaryPanel } from './summary/SummaryPanel'
import { ToastProvider } from './ui/Toast'

function renderAt(path: string, api: MeetingApi) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <ApiContext.Provider value={api}>
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>
    </ApiContext.Provider>,
  )
  return router
}

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

describe('coreView: the core follows real meeting events only', () => {
  it.each<[MeetingPhase, number, string, string]>([
    ['idle', 0, 'standby', 'System ready'],
    ['requesting-permission', 0, 'starting', 'Awaiting microphone'],
    ['recording', 0, 'listening', 'Listening'],
    ['paused', 0, 'paused', 'Paused'],
    ['stopping', 0, 'processing', 'Processing audio'],
    ['processing', 2, 'processing', 'Processing audio'],
    ['error', 0, 'error', 'Attention needed'],
    ['completed', 0, 'standby', 'System ready'],
  ])('%s with %i parts in flight → %s', (phase, pending, state, label) => {
    const v = coreView(phase, pending)
    expect(v.state).toBe(state)
    expect(v.label).toBe(label)
  })

  it('says parts are being transcribed and translated while listening, without separate fake stages', () => {
    expect(coreView('recording', 1).detail).toBe('Transcribing and translating 1 part')
    expect(coreView('recording', 3).detail).toBe('Transcribing and translating 3 parts')
    expect(coreView('recording', 0).detail).toBe('Microphone on')
  })

  it('shows summary generation only after the meeting is finished', () => {
    expect(coreView('completed', 0, 'generating').state).toBe('summarizing')
    expect(coreView('recording', 0, 'generating').state).toBe('listening')
  })
})

describe('NeuralCore', () => {
  it('exposes its state and label to assistive technology', () => {
    render(<NeuralCore view={coreView('paused', 0)} analyser={null} />)
    const core = screen.getByTestId('neural-core')
    expect(core).toHaveAttribute('data-state', 'paused')
    expect(core).toHaveAccessibleName('AI core: Paused. Microphone off.')
    expect(screen.getByTestId('core-label')).toHaveTextContent('Paused')
  })

  it('plays a pulse only after a part has arrived', () => {
    const { container, rerender } = render(<NeuralCore view={coreView('recording', 0)} analyser={null} pulseKey={0} />)
    expect(container.querySelector('.core-pulse')).toBeNull()
    rerender(<NeuralCore view={coreView('recording', 0)} analyser={null} pulseKey={1} />)
    expect(container.querySelector('.core-pulse')).not.toBeNull()
  })
})

describe('MeetingControls', () => {
  const noop = () => {}
  const base = { elapsedMs: 65_000, source: 'en', target: 'tr', micBlocked: false, onStart: noop, onPause: noop, onResume: noop, onEnd: noop }

  it('keeps Start disabled with the reason until it may start', () => {
    render(<MeetingControls {...base} phase="idle" canStart={false} startBlockedReason="Read and confirm the privacy notice first" />)
    const start = screen.getByRole('button', { name: 'Start recording' })
    expect(start).toBeDisabled()
    expect(start).toHaveAttribute('title', 'Read and confirm the privacy notice first')
    expect(screen.queryByText('Live')).toBeNull()
  })

  it('shows Pause and End meeting while recording, and calls the real actions', async () => {
    const onPause = vi.fn()
    const onEnd = vi.fn()
    render(<MeetingControls {...base} phase="recording" canStart={false} onPause={onPause} onEnd={onEnd} />)
    expect(screen.getByText('Live')).toBeInTheDocument()
    expect(screen.getByText('Mic on')).toBeInTheDocument()
    expect(screen.getByLabelText('Meeting duration 01:05')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Pause' }))
    await userEvent.click(screen.getByRole('button', { name: 'End meeting' }))
    expect(onPause).toHaveBeenCalledOnce()
    expect(onEnd).toHaveBeenCalledOnce()
    expect(screen.queryByRole('button', { name: 'Start recording' })).toBeNull()
  })

  it('offers Resume while paused and never says Live', async () => {
    const onResume = vi.fn()
    render(<MeetingControls {...base} phase="paused" canStart={false} onResume={onResume} />)
    expect(screen.queryByText('Live')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Resume' }))
    expect(onResume).toHaveBeenCalledOnce()
  })

  it('turns the main button into "Start a new meeting" after a finished meeting (no dead button)', async () => {
    const onNewMeeting = vi.fn()
    render(<MeetingControls {...base} phase="completed" canStart={false} onNewMeeting={onNewMeeting} />)
    expect(screen.queryByRole('button', { name: 'Start recording' })).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Start a new meeting' }))
    expect(onNewMeeting).toHaveBeenCalledOnce()
  })

  it('says when the microphone was blocked', () => {
    render(<MeetingControls {...base} phase="error" canStart micBlocked />)
    expect(screen.getByText('Mic blocked')).toBeInTheDocument()
  })
})

describe('Live meeting core', () => {
  it('starts in standby and shows an error state when the microphone is denied', async () => {
    vi.stubGlobal('isSecureContext', true)
    vi.stubGlobal('MediaRecorder', class { static isTypeSupported = () => true })
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: vi.fn(() => Promise.reject(new DOMException('denied', 'NotAllowedError'))) },
    })
    renderAt('/meeting', createMockApi({ latencyMs: 0 }))
    expect(screen.getByTestId('core-label')).toHaveTextContent('System ready')
    await userEvent.click(screen.getByRole('checkbox', { name: /i understand/i }))
    await userEvent.click(screen.getByRole('button', { name: 'Start recording' }))
    await waitFor(() => expect(screen.getByTestId('neural-core')).toHaveAttribute('data-state', 'error'))
    expect(screen.getByText('Mic blocked')).toBeInTheDocument()
  })

  it('lists where processing happens from the backend health check', async () => {
    const api: MeetingApi = {
      ...createMockApi(),
      mode: 'real',
      getServerInfo: async () => ({ mode: 'real', asr: 'local:base.en', translation: 'local', summary: 'local', cloud: false, providers: null, languages: ['en', 'tr'], questions: null }),
    }
    renderAt('/meeting', api)
    const status = await screen.findByRole('region', { name: 'System status' })
    expect(await within(status).findByText('Local · base.en')).toBeInTheDocument()
    expect(within(status).getByText('Backend computer')).toBeInTheDocument()
    expect(within(status).getByText('Connected')).toBeInTheDocument()
  })
})

describe('Dashboard core', () => {
  it('says the backend is offline instead of "ready" when it does not answer', async () => {
    const api: MeetingApi = { ...createMockApi(), getServerInfo: () => Promise.reject(new Error('down')) }
    renderAt('/', api)
    await waitFor(() => expect(screen.getByTestId('core-label')).toHaveTextContent('Backend offline'))
  })
})

describe('Summary intelligence', () => {
  const summary: MeetingSummary = {
    session_id: 's1',
    status: 'completed',
    overview: 'The team agreed to release on Friday.',
    key_points: [{ title: 'Topics', points: ['Release date'] }],
    decisions: ['Release on Friday'],
    action_items: ['Write the release notes'],
    open_questions: [],
    provider: 'local',
    model: 'Qwen2.5-1.5B-Instruct',
    ai_generated: true,
    error_code: null,
    message: null,
    updated_at: null,
    insights: null,
    insights_error: null,
    language: 'en',
    translated_by: null,
  }

  it('exports exactly what the summary says: no invented owners or deadlines', () => {
    const md = buildSummaryMarkdown(summary, { title: 'Release planning', duration: '5 min' })
    expect(md).toContain('# Release planning')
    expect(md).toContain('AI-generated by local (Qwen2.5-1.5B-Instruct)')
    expect(md).toContain('## Action items\n\n- Write the release notes')
    expect(md).toContain('## Open questions\n\n_None stated._')
    expect(md).not.toMatch(/owner|assignee|due/i)
  })

  it('labels demo output as not AI in the export', () => {
    expect(buildSummaryMarkdown({ ...summary, ai_generated: false })).toContain('No AI model was used')
  })

  it('reports generation to the core and lists action items', async () => {
    const api = createMockApi({ latencyMs: 0 })
    const s = await api.createSession({ source_language: 'en', target_language: 'tr' })
    await api.uploadSegment(s.session_id, { audio: new Blob(['a']), sequence_number: 1, chunk_start_ms: 0, duration_ms: 5000 })
    await api.finishSession(s.session_id)
    const activity = vi.fn()
    render(
      <ApiContext.Provider value={api}>
        <SummaryPanel sessionId={s.session_id} finished autoGenerate onActivity={activity} />
      </ApiContext.Provider>,
    )
    const panel = screen.getByRole('region', { name: 'Meeting summary' })
    expect(await within(panel).findByText('Demo · not AI')).toBeInTheDocument()
    expect(activity).toHaveBeenCalledWith('generating')
    expect(activity).toHaveBeenLastCalledWith('idle')
    expect(within(panel).getByRole('button', { name: /export \.md/i })).toBeInTheDocument()
  })
})

describe('Archive', () => {
  const sessions: MeetingSession[] = [
    { session_id: 'a', title: 'Release planning', source_language: 'en', target_language: 'tr', status: 'finished', summary_status: 'completed' },
    { session_id: 'b', title: 'Haftalık toplantı', source_language: 'tr', target_language: 'en', status: 'active' },
  ]

  it('filters by text and status', () => {
    expect(filterSessions(sessions, 'release', 'all').map((s) => s.session_id)).toEqual(['a'])
    expect(filterSessions(sessions, 'HAFTALIK', 'all').map((s) => s.session_id)).toEqual(['b'])
    expect(filterSessions(sessions, 'haftalik', 'all').map((s) => s.session_id)).toEqual(['b'])
    expect(foldText('İSTANBUL Şubat')).toBe('istanbul subat')
    expect(filterSessions(sessions, '', 'active').map((s) => s.session_id)).toEqual(['b'])
    expect(filterSessions(sessions, '', 'summary').map((s) => s.session_id)).toEqual(['a'])
  })

  it('searches the saved meetings and opens one', async () => {
    const api = createMockApi({ latencyMs: 0 })
    const a = await api.createSession({ source_language: 'en', target_language: 'tr', title: 'Release planning' })
    await api.createSession({ source_language: 'en', target_language: 'tr', title: 'Budget review' })
    await api.finishSession(a.session_id)
    const router = renderAt('/history', api)
    await screen.findByText('Budget review')
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search meetings' }), 'release')
    expect(screen.queryByText('Budget review')).toBeNull()
    expect(screen.getByText('1 of 2 meetings')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Not finished' }))
    expect(await screen.findByText('No matching meetings')).toBeInTheDocument()
    await userEvent.clear(screen.getByRole('searchbox', { name: 'Search meetings' }))
    await userEvent.click(screen.getByRole('link', { name: 'Budget review' }))
    await waitFor(() => expect(router.state.location.pathname).toMatch(/^\/history\//))
  })

  it('names providers plainly', () => {
    expect(providerName('groq')).toBe('Groq (cloud)')
    expect(providerName('local:base.en')).toBe('Local · base.en')
    expect(providerName(null)).toBe('Not configured')
  })
})
