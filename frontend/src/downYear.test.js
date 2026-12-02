import assert from 'node:assert/strict'
import { test } from 'node:test'
import { downYear } from './downYear.js'

const prior = { goals: 0.486, assists: 0.409 }

test('flags a skater far below his record', () => {
  const d = downYear({ games_played: 25, goals: 1, assists: 6 }, prior)
  assert.ok(d)
  assert.equal(d.now.toFixed(2), '0.28')
  assert.equal(d.record.toFixed(2), '0.90')
})

test('leaves alone a normal season, a short sample, no record and a low record', () => {
  assert.equal(downYear({ games_played: 25, goals: 10, assists: 12 }, prior), null)       // 0.88 a game
  assert.equal(downYear({ games_played: 10, goals: 0, assists: 1 }, prior), null)         // too few games
  assert.equal(downYear({ games_played: 25, goals: 1, assists: 6 }, undefined), null)     // no record
  assert.equal(downYear({ games_played: 25, goals: 0, assists: 0 }, { goals: 0.1, assists: 0.1 }), null)   // record under 0.3
})
