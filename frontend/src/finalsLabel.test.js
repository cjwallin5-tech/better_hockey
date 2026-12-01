import test from 'node:test'
import assert from 'node:assert/strict'
import { finalsLabel } from './finalsLabel.js'

const at = (y, m, d, h = 12) => new Date(y, m - 1, d, h, 0, 0)

test('yesterday is "Last night"', () => {
  assert.equal(finalsLabel('2026-11-30', at(2026, 12, 1), 'en-US'), 'Last night')
  assert.equal(finalsLabel('2026-11-30', at(2026, 12, 1, 0), 'en-US'), 'Last night')   // just after midnight
})

test('a day with games already finished today is "Today\'s finals", never "Last night"', () => {
  assert.equal(finalsLabel('2026-12-01', at(2026, 12, 1, 22), 'en-US'), "Today's finals")
})

test('an older game day is named by its weekday', () => {
  assert.equal(finalsLabel('2026-11-29', at(2026, 12, 1), 'en-US'), "Sunday's finals")
  assert.equal(finalsLabel('2026-04-18', at(2026, 12, 1), 'en-US'), "Saturday's finals")
})

test('yesterday works across a month and a year boundary', () => {
  assert.equal(finalsLabel('2026-12-31', at(2027, 1, 1), 'en-US'), 'Last night')
  assert.equal(finalsLabel('2026-02-28', at(2026, 3, 1), 'en-US'), 'Last night')
})
