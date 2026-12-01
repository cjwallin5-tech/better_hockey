import { fmtSv } from './format.js'

/**
 * The chips for the home page's Hot right now band, from the /api/home data: the top performers of the last game day, the best goalie
 * night, and the hottest skater on a point streak (skipping anyone already shown). Each chip: { key, kind, playerId, name, team, tag, line, to }.
 */
export function hotChips(data, { performers = 3 } = {}) {
  if (!data) return []
  const chips = []
  const seen = new Set()

  for (const p of (data.performers ?? []).slice(0, performers)) {
    if (seen.has(p.player_id)) continue
    seen.add(p.player_id)
    chips.push({
      key: `perf-${p.player_id}`, kind: 'skater', playerId: p.player_id, name: p.name, team: p.team, tag: 'Last night',
      line: `${p.goals}G ${p.assists}A ${p.is_home ? 'vs' : '@'} ${p.opponent}`, to: `/player/${p.player_id}`,
    })
  }

  const g = data.goalie_nights?.[0]
  if (g) {
    chips.push({
      key: `goalie-${g.player_id}`, kind: 'goalie', playerId: g.player_id, name: g.name, team: g.team, tag: 'Last night',
      line: `${g.saves} saves, ${fmtSv(g.save_pct)}`, to: `/goalie/${g.player_id}`,
    })
  }

  const streak = (data.hot ?? []).find((p) => !seen.has(p.player_id) && p.streak > 0)
  if (streak) {
    chips.push({
      key: `streak-${streak.player_id}`, kind: 'skater', playerId: streak.player_id, name: streak.name, team: streak.team, tag: 'On a streak',
      line: `${streak.streak} ${streak.streak === 1 ? 'game' : 'games'} with a point`, to: `/player/${streak.player_id}`,
    })
  }
  return chips
}
