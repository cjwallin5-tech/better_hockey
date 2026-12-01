import test from 'node:test'
import assert from 'node:assert/strict'
import { CLASH_DISTANCE, colorDistance, matchupColors, matchupVars, readableOn, teamColor, TEAMS } from './teamColors.js'

test('teams with colors that differ keep both of their own colors', () => {
  assert.deepEqual(matchupColors('FLA', 'NYI'), [teamColor('FLA'), teamColor('NYI')])
  assert.deepEqual(matchupColors('EDM', 'VGK'), [teamColor('EDM'), teamColor('VGK')])
})

test('two reds, two blues and two golds are told apart: the away side keeps its color, the home side goes neutral', () => {
  for (const [away, home] of [['CGY', 'DET'], ['TOR', 'TBL'], ['BOS', 'PIT'], ['NYI', 'NYR']]) {
    const [a, h] = matchupColors(away, home)
    assert.equal(a, teamColor(away))
    assert.notEqual(h, teamColor(home), `${away}-${home}`)
  }
})

test('every possible pairing, either way round, ends up with two colors that can be told apart', () => {
  assert.equal(TEAMS.length, 32)
  for (const away of TEAMS) {
    for (const home of TEAMS) {
      if (away === home) continue
      const [a, h] = matchupColors(away, home)
      assert.ok(colorDistance(a, h) >= CLASH_DISTANCE, `${away} at ${home}: ${a} vs ${h}`)
    }
  }
})

test('matchupVars names the variables the styles read', () => {
  assert.deepEqual(matchupVars('FLA', 'NYI'), { '--away': teamColor('FLA'), '--home': teamColor('NYI') })
})

test('readableOn picks white on dark colors and near-black on light ones', () => {
  assert.equal(readableOn('#0b1f3a'), '#ffffff')   // navy
  assert.equal(readableOn('#FFB81C'), '#10141a')   // Boston gold
  assert.equal(readableOn('#ffffff'), '#10141a')
  assert.equal(readableOn('#000000'), '#ffffff')
})

test('every team color gets a text color with at least 3:1 contrast on its badge', () => {
  const lum = (hex) => {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b
  }
  for (const t of TEAMS) {
    const bg = teamColor(t), fg = readableOn(bg)
    const ratio = (Math.max(lum(bg), lum(fg)) + 0.05) / (Math.min(lum(bg), lum(fg)) + 0.05)
    assert.ok(ratio >= 3, `${t}: ${fg} on ${bg} is ${ratio.toFixed(2)}:1`)
  }
})
