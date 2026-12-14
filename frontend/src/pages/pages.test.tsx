import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiContext } from '../api'
import { ApiError } from '../api/http'
import { createMockApi } from '../api/mockApi'
import { ToastProvider } from '../components/ui/Toast'
import { routes } from '../routes'
import type { MeetingApi } from '../types/api'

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

const notImplemented = () => Promise.reject(new ApiError('Not Found', { kind: 'http', status: 404 }))

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

describe('Dashboard', () => {
  it('shows an honest empty state and a working start action', async () => {
    const router = renderAt('/', createMockApi({ latencyMs: 0 }))
    expect(await screen.findByText('No meetings yet')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('link', { name: 'Start New Meeting' }))
    expect(router.state.location.pathname).toBe('/meeting')
  })

  it('explains when the backend has no session list', async () => {
    const api = { ...createMockApi(), mode: 'real' as const, listSessions: notImplemented }
    renderAt('/', api)
    expect(await screen.findByText('Meeting history is not available yet')).toBeInTheDocument()
  })

  it('lists real sessions from the API', async () => {
    const api = createMockApi({ latencyMs: 0 })
    await api.createSession({ source_language: 'en', target_language: 'tr' })
    renderAt('/', api)
    expect(await screen.findByText('Demo meeting 1')).toBeInTheDocument()
  })
})

describe('History', () => {
  it('shows an error with a working retry', async () => {
    const base = createMockApi({ latencyMs: 0 })
    let calls = 0
    const api: MeetingApi = {
      ...base,
      listSessions: (signal) => {
        calls += 1
        return calls === 1 ? Promise.reject(new ApiError('Could not reach the backend.', { kind: 'network' })) : base.listSessions(signal)
      },
    }
    renderAt('/history', api)
    expect(await screen.findByText('Could not reach the backend.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /try again/i }))
    expect(await screen.findByText('No meetings yet')).toBeInTheDocument()
  })

  it('deletes a meeting after confirmation', async () => {
    const api = createMockApi({ latencyMs: 0 })
    await api.createSession({ source_language: 'en', target_language: 'tr' })
    renderAt('/history', api)
    await userEvent.click(await screen.findByRole('button', { name: 'Delete Demo meeting 1' }))
    const dialog = screen.getByRole('dialog')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete' }))
    expect(await screen.findByText('No meetings yet')).toBeInTheDocument()
  })
})

describe('Transcript detail', () => {
  it('shows ordered original and translated text', async () => {
    const api = createMockApi({ latencyMs: 0 })
    const s = await api.createSession({ source_language: 'en', target_language: 'tr' })
    const audio = new Blob(['a'])
    await api.uploadSegment(s.session_id, { audio, sequence_number: 2, chunk_start_ms: 20000, duration_ms: 20000 })
    await api.uploadSegment(s.session_id, { audio, sequence_number: 1, chunk_start_ms: 0, duration_ms: 20000 })
    renderAt(`/history/${s.session_id}`, api)
    const original = await screen.findByRole('region', { name: 'Original · English' })
    const translation = screen.getByRole('region', { name: 'Translation · Turkish' })
    const nums = within(original).getAllByText(/^#\d$/).map((n) => n.textContent)
    expect(nums).toEqual(['#1', '#2'])
    expect(within(translation).getAllByText(/[ğüşıöç]/).length).toBeGreaterThan(0)
    expect(screen.getByRole('button', { name: /export \.txt/i })).toBeEnabled()
  })

  it('shows not found for unknown sessions', async () => {
    renderAt('/history/nope', createMockApi({ latencyMs: 0 }))
    expect(await screen.findByText('Meeting not found')).toBeInTheDocument()
  })
})

describe('Live meeting', () => {
  it('explains a denied microphone permission and does not create a session', async () => {
    vi.stubGlobal('isSecureContext', true)
    vi.stubGlobal('MediaRecorder', class { static isTypeSupported = () => true })
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: vi.fn(() => Promise.reject(new DOMException('denied', 'NotAllowedError'))) },
    })
    const api = createMockApi({ latencyMs: 0 })
    const create = vi.spyOn(api, 'createSession')
    renderAt('/meeting', api)
    // The privacy notice must be confirmed before the microphone can be requested.
    expect(screen.getByRole('button', { name: /start recording/i })).toBeDisabled()
    await userEvent.click(screen.getByRole('checkbox', { name: /i understand/i }))
    await userEvent.click(screen.getByRole('button', { name: /start recording/i }))
    expect(await screen.findByText(/microphone access was blocked/i)).toBeInTheDocument()
    expect(create).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: /start recording/i })).toBeEnabled()
  })

  it('keeps languages valid and labels demo mode', async () => {
    renderAt('/meeting', createMockApi())
    expect(screen.getAllByText(/demo mode/i).length).toBeGreaterThan(0)
    const source = screen.getByLabelText('Spoken language') as HTMLSelectElement
    const target = screen.getByLabelText('Translate to') as HTMLSelectElement
    await userEvent.selectOptions(source, 'tr')
    expect(source.value).toBe('tr')
    expect(target.value).toBe('en')
    await userEvent.click(screen.getByRole('button', { name: 'Swap languages' }))
    await waitFor(() => expect(source.value).toBe('en'))
  })
})

