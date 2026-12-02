import assert from 'node:assert/strict'
import { test } from 'node:test'
import { withMarks } from './takenMarks.js'

test('no league and no marks means ownership is unknown', () => {
  assert.equal(withMarks(null, new Map()), null)
})

test('marks count as taken, with or without a league', () => {
  const only = withMarks(null, new Map([[7, 'A']]))
  assert.equal(only.has(7), true)
  const both = withMarks(new Map([[1, 'Team X']]), new Map([[7, 'A'], [1, 'B']]))
  assert.equal(both.get(1), 'Team X')                 // the league's answer wins
  assert.equal(both.get(7), 'taken (marked by you)')
})
