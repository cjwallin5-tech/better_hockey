import assert from 'node:assert/strict'
import { test } from 'node:test'
import { addDrops, fillGaps, rising, rosterGaps, routine } from './weekPlan.js'

const values = new Map([
  [1, { value: 10, group: 'C' }], [2, { value: 2, group: 'C' }], [3, { value: 5, group: 'D' }], [4, { value: 0.5, group: 'D' }],
])
const roster = [{ id: 1, name: 'A', kind: 'skater' }, { id: 2, name: 'B', kind: 'skater' }, { id: 3, name: 'C', kind: 'skater' }, { id: 4, name: 'D', kind: 'skater' }]

test('addDrops pairs a free player with the weakest rostered player at his position', () => {
  const candidates = [{ id: 9, name: 'X', group: 'C', value: 6 }, { id: 8, name: 'Y', group: 'D', value: 3 }]
  const moves = addDrops({ roster, values, candidates })
  assert.deepEqual(moves.map((m) => [m.add.id, m.drop.id, m.gain]), [[9, 2, 4], [8, 4, 2.5]])
})

test('addDrops skips small upgrades and never drops a player twice', () => {
  const candidates = [{ id: 9, name: 'X', group: 'C', value: 2.5 }, { id: 7, name: 'Z', group: 'D', value: 4 }, { id: 6, name: 'W', group: 'D', value: 3.9 }]
  const moves = addDrops({ roster, values, candidates })
  assert.deepEqual(moves.map((m) => [m.add.id, m.drop.id]), [[7, 4]])   // 9 is too small a gain; 6 would have to drop D 3 (worth 5), a downgrade
})

test('addDrops finds nothing when the roster has nobody at the position', () => {
  assert.deepEqual(addDrops({ roster, values, candidates: [{ id: 9, name: 'X', group: 'G', value: 9 }] }), [])
})

test('routine reports each step', () => {
  const r = routine({ alerts: 2, benchToday: 1, hasOpponent: true, chance: 0.62, moves: 0, idea: true })
  assert.equal(r.length, 5)
  assert.equal(r[0].done, false)
  assert.equal(r[2].note, '62% to win')
  assert.equal(r[3].done, true)
  assert.equal(r[4].done, false)
})

const GV = new Map([[1, { group: 'C' }], [2, { group: 'L' }]])

test('rosterGaps counts the starting slots nobody fills', () => {
  const g = rosterGaps({ roster: [{ id: 1 }, { id: 2 }], values: GV, slots: { C: 2, L: 2, R: 2, D: 4, G: 2 } })
  assert.deepEqual(g.open, { C: 1, L: 1, R: 2, D: 4, G: 2 })
  assert.equal(g.total, 10)
  assert.deepEqual(rosterGaps({ roster: [], values: GV, slots: { C: 1 } }).open, { C: 1 })
  assert.equal(rosterGaps({ roster: [{ id: 1 }], values: GV, slots: { C: 1 } }).total, 0)
})

test('fillGaps takes the best free player for each open slot and no more', () => {
  const candidates = [{ id: 1, group: 'D', value: 9 }, { id: 2, group: 'D', value: 8 }, { id: 3, group: 'C', value: 7 }, { id: 4, group: 'D', value: 6 }]
  assert.deepEqual(fillGaps({ open: { D: 2, C: 1 }, candidates }).map((c) => c.id), [1, 2, 3])
  const many = Array.from({ length: 8 }, (_, i) => ({ id: i + 1, group: 'D', value: 9 - i }))
  assert.deepEqual(fillGaps({ open: { D: 6 }, candidates: many }).map((c) => c.id), [1, 2, 3])   // top three only
  assert.equal(fillGaps({ open: { D: 6 }, candidates: many, limit: 5 }).length, 5)
})

test('routine marks the roster step undone while starting slots are open', () => {
  const r = routine({ alerts: 0, gaps: 3, benchToday: 0, hasOpponent: false, chance: null, moves: 0, idea: false })
  assert.equal(r[0].done, false)
  assert.equal(r[0].note, '3 open starting slots')
})

test('players at or below replacement level are never suggested', () => {
  const poor = [{ id: 1, group: 'L', value: -19 }, { id: 2, group: 'L', value: 0 }, { id: 3, group: 'L', value: 4 }]
  assert.deepEqual(fillGaps({ open: { L: 2 }, candidates: poor }).map((c) => c.id), [3])
  assert.deepEqual(fillGaps({ open: { L: 2 }, candidates: poor.slice(0, 2) }), [])
  const vals = new Map([[10, { value: -30, group: 'L' }]])
  assert.deepEqual(addDrops({ roster: [{ id: 10, name: 'Z', kind: 'skater' }], values: vals, candidates: [{ id: 1, name: 'P', group: 'L', value: -19 }] }), [])   // better than the drop, still below a free pickup
})

test('rising lists healthy free players above replacement with a bigger role, skipping ones already suggested', () => {
  const rows = [
    { id: 1, roleSize: 9, value: 5, hurt: false }, { id: 2, roleSize: 8, value: -3, hurt: false }, { id: 3, roleSize: 7, value: 2, hurt: true },
    { id: 4, roleSize: 6, value: 1, hurt: false }, { id: 5, roleSize: 0, value: 9, hurt: false }, { id: 6, roleSize: 5, value: 1, hurt: false },
  ]
  assert.deepEqual(rising({ rows }).map((r) => r.id), [1, 4, 6])
  assert.deepEqual(rising({ rows, exclude: new Set([1]), limit: 2 }).map((r) => r.id), [4, 6])
})
