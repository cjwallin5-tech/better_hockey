// The opponent roster for the matchup projector and My week, kept in this browser so both screens see the same one.
const KEY = 'nhl-stats.fantasy-opponent'

/** { name, players: [{ id, kind, name }] }; an empty opponent when nothing valid is stored. */
export function readOpponent() {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? 'null')
    const players = (Array.isArray(raw?.players) ? raw.players : []).filter((p) => p && Number.isInteger(p.id) && (p.kind === 'skater' || p.kind === 'goalie') && typeof p.name === 'string')
    return { name: typeof raw?.name === 'string' ? raw.name : '', players }
  } catch {
    return { name: '', players: [] }
  }
}

export function saveOpponent(next) {
  try {
    localStorage.setItem(KEY, JSON.stringify(next))
  } catch {
    // storage unavailable: the opponent simply won't be remembered
  }
}
