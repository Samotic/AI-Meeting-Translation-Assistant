import { useCallback, useEffect, useRef, useState } from 'react'
import { isAbortError } from '../api'

export type AsyncState<T> =
  | { status: 'loading'; data?: undefined; error?: undefined }
  | { status: 'success'; data: T; error?: undefined }
  | { status: 'error'; data?: undefined; error: unknown }

const sameDeps = (a: readonly unknown[], b: readonly unknown[]) => a.length === b.length && a.every((v, i) => Object.is(v, b[i]))

/**
 * Load data with abort on unmount / reload. A result is only shown for the
 * inputs it was loaded for, so stale responses never appear.
 */
export function useAsync<T>(load: (signal: AbortSignal) => Promise<T>, deps: readonly unknown[]) {
  const [nonce, setNonce] = useState(0)
  const key = [...deps, nonce]
  const [settled, setSettled] = useState<{ key: readonly unknown[]; state: AsyncState<T> } | null>(null)
  const loadRef = useRef(load)
  useEffect(() => {
    loadRef.current = load
  })

  useEffect(() => {
    const controller = new AbortController()
    const forKey = key
    loadRef.current(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setSettled({ key: forKey, state: { status: 'success', data } })
      },
      (error: unknown) => {
        if (!controller.signal.aborted && !isAbortError(error)) setSettled({ key: forKey, state: { status: 'error', error } })
      },
    )
    return () => controller.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, key)

  const reload = useCallback(() => setNonce((n) => n + 1), [])
  const state: AsyncState<T> = settled && sameDeps(settled.key, key) ? settled.state : { status: 'loading' }
  return { ...state, reload }
}
