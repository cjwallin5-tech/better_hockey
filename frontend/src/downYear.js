// "Down this year": a skater scoring far below his own record. The player values pull a short sample toward that record on purpose
// (backend/analysis/backtest_prior_big_drop.py found no better weight for players who start far below it, at any age), so a veteran
// whose decline is real still ranks high. This flag lets you see the gap and judge for yourself.

export const DOWN_MIN_GAMES = 15   // a shorter sample is mostly luck
export const DOWN_RATIO = 0.6      // this season's points per game under this share of the record
export const DOWN_MIN_RECORD = 0.3 // a record below this many points a game makes a ratio meaningless

/**
 * row: a skater's season row ({ games_played, goals, assists }); prior: his record ({ goals, assists } per game, from /api/fantasy/priors).
 * Returns { now, record } in points per game when he is well below it, otherwise null.
 */
export function downYear(row, prior) {
  if (!row || !prior || (row.games_played ?? 0) < DOWN_MIN_GAMES) return null
  const record = (prior.goals ?? 0) + (prior.assists ?? 0)
  const now = ((row.goals ?? 0) + (row.assists ?? 0)) / row.games_played
  return record >= DOWN_MIN_RECORD && now < record * DOWN_RATIO ? { now, record } : null
}
