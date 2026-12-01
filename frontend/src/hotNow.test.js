import test from 'node:test'
import assert from 'node:assert/strict'
import { hotChips } from './hotNow.js'

const perf = (id, name, g, a, isHome = true) => ({ player_id: id, name, team: 'EDM', opponent: 'TOR', is_home: isHome, goals: g, assists: a, points: g + a })
const data = {
  performers: [perf(1, 'A One', 2, 1), perf(2, 'B Two', 1, 2, false), perf(3, 'C Three', 3, 0), perf(4, 'D Four', 1, 1)],
  goalie_nights: [{ player_id: 90, name: 'G Goalie', team: 'MIN', saves: 38, shots_against: 40, save_pct: 0.95 }],
  hot: [{ player_id: 1, name: 'A One', team: 'EDM', streak: 8 }, { player_id: 7, name: 'H Hot', team: 'CAR', streak: 6 }],
}

test('three top performers, the best goalie night and the hottest streak, in that order', () => {
  const chips = hotChips(data)
  assert.deepEqual(chips.map((c) => c.name), ['A One', 'B Two', 'C Three', 'G Goalie', 'H Hot'])
  assert.deepEqual(chips.map((c) => c.tag), ['Last night', 'Last night', 'Last night', 'Last night', 'On a streak'])
})

test('lines read like the tables: goals and assists with vs or @, saves with a save percentage, a streak in games', () => {
  const [a, b, , g, h] = hotChips(data)
  assert.equal(a.line, '2G 1A vs TOR')
  assert.equal(b.line, '1G 2A @ TOR')
  assert.equal(g.line, '38 saves, .950')
  assert.equal(h.line, '6 games with a point')
})

test('a hot skater already shown as a top performer is skipped for the next one', () => {
  const chips = hotChips(data)
  assert.equal(chips.filter((c) => c.playerId === 1).length, 1)
  assert.equal(chips.at(-1).playerId, 7)
})

test('links go to the player or goalie page', () => {
  const chips = hotChips(data)
  assert.equal(chips[0].to, '/player/1')
  assert.equal(chips[3].to, '/goalie/90')
})

test('missing pieces are skipped, and no data gives no chips', () => {
  assert.deepEqual(hotChips(null), [])
  assert.deepEqual(hotChips({}), [])
  assert.equal(hotChips({ performers: [perf(1, 'A One', 1, 0)] }).length, 1)
  assert.equal(hotChips({ hot: [{ player_id: 5, name: 'Z', team: 'BOS', streak: 0 }] }).length, 0)  // a streak of zero is not a streak
})
