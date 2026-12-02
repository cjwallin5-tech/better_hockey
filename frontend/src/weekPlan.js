// My week: the pieces of the weekly routine that need a little logic of their own. Plain functions so they can be tested;
// components/MyWeek.jsx draws them next to the lineup, matchup, pickup and trade tools it reuses.

/** A pickup has to beat the player it replaces by at least this much (in the league's value units) to be worth a roster move. */
export const MIN_GAIN = 1

/**
 * Add/drop moves: for each free player (best first) the weakest rostered player at the same position he beats by MIN_GAIN or more.
 * roster: [{ id, name, kind }]; values: Map id -> { value, group }; candidates: rows from waiverRows() (best first), each { id, name, group, value }.
 * A player is dropped at most once and added at most once. Returns [{ add, drop, gain }] best gain first, at most `limit`.
 */
export function addDrops({ roster, values, candidates, limit = 3 }) {
  const mine = roster
    .map((p) => ({ ...p, v: values.get(p.id) }))
    .filter((p) => p.v)
    .sort((a, b) => a.v.value - b.v.value)                      // weakest first
  const used = new Set()
  const moves = []
  for (const c of candidates) {
    const drop = mine.find((p) => p.v.group === c.group && !used.has(p.id))
    if (!drop) continue
    const gain = c.value - drop.v.value
    if (gain < MIN_GAIN || c.value <= 0) continue
    used.add(drop.id)
    moves.push({ add: c, drop: { id: drop.id, name: drop.name, kind: drop.kind, value: drop.v.value, group: drop.v.group }, gain })
  }
  return moves.sort((a, b) => b.gain - a.gain).slice(0, limit)
}

/**
 * Starting slots your roster can't fill: your league's slots by position (C, L, R, D, G) against the players you hold at each.
 * Returns { open: { C: 1, ... } (only positions with a gap), total, held }.
 */
export function rosterGaps({ roster, values, slots }) {
  const held = {}
  for (const p of roster) {
    const g = values.get(p.id)?.group
    if (g) held[g] = (held[g] ?? 0) + 1
  }
  const open = {}
  let total = 0
  for (const [g, want] of Object.entries(slots)) {
    const gap = Math.max(0, (want ?? 0) - (held[g] ?? 0))
    if (gap > 0) { open[g] = gap; total += gap }
  }
  return { open, total, held }
}

/** The best free player for each open slot: candidates (best first, each { id, group, value }) taken in order, up to the gap at each position and `limit` in all (the best three by default). Players at or below the baseline are never suggested. */
export function fillGaps({ open, candidates, limit = 3 }) {
  const left = { ...open }
  const out = []
  for (const c of candidates) {
    if (c.value <= 0) continue                              // at or below the baseline: not a suggestion, even for an empty slot
    if ((left[c.group] ?? 0) > 0) { left[c.group] -= 1; out.push(c) }
    if (out.length >= limit) break
  }
  return out
}

/**
 * Free players whose role has just grown (a power-play promotion or more even-strength ice time), biggest move first. rows come from
 * waiverRows() sorted by role. Only players above the baseline are listed, healthy ones only, and nobody in `exclude`
 * (players already suggested elsewhere). A role change is a lead, not a forecast: recent scoring did not predict the rest of a season in
 * backend/analysis/backtest_recent_form.py, and role moves cannot be backtested on the points-only history, so this is shown as its own list
 * and does not reorder the value-based suggestions.
 */
export function rising({ rows, exclude = new Set(), limit = 3 }) {
  return rows.filter((r) => r.roleSize > 0 && r.value > 0 && !r.hurt && !exclude.has(r.id)).slice(0, limit)
}

/**
 * Where you stand in the weekly routine, in order: the steps with a status each, so the page can say what is left to do.
 * Inputs are plain counts: alerts (roster players missing from their team's lineup), benchToday (players with a game today you would sit),
 * hasOpponent, chance (win chance 0..1 or null), gaps (open starting slots), moves (number of worthwhile pickups), idea (a sell-high swap exists).
 */
export function routine({ alerts, gaps = 0, benchToday, hasOpponent, chance, moves, idea }) {
  return [
    { id: 'roster', title: 'Check your roster', done: alerts === 0 && gaps === 0,
      note: gaps > 0 ? `${gaps} open starting ${gaps === 1 ? 'slot' : 'slots'}` : alerts === 0 ? 'Roster is full and healthy' : `${alerts} to check` },
    { id: 'lineup', title: 'Set your lineup', done: null, note: benchToday > 0 ? `${benchToday} on the bench today` : 'Nobody to sit today' },
    { id: 'matchup', title: 'Size up your matchup', done: hasOpponent, note: !hasOpponent ? 'Pick an opponent' : chance == null ? 'Working it out' : `${Math.round(chance * 100)}% to win` },
    { id: 'pickups', title: 'Look at pickups', done: moves === 0, note: moves === 0 ? 'No upgrades on the wire' : `${moves} worth making` },
    { id: 'trades', title: 'Consider a trade', done: !idea, note: idea ? 'A swap is worth a look' : 'Nothing pressing' },
  ]
}
