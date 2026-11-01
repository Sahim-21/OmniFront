// Auth calls to the backend. Passwords are hashed on the server only.
import { request, setToken, clearToken, getToken } from '../api/client.js'

// The old mock kept users and sessions in localStorage. Remove them for good.
try {
  globalThis.localStorage?.removeItem('omnifront.users')
  globalThis.localStorage?.removeItem('omnifront.session')
} catch {
  // Storage unavailable
}

async function startSession(path, email, password) {
  const session = await request(path, { method: 'POST', body: { email, password } })
  setToken(session.token)
  return session
}

export function signup(email, password) {
  return startSession('/auth/signup', email, password)
}

export function login(email, password) {
  return startSession('/auth/login', email, password)
}

// Returns { token, user } when the saved session is still valid, otherwise null.
export async function getSession() {
  const token = getToken()
  if (!token) return null
  try {
    const { user } = await request('/auth/me')
    return { token, user }
  } catch (err) {
    if (err.status === 401) return null
    throw err
  }
}

// Revokes the session on the server; the local token is cleared even if that fails.
export async function logout() {
  try {
    if (getToken()) await request('/auth/logout', { method: 'POST' })
  } catch {
    // Server unreachable or session already gone: logging out locally is enough.
  } finally {
    clearToken()
  }
}
