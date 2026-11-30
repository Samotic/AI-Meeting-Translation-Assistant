import { createContext, useContext } from 'react'
import { config } from '../lib/config'
import type { MeetingApi } from '../types/api'
import { createMockApi } from './mockApi'
import { createRealApi } from './realApi'

/**
 * The adapter is chosen once, from configuration. A failing real backend is
 * never replaced by the demo adapter behind the user's back.
 */
export function createApi(): MeetingApi {
  return config.apiMode === 'mock' ? createMockApi() : createRealApi(config.apiBaseUrl)
}

export const ApiContext = createContext<MeetingApi | null>(null)

export function useApi(): MeetingApi {
  const api = useContext(ApiContext)
  if (!api) throw new Error('useApi must be used inside <ApiContext.Provider>')
  return api
}

export { ApiError, isAbortError } from './http'
