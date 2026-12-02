import assert from 'node:assert/strict'
import { test } from 'node:test'
import { cleanPrefs, reconcilePrefs } from './prefs.js'

test('cleanPrefs keeps valid choices and marks and drops the rest', () => {
  assert.deepEqual(cleanPrefs(null), { past: 'default', taken: {} })
  assert.deepEqual(cleanPrefs({ past: 'less', taken: { personal: { 5: ' A ' }, 'league-3': { 7: 'B' } } }), { past: 'less', taken: { personal: { 5: 'A' }, 'league-3': { 7: 'B' } } })
  assert.deepEqual(cleanPrefs({ past: 'huge', taken: { bad: { 1: 'A' }, personal: { x: 'A', 2: '' } } }), { past: 'default', taken: {} })
})

test('the account wins when it has saved preferences', () => {
  const local = cleanPrefs({ past: 'more' })
  const r = reconcilePrefs({ saved: true, past: 'less', taken: { personal: { 1: 'A' } } }, local)
  assert.equal(r.prefs.past, 'less')
  assert.deepEqual(r.prefs.taken, { personal: { 1: 'A' } })
  assert.equal(r.upload, false)
})

test('an account with none takes this browser\'s, but only uploads when there is something', () => {
  const local = cleanPrefs({ taken: { personal: { 1: 'A' } } })
  assert.deepEqual(reconcilePrefs({ saved: false, past: 'default', taken: {} }, local), { prefs: local, upload: true })
  const empty = cleanPrefs(null)
  assert.equal(reconcilePrefs({ saved: false }, empty).upload, false)
})

test('an edit made before the account answered is kept and saved', () => {
  const local = cleanPrefs({ past: 'less' })
  assert.deepEqual(reconcilePrefs({ saved: true, past: 'more', taken: {} }, local, true), { prefs: local, upload: true })
})
