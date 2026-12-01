import test from 'node:test'
import assert from 'node:assert/strict'
import { ordinal, placeLabel, placesFor, rankChanges, shownMove, standingsMove } from './rank.js'

const rows = (...goals) => goals.map((goals, i) => ({ id: i, goals }))

test('ordinals handle the teens', () => {
  assert.deepEqual([1, 2, 3, 4, 11, 12, 13, 21, 22, 103].map(ordinal), ['1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '22nd', '103rd'])
})

test('a shared rank shows T- in front', () => {
  assert.equal(placeLabel({ rank: 5, tied: true }), 'T-5th')
  assert.equal(placeLabel({ rank: 5, tied: false }), '5th')
})

test('players level on a value all share the first place and are all tied; the next player skips the places used', () => {
  const p = placesFor(rows(11, 11, 11, 9, 8, 8, 5), 'goals')
  assert.deepEqual(p.map((x) => x.rank), [1, 1, 1, 4, 5, 5, 7])
  assert.deepEqual(p.map((x) => x.tied), [true, true, true, false, true, true, false])
})

test('an ascending sort ties the same way', () => {
  const p = placesFor(rows(1, 2, 2, 3), 'goals')
  assert.deepEqual(p.map((x) => [x.rank, x.tied]), [[1, false], [2, true], [2, true], [4, false]])
})

test('missing values and text columns are never tied', () => {
  assert.deepEqual(placesFor([{ n: null }, { n: null }], 'n'), [{ rank: 1, tied: false }, { rank: 2, tied: false }])
  assert.deepEqual(placesFor([{ name: 'A' }, { name: 'A' }], 'name'), [{ rank: 1, tied: false }, { rank: 2, tied: false }])
})

test('values that differ by rounding noise are the same value', () => {
  assert.equal(placesFor(rows(0.1 + 0.2, 0.3), 'goals')[0].tied, true)
})

test('an empty or one-row list is fine', () => {
  assert.deepEqual(placesFor([], 'goals'), [])
  assert.deepEqual(placesFor(rows(4), 'goals'), [{ rank: 1, tied: false }])
})


test('rankChanges: positive means up the table, negative down, zero unchanged', () => {
  // now sorted by points: a 10, b 9, c 8; before: c 8, a 7, b 6 -> a was 2nd and is 1st, b was 3rd and is 2nd, c was 1st and is 3rd
  const rows = [{ points: 10, prev: 7 }, { points: 9, prev: 6 }, { points: 8, prev: 8 }]
  assert.deepEqual(rankChanges(rows, 'points', 'prev'), [1, 1, -2])
  assert.deepEqual(rankChanges([{ points: 5, prev: 5 }, { points: 4, prev: 4 }], 'points', 'prev'), [0, 0])
})

test('rankChanges: tied places are shared on both sides', () => {
  // before: a and b tied for 1st; now a leads alone, b second
  const rows = [{ points: 11, prev: 10 }, { points: 10, prev: 10 }, { points: 5, prev: 4 }]
  assert.deepEqual(rankChanges(rows, 'points', 'prev'), [0, -1, 0])
})

test('rankChanges: a list with any missing previous value shows no moves at all, rather than false ones', () => {
  const rows = [{ points: 10, prev: null }, { points: 9, prev: 9 }, { points: 8, prev: 8 }]
  assert.deepEqual(rankChanges(rows, 'points', 'prev'), [null, null, null])
  assert.deepEqual(rankChanges([{ points: 3 }, { points: 2 }], 'points', 'prev'), [null, null])
  assert.deepEqual(rankChanges([], 'points', 'prev'), [])
})

test('shownMove: scorers and real moves show, a passive one-place drop and the far end of the list do not', () => {
  assert.equal(shownMove(3, 10, false), 3)    // moved up
  assert.equal(shownMove(-1, 10, true), -1)   // scored and still lost a place: worth showing
  assert.equal(shownMove(-1, 10, false), 0)   // only got passed
  assert.equal(shownMove(-2, 10, false), -2)  // passed twice
  assert.equal(shownMove(5, 101, true), 0)    // past the limit
  assert.equal(shownMove(5, 100, true), 5)
  assert.equal(shownMove(0, 3, true), 0)
  assert.equal(shownMove(null, 3, true), 0)
})

test('standingsMove: places gained are positive, and a missing or zero place gives nothing', () => {
  assert.equal(standingsMove(5, 3), 2)     // 5th to 3rd
  assert.equal(standingsMove(3, 4), -1)
  assert.equal(standingsMove(4, 4), 0)
  assert.equal(standingsMove(null, 3), 0)  // no previous standings
  assert.equal(standingsMove(0, 1), 0)     // was a top-three team, now first wild card: no place before in this list
  assert.equal(standingsMove(2, 0), 0)
})
