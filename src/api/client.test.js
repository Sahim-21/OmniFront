import { test, beforeEach } from 'node:test'
import assert from 'node:assert/strict'
import { request, ApiError, getToken, setToken, API_URL, UNAUTHORIZED_EVENT } from './client.js'

// Minimal browser stand-ins for Node: window events and localStorage.
const events = new EventTarget()
globalThis.addEventListener = events.addEventListener.bind(events)
globalThis.removeEventListener = events.removeEventListener.bind(events)
globalThis.dispatchEvent = events.dispatchEvent.bind(events)

function memoryStorage() {
  const data = new Map()
  return {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
    removeItem: (k) => data.delete(k),
  }
}

let calls
function respond(status, body) {
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init })
    return {
      ok: status >= 200 && status < 300,
      status,
      json: async () => {
        if (body === undefined) throw new SyntaxError('no body')
        return body
      },
    }
  }
}

beforeEach(() => {
  calls = []
  globalThis.localStorage = memoryStorage()
})

test('defaults to the local backend', () => {
  assert.equal(API_URL, 'http://127.0.0.1:8000')
})

test('sends JSON and returns the parsed body', async () => {
  respond(200, { ok: true })
  const data = await request('/auth/login', { method: 'POST', body: { email: 'a@b.co' } })
  assert.deepEqual(data, { ok: true })
  assert.equal(calls[0].url, 'http://127.0.0.1:8000/auth/login')
  assert.equal(calls[0].init.method, 'POST')
  assert.equal(calls[0].init.headers['Content-Type'], 'application/json')
  assert.equal(calls[0].init.body, '{"email":"a@b.co"}')
  assert.equal(calls[0].init.headers.Authorization, undefined)
})

test('attaches the saved bearer token', async () => {
  setToken('abc')
  respond(200, {})
  await request('/auth/me')
  assert.equal(calls[0].init.headers.Authorization, 'Bearer abc')
  assert.equal(calls[0].init.body, undefined)
})

test('turns the backend error format into an ApiError', async () => {
  respond(409, { error: 'An account with this email already exists.' })
  await assert.rejects(request('/auth/signup', { method: 'POST', body: {} }), (err) => {
    assert.ok(err instanceof ApiError)
    assert.equal(err.status, 409)
    assert.equal(err.message, 'An account with this email already exists.')
    return true
  })
})

test('uses a generic message when the body has no error field', async () => {
  respond(500, undefined)
  await assert.rejects(request('/x'), { message: 'Something went wrong. Please try again.', status: 500 })
})

test('reports an unreachable server with a clear message', async () => {
  globalThis.fetch = async () => {
    throw new TypeError('Failed to fetch')
  }
  await assert.rejects(request('/auth/me'), { status: 0, message: /Can't reach the OmniFront backend/ })
})

test('a 401 with a token clears it and signals logout', async () => {
  setToken('stale')
  let signalled = 0
  const onUnauthorized = () => { signalled += 1 }
  globalThis.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
  respond(401, { error: 'Your session has expired. Please log in again.' })
  await assert.rejects(request('/auth/me'), { status: 401 })
  globalThis.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
  assert.equal(getToken(), null)
  assert.equal(signalled, 1)
})

test('a 401 without a token (wrong password) does not signal logout', async () => {
  let signalled = 0
  const onUnauthorized = () => { signalled += 1 }
  globalThis.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
  respond(401, { error: 'Invalid email or password.' })
  await assert.rejects(request('/auth/login', { method: 'POST', body: {} }), { message: 'Invalid email or password.' })
  globalThis.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
  assert.equal(signalled, 0)
})

test('works when localStorage is missing', async () => {
  delete globalThis.localStorage
  setToken('ignored')
  assert.equal(getToken(), null)
  respond(200, { ok: true })
  assert.deepEqual(await request('/health'), { ok: true })
})
