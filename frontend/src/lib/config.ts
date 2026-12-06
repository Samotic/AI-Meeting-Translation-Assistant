export type ApiMode = 'real' | 'mock'

export interface AppConfig {
  apiMode: ApiMode
  apiBaseUrl: string
  segmentMs: number
}

const DEFAULT_SEGMENT_MS = 20_000
/** Shorter parts in demo mode so results appear quickly. */
const MOCK_SEGMENT_MS = 6_000
const MIN_SEGMENT_MS = 2_000
const MAX_SEGMENT_MS = 60_000

/**
 * `npm run dev:mock` starts Vite with `--mode mock`, which switches to the
 * demo adapter with shorter chunks without needing an extra env file.
 */
export function parseConfig(env: Record<string, string | undefined>): AppConfig {
  const mockMode = env.MODE === 'mock'
  const apiMode: ApiMode = mockMode || env.VITE_API_MODE?.trim().toLowerCase() === 'mock' ? 'mock' : 'real'
  const apiBaseUrl = (env.VITE_API_BASE_URL?.trim() || 'http://localhost:8000').replace(/\/+$/, '')
  const parsed = Number(env.VITE_SEGMENT_MS)
  const segmentMs = Number.isFinite(parsed) && parsed > 0
    ? Math.min(MAX_SEGMENT_MS, Math.max(MIN_SEGMENT_MS, Math.round(parsed)))
    : mockMode
      ? MOCK_SEGMENT_MS
      : DEFAULT_SEGMENT_MS
  return { apiMode, apiBaseUrl, segmentMs }
}

export const config: AppConfig = parseConfig(import.meta.env as Record<string, string | undefined>)
