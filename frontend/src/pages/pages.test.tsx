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

afterEach(() => vi.unstubAllGlobals())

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

describe('Routing', () => {
  it('shows a not found page', () => {
    renderAt('/does-not-exist', createMockApi())
    expect(screen.getByText('Page not found')).toBeInTheDocument()
  })
})
