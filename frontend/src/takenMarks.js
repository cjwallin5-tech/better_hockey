// Players you have marked as taken in your real league (Yahoo, ESPN...), so they stop showing up as suggestions. The site can only see
// who owns whom in a league set up here with everyone's rosters; this covers a league it can't see. The marks are kept on your account
// (see prefs.js), one list per league (or one for no league), as { id: name }.
import { useCallback, useMemo } from 'react'
import { usePrefs } from './prefs.js'

/**
 * Everyone who is taken: the league's other teams' players (Map id -> team name, or null with no league) plus your marks.
 * Null only when there is neither, so "no league" still reads as "ownership unknown".
 */
export function withMarks(leagueTaken, marks) {
  if (!leagueTaken && marks.size === 0) return null
  const out = new Map(leagueTaken ?? [])
  for (const id of marks.keys()) if (!out.has(id)) out.set(id, 'taken (marked by you)')
  return out
}

/** The marks for a league (or none) as a Map id -> name, with ways to add and undo one. */
export function useTakenMarks(leagueId) {
  const scope = leagueId ? `league-${leagueId}` : 'personal'
  const { taken, markTaken, unmarkTaken } = usePrefs()
  const list = taken[scope]
  const marks = useMemo(() => new Map(Object.entries(list ?? {}).map(([id, name]) => [Number(id), name])), [list])
  const mark = useCallback((id, name) => markTaken(scope, id, name), [markTaken, scope])
  const unmark = useCallback((id) => unmarkTaken(scope, id), [unmarkTaken, scope])
  return { marks, mark, unmark }
}
