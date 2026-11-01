// The one place that talks to the OmniFront backend: base URL, bearer token,
// JSON, the { error } format and 401 handling all live here.

const TOKEN_KEY = 'omnifront.token'
export const UNAUTHORIZED_EVENT = 'omnifront:unauthorized'

// Vite injects import.meta.env in the app; plain Node (tests) has no env object.
export const API_URL = (import.meta.env?.VITE_API_URL ?? 'http://127.0.0.1:8000').replace(/\/+$/, '')

const NETWORK_ERROR = "Can't reach the OmniFront backend. Make sure it is running and try again."
const GENERIC_ERROR = 'Something went wrong. Please try again.'

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

// localStorage can be missing (tests) or blocked (private mode); never let that crash the app.
export function getToken() {
  try {
    return globalThis.localStorage?.getItem(TOKEN_KEY) ?? null
  } catch {
    return null
  }
}

export function setToken(token) {
  try {
    globalThis.localStorage?.setItem(TOKEN_KEY, token)
  } catch {
    // Storage unavailable: the session lasts until the page reloads.
  }
}

export function clearToken() {
  try {
    globalThis.localStorage?.removeItem(TOKEN_KEY)
  } catch {
    // Nothing to clear
  }
}

/**
 * Calls the backend and returns the parsed JSON body.
 * Throws ApiError with a user-safe message on any failure.
 * A 401 on a request that carried a token means the session is gone:
 * the token is cleared and UNAUTHORIZED_EVENT is dispatched so the app logs out.
 */
export async function request(path, { method = 'GET', body, signal } = {}) {
  const token = getToken()
  const headers = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`

  let res
  try {
    res = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    })
  } catch (err) {
    if (err?.name === 'AbortError') throw err
    throw new ApiError(NETWORK_ERROR, 0)
  }

  let data = null
  try {
    data = await res.json()
  } catch {
    // Empty or non-JSON body
  }

  if (!res.ok) {
    if (res.status === 401 && token) {
      clearToken()
      globalThis.dispatchEvent?.(new Event(UNAUTHORIZED_EVENT))
    }
    const message = typeof data?.error === 'string' && data.error ? data.error : GENERIC_ERROR
    throw new ApiError(message, res.status)
  }
  return data
}