describe('Meeting summary', () => {
  it('generates a labelled demo summary below the transcript of a finished meeting', async () => {
    const api = createMockApi({ latencyMs: 0 })
    const s = await api.createSession({ source_language: 'en', target_language: 'tr' })
    await api.uploadSegment(s.session_id, { audio: new Blob(['a']), sequence_number: 1, chunk_start_ms: 0, duration_ms: 5000 })
    await api.finishSession(s.session_id)
    renderAt(`/history/${s.session_id}`, api)
    const panel = await screen.findByRole('region', { name: 'Meeting summary' })
    await userEvent.click(await within(panel).findByRole('button', { name: 'Generate summary' }))
    expect(await within(panel).findByText(/DEMO SUMMARY \(no AI was used\)/)).toBeInTheDocument()
    expect(within(panel).getByText('Demo · not AI')).toBeInTheDocument()
    // Decisions, action items, deadlines and unresolved questions: each empty one says so.
    expect(within(panel).getAllByText('None stated.')).toHaveLength(4)
  })

  it('shows a failed summary with its reason and retries it', async () => {
    const base = createMockApi({ latencyMs: 0 })
    const s = await base.createSession({ source_language: 'en', target_language: 'tr' })
    await base.uploadSegment(s.session_id, { audio: new Blob(['a']), sequence_number: 1, chunk_start_ms: 0, duration_ms: 5000 })
    await base.finishSession(s.session_id)
    let attempts = 0
    const api: MeetingApi = {
      ...base,
      getSummary: async () => ({ session_id: s.session_id, status: 'failed', overview: null, key_points: [], decisions: [], action_items: [], open_questions: [], provider: 'groq', model: null, ai_generated: true, error_code: 'SUMMARY_RATE_LIMITED', message: 'The summary service is busy. Try again in a minute.', updated_at: null, insights: null, insights_error: null, language: 'en', translated_by: null }),
      generateSummary: (id, signal) => {
        attempts += 1
        return base.generateSummary(id, signal)
      },
    }
    renderAt(`/history/${s.session_id}`, api)
    const panel = await screen.findByRole('region', { name: 'Meeting summary' })
    expect(await within(panel).findByText(/summary service is busy/)).toBeInTheDocument()
    expect(within(panel).getByText('(SUMMARY_RATE_LIMITED)')).toBeInTheDocument()
    await userEvent.click(within(panel).getByRole('button', { name: /try again/i }))
    expect(await within(panel).findByText(/DEMO SUMMARY/)).toBeInTheDocument()
    expect(attempts).toBe(1)
  })

  it('offers to finish a meeting that was left open by a reload', async () => {
    const api = createMockApi({ latencyMs: 0 })
    const s = await api.createSession({ source_language: 'en', target_language: 'tr' })
    renderAt(`/history/${s.session_id}`, api)
    await userEvent.click(await screen.findByRole('button', { name: 'Finish meeting' }))
    expect(await screen.findByRole('region', { name: 'Meeting summary' })).toBeInTheDocument()
    expect((await api.getSession(s.session_id)).status).toBe('finished')
  })
})

describe('Failed translation', () => {
  it('keeps the original text and marks only the translation as failed', async () => {
    const base = createMockApi({ latencyMs: 0 })
    const s = await base.createSession({ source_language: 'en', target_language: 'tr' })
    const api: MeetingApi = {
      ...base,
      getTranscript: async () => [{ segment_id: 'x', session_id: s.session_id, sequence_number: 1, start_ms: 0, end_ms: 5000, source_language: 'en', target_language: 'tr', original_text: 'We ship on Friday.', translated_text: '', status: 'failed', error_code: 'MT_FAILED' }],
    }
    renderAt(`/history/${s.session_id}`, api)
    const original = await screen.findByRole('region', { name: 'Original · English' })
    const translation = screen.getByRole('region', { name: 'Translation · Turkish' })
    expect(within(original).getByText('We ship on Friday.')).toBeInTheDocument()
    expect(within(translation).getByText('Translation failed for this part.')).toBeInTheDocument()
  })
})

describe('Privacy notice', () => {
  it('says when a cloud provider processes the audio', async () => {
    const api: MeetingApi = { ...createMockApi(), mode: 'real', getServerInfo: async () => ({ mode: 'real', asr: 'groq', translation: 'groq', summary: 'groq', cloud: true, providers: null, languages: ['en', 'tr'], questions: null }) }
    renderAt('/meeting', api)
    const notice = await screen.findByRole('region', { name: 'Privacy notice' })
    expect(await within(notice).findByText(/uses Groq, a cloud service/)).toBeInTheDocument()
  })

  it('says when everything runs on the backend computer', async () => {
    const api: MeetingApi = { ...createMockApi(), mode: 'real', getServerInfo: async () => ({ mode: 'real', asr: 'local', translation: 'local', summary: 'local', cloud: false, providers: null, languages: ['en', 'tr'], questions: null }) }
    renderAt('/meeting', api)
    expect(await screen.findByText(/run on the computer that runs the backend/)).toBeInTheDocument()
  })
})

describe('Routing', () => {
  it('shows a not found page', () => {
    renderAt('/does-not-exist', createMockApi())
    expect(screen.getByText('Page not found')).toBeInTheDocument()
  })
})
