// The one place that talks to the OmniRAG backend: base URL, bearer token,
// JSON, the { error } format and 401 handling all live here.

const TOKEN_KEY = 'omnifront.token'
export const UNAUTHORIZED_EVENT = 'omnifront:unauthorized'

// Where the API lives. VITE_API_URL wins if set. A production build is served by the backend
// itself (the installed app), so it calls the address it was loaded from (''); the dev server
// and plain Node (tests, which have no import.meta.env) use the local backend on port 8000.
export const API_URL = (
  import.meta.env?.VITE_API_URL ?? (import.meta.env?.PROD ? '' : 'http://127.0.0.1:8000')
).replace(/\/+$/, '')

const NETWORK_ERROR = "Can't reach the OmniRAG backend. Make sure it is running and try again."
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

async function send(path, { method, body, signal }) {
  const token = getToken()
  const headers = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`
  try {
    const res = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    })
    return { res, token }
  } catch (err) {
    if (err?.name === 'AbortError') throw err
    throw new ApiError(NETWORK_ERROR, 0)
  }
}

async function readJson(res) {
  try {
    return await res.json()
  } catch {
    return null // Empty or non-JSON body
  }
}

// A 401 on a request that carried a token means the session is gone:
// clear the token and tell the app to log out.
function failure(res, token, data) {
  if (res.status === 401 && token) {
    clearToken()
    globalThis.dispatchEvent?.(new Event(UNAUTHORIZED_EVENT))
  }
  const message = typeof data?.error === 'string' && data.error ? data.error : GENERIC_ERROR
  return new ApiError(message, res.status)
}

/**
 * Calls the backend and returns the parsed JSON body.
 * Throws ApiError with a user-safe message on any failure.
 */
export async function request(path, { method = 'GET', body, signal } = {}) {
  const { res, token } = await send(path, { method, body, signal })
  const data = await readJson(res)
  if (!res.ok) throw failure(res, token, data)
  return data
}

/**
 * Uploads one file as multipart form data and returns the parsed JSON body.
 * onProgress(0..100) follows the upload itself. Errors match request().
 */
export function upload(path, file, { onProgress, signal } = {}) {
  return new Promise((resolve, reject) => {
    const token = getToken()
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${API_URL}${path}`)
    if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`)
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress?.(Math.round((e.loaded / e.total) * 100))
    }
    xhr.onload = () => {
      let data = null
      try {
        data = JSON.parse(xhr.responseText)
      } catch {
        // Empty or non-JSON body
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data)
      else reject(failure({ status: xhr.status }, token, data))
    }
    xhr.onerror = () => reject(new ApiError(NETWORK_ERROR, 0))
    xhr.onabort = () => reject(Object.assign(new Error('Upload cancelled'), { name: 'AbortError' }))
    signal?.addEventListener('abort', () => xhr.abort(), { once: true })
    const form = new FormData()
    form.append('file', file)
    xhr.send(form)
  })
}

/**
 * POSTs to a Server-Sent Events endpoint and calls onEvent(name, data) for each event
 * as it arrives. Resolves when the stream ends. Errors before the stream starts
 * (validation, 401, 409...) throw ApiError exactly like request().
 */
export async function streamRequest(path, { body, signal, onEvent }) {
  const { res, token } = await send(path, { method: 'POST', body, signal })
  if (!res.ok) throw failure(res, token, await readJson(res))

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  const emit = (block) => {
    let name = 'message'
    const data = []
    for (const line of block.split('\n')) {
      if (line.startsWith('event:')) name = line.slice(6).trim()
      else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
    }
    if (data.length) onEvent(name, JSON.parse(data.join('\n')))
  }
  try {
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')
      let end
      while ((end = buffer.indexOf('\n\n')) !== -1) {
        emit(buffer.slice(0, end))
        buffer = buffer.slice(end + 2)
      }
    }
  } catch (err) {
    if (err?.name === 'AbortError') throw err
    throw new ApiError('The connection to the backend dropped while the answer was being written.', 0)
  }
  if (buffer.trim()) emit(buffer)
}
