import { test } from 'node:test'
import assert from 'node:assert/strict'
import { copyTextFor, pageLabel } from './copyText.js'

test('a question is copied as typed, without surrounding spaces', () => {
  assert.equal(copyTextFor({ sender: 'user', text: '  Which papers use YOLO?  ' }), 'Which papers use YOLO?')
})

test('an answer is copied with its sources so [E#] markers still make sense', () => {
  const msg = {
    sender: 'ai',
    text: 'HeartGuard combines SVM and XGBoost [E1].',
    sources: [
      { id: 'E1', title: 'HeartGuard', page_start: 3, page_end: 4 },
      { id: 'E2', title: null, citation: 'Some paper (2025)', page_start: 7, page_end: 7 },
    ],
  }
  assert.equal(
    copyTextFor(msg),
    'HeartGuard combines SVM and XGBoost [E1].\n\nSources:\n[E1] HeartGuard · pp. 3–4\n[E2] Some paper (2025) · p. 7',
  )
})

test('an answer without sources is copied as plain text', () => {
  const msg = { sender: 'ai', text: 'The indexed, approved papers do not contain enough evidence.', sources: [] }
  assert.equal(copyTextFor(msg), 'The indexed, approved papers do not contain enough evidence.')
})

test('page labels', () => {
  assert.equal(pageLabel({ page_start: null }), 'page unknown')
  assert.equal(pageLabel({ page_start: 5, page_end: 5 }), 'p. 5')
  assert.equal(pageLabel({ page_start: 5, page_end: null }), 'p. 5')
  assert.equal(pageLabel({ page_start: 5, page_end: 6 }), 'pp. 5–6')
})
