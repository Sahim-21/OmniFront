import { test, beforeEach } from 'node:test'
import assert from 'node:assert/strict'
import { request, streamRequest, upload, ApiError, getToken, setToken, API_URL, UNAUTHORIZED_EVENT } from './client.js'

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

function respondStream(chunks) {
  const encoder = new TextEncoder()
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init })
    let i = 0
    return {
      ok: true,
      status: 200,
      body: { getReader: () => ({ read: async () => (i < chunks.length ? { value: encoder.encode(chunks[i++]), done: false } : { done: true }) }) },
    }
  }
}

test('streamRequest delivers events even when chunks split them', async () => {
  respondStream([
    'event: meta\ndata: {"chatId":"c1"}\n\nevent: tok',
    'en\ndata: {"text":"Hel"}\r\n\r\nevent: token\ndata: {"text":"lo"}\n\n',
    'event: done\ndata: {"message":{"status":"answered"}}\n\n',
  ])
  const seen = []
  await streamRequest('/chat', { body: { message: 'hi' }, onEvent: (name, data) => seen.push([name, data]) })
  assert.deepEqual(seen, [
    ['meta', { chatId: 'c1' }],
    ['token', { text: 'Hel' }],
    ['token', { text: 'lo' }],
    ['done', { message: { status: 'answered' } }],
  ])
  assert.equal(calls[0].init.method, 'POST')
})

test('streamRequest throws the backend error before the stream starts', async () => {
  respond(409, { error: 'Another answer is still being written. Please wait for it to finish.' })
  await assert.rejects(
    streamRequest('/chat', { body: {}, onEvent: () => assert.fail('no events expected') }),
    { status: 409, message: /still being written/ }
  )
})

// XMLHttpRequest stand-in: replies with `status`/`body` after reporting upload progress.
function fakeXhr(status, body) {
  const sent = {}
  globalThis.FormData = class { append(k, v) { this[k] = v } }
  globalThis.XMLHttpRequest = class {
    constructor() { this.upload = {}; this.headers = {} }
    open(method, url) { Object.assign(sent, { method, url }) }
    setRequestHeader(k, v) { this.headers[k] = v; sent.headers = this.headers }
    abort() { this.onabort?.() }
    send(form) {
      sent.form = form
      this.upload.onprogress?.({ lengthComputable: true, loaded: 50, total: 100 })
      this.upload.onprogress?.({ lengthComputable: true, loaded: 100, total: 100 })
      this.status = status
      this.responseText = JSON.stringify(body)
      queueMicrotask(() => this.onload())
    }
  }
  return sent
}

test('upload sends the file with the token and reports progress', async () => {
  setToken('abc')
  const sent = fakeXhr(201, { document: { id: 'd1' } })
  const progress = []
  const data = await upload('/documents', 'FILE', { onProgress: (p) => progress.push(p) })
  assert.deepEqual(data, { document: { id: 'd1' } })
  assert.equal(sent.method, 'POST')
  assert.equal(sent.url, 'http://127.0.0.1:8000/documents')
  assert.equal(sent.headers.Authorization, 'Bearer abc')
  assert.equal(sent.form.file, 'FILE')
  assert.deepEqual(progress, [50, 100])
})

test('upload turns the backend error format into an ApiError', async () => {
  fakeXhr(413, { error: 'Files can be at most 25 MB.' })
  await assert.rejects(upload('/documents', 'FILE'), { status: 413, message: 'Files can be at most 25 MB.' })
})

test('works when localStorage is missing', async () => {
  delete globalThis.localStorage
  setToken('ignored')
  assert.equal(getToken(), null)
  respond(200, { ok: true })
  assert.deepEqual(await request('/health'), { ok: true })
})
