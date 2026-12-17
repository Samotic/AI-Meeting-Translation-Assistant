import { useEffect, useState } from 'react'
import { useApi } from '../api'

/** Whether the backend uses a cloud service (Groq), from GET /health; false until known. */
export function useServerCloud(): boolean {
  const api = useApi()
  const [cloud, setCloud] = useState(false)
  useEffect(() => {
    const ctrl = new AbortController()
    api.getServerInfo(ctrl.signal).then(
      (info) => !ctrl.signal.aborted && setCloud(info.cloud),
      () => undefined,
    )
    return () => ctrl.abort()
  }, [api])
  return cloud
}
