import test from 'node:test'
import assert from 'node:assert/strict'
import { formTone } from './trend.js'

test('a big jump over the season pace is hot, a big drop is cold', () => {
  assert.equal(formTone(120, 90), 'pos')
  assert.equal(formTone(60, 90), 'neg')
})

test('small moves are not flagged', () => {
  assert.equal(formTone(95, 90), '')       // under 8 points
  assert.equal(formTone(24, 20), '')       // 20% but only 4 points
  assert.equal(formTone(100, 90), '')      // 10 points but only 11%
})

test('missing or zero season pace gives no tone', () => {
  assert.equal(formTone(null, 90), '')
  assert.equal(formTone(50, null), '')
  assert.equal(formTone(50, 0), '')
})

test('thresholds are inclusive at both limits', () => {
  assert.equal(formTone(120, 100), 'pos')  // exactly 20 points and 20%
  assert.equal(formTone(80, 100), 'neg')
})
