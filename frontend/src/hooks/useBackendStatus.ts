import { useEffect, useState } from 'react'
import { useApi } from '../api'
import type { Reachability } from '../lib/providers'

const EVERY_MS = 30_000

/**
 * Whether the backend answers GET /health, checked now and every 30 s
 * (and when the browser comes back online). The demo adapter is always "online".
 */
export function useBackendStatus(): Reachability {
  const api = useApi()
  const [status, setStatus] = useState<Reachability>('checking')

  useEffect(() => {
    let ctrl = new AbortController()
    const check = () => {
      ctrl.abort()
      ctrl = new AbortController()
      const signal = ctrl.signal
      api.getServerInfo(signal).then(
        () => !signal.aborted && setStatus('online'),
        () => !signal.aborted && setStatus('offline'),
      )
    }
    check()
    const id = setInterval(check, EVERY_MS)
    window.addEventListener('online', check)
    return () => {
      clearInterval(id)
      window.removeEventListener('online', check)
      ctrl.abort()
    }
  }, [api])

  return status
}
