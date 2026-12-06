/**
 * Each meeting's access token, kept in this browser only (localStorage).
 *
 * The backend returns a token once, when a meeting is created, and stores
 * only its hash. Every later request for that meeting sends it in the
 * X-Session-Token header. History lists only the meetings whose tokens this
 * browser holds. Clearing site data removes access (the server's retention
 * purge still deletes finished meetings later).
 */

const KEY = 'meeting-translator:session-tokens:v1'

type TokenMap = Record<string, string>

function storage(): Storage | null {
  try {
    return typeof window !== 'undefined' ? window.localStorage : null
  } catch {
    return null // blocked (e.g. some private modes)
  }
}

function read(): TokenMap {
  const raw = storage()?.getItem(KEY)
  if (!raw) return {}
  try {
    const parsed: unknown = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {}
    return Object.fromEntries(Object.entries(parsed as Record<string, unknown>).filter((e): e is [string, string] => typeof e[1] === 'string'))
  } catch {
    return {}
  }
}

function write(map: TokenMap): void {
  try {
    storage()?.setItem(KEY, JSON.stringify(map))
  } catch {
    /* quota or blocked storage: the meeting still works until the page is closed */
  }
}

/** Kept in memory too, so a meeting works even if localStorage is blocked. */
const memory: TokenMap = {}

export const sessionTokens = {
  get(sessionId: string): string | null {
    return memory[sessionId] ?? read()[sessionId] ?? null
  },
  set(sessionId: string, token: string): void {
    memory[sessionId] = token
    write({ ...read(), [sessionId]: token })
  },
  remove(sessionId: string): void {
    delete memory[sessionId]
    const map = read()
    delete map[sessionId]
    write(map)
  },
  all(): Array<{ session_id: string; session_token: string }> {
    return Object.entries({ ...read(), ...memory }).map(([session_id, session_token]) => ({ session_id, session_token }))
  },
  /**
   * Forget tokens the server no longer accepts (deleted or purged meetings):
   * those that were `asked` about but not `found`. Tokens added meanwhile stay.
   */
  forgetMissing(asked: Iterable<string>, found: Iterable<string>): void {
    const keep = new Set(found)
    const gone = [...asked].filter((id) => !keep.has(id))
    if (gone.length === 0) return
    const map = read()
    for (const id of gone) {
      delete map[id]
      delete memory[id]
    }
    write(map)
  },
}
