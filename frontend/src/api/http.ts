/** Error thrown for every failed backend call, so the UI can show one kind of message. */
export class ApiError extends Error {
  readonly status: number | null
  readonly code: string | null
  readonly kind: 'network' | 'http' | 'invalid-response' | 'aborted'

  constructor(
    message: string,
    opts: { status?: number | null; code?: string | null; kind: ApiError['kind'] },
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = opts.status ?? null
    this.code = opts.code ?? null
    this.kind = opts.kind
  }

  /** True when the endpoint itself does not exist on the backend. */
  get isNotImplemented(): boolean {
    return this.kind === 'http' && (this.status === 404 || this.status === 405) && !this.code
  }
}

export function isAbortError(err: unknown): boolean {
  return (
    (err instanceof ApiError && err.kind === 'aborted') ||
    (err instanceof DOMException && err.name === 'AbortError')
  )
}

/** Pull `error_code` and a message out of FastAPI-style error bodies. */
export function readErrorBody(body: unknown): { code: string | null; message: string | null } {
  if (!body || typeof body !== 'object') return { code: null, message: null }
  const b = body as Record<string, unknown>
  const detail = b.detail
  let code = typeof b.error_code === 'string' ? b.error_code : null
  let message = typeof b.message === 'string' ? b.message : null
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    const d = detail as Record<string, unknown>
    if (!code && typeof d.error_code === 'string') code = d.error_code
    if (!message && typeof d.message === 'string') message = d.message
  } else if (typeof detail === 'string' && !message) {
    message = detail
  }
  return { code, message }
}

export interface RequestOptions {
  method?: string
  body?: BodyInit
  json?: unknown
  signal?: AbortSignal
  timeoutMs?: number
  headers?: Record<string, string>
  /** 'blob' for binary answers (the PDF report); errors are still read as JSON. */
  responseType?: 'json' | 'blob'
}

/** Like request(), for a binary answer (the PDF report). Errors are still JSON. */
export async function requestBlob(baseUrl: string, path: string, opts: RequestOptions = {}): Promise<Blob> {
  return request<Blob>(baseUrl, path, { ...opts, responseType: 'blob' })
}

export async function request<T>(baseUrl: string, path: string, opts: RequestOptions = {}): Promise<T> {
  const controller = new AbortController()
  const onAbort = () => controller.abort()
  opts.signal?.addEventListener('abort', onAbort)
  if (opts.signal?.aborted) controller.abort()
  let timedOut = false
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, opts.timeoutMs ?? 30_000)

  const headers: Record<string, string> = { Accept: 'application/json', ...opts.headers }
  let body = opts.body
  if (opts.json !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(opts.json)
  }

  let res: Response
  try {
    res = await fetch(`${baseUrl}${path}`, {
      method: opts.method ?? 'GET',
      headers,
      body,
      signal: controller.signal,
    })
  } catch {
    if (controller.signal.aborted && !timedOut) {
      throw new ApiError('Request was cancelled.', { kind: 'aborted' })
    }
    throw new ApiError(
      timedOut
        ? 'The server took too long to respond.'
        : 'Could not reach the backend. Check that it is running and that CORS allows this page.',
      { kind: 'network', code: timedOut ? 'TIMEOUT' : null },
    )
  } finally {
    clearTimeout(timer)
    opts.signal?.removeEventListener('abort', onAbort)
  }

  if (opts.responseType === 'blob' && res.ok) return (await res.blob()) as T
  const text = await res.text().catch(() => '')
  let data: unknown = null
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      if (res.ok) {
        throw new ApiError('The server returned a response that is not JSON.', {
          kind: 'invalid-response',
          status: res.status,
        })
      }
    }
  }

  if (!res.ok) {
    const { code, message } = readErrorBody(data)
    throw new ApiError(message ?? `Request failed with status ${res.status}.`, {
      kind: 'http',
      status: res.status,
      code,
    })
  }
  return data as T
}
