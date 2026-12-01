// Hot and cold: is a player's recent pace well above or below their season pace?
// Both a relative gap (20%) and an absolute one (8 pace points) are needed, so a 20-point player going 20 to 24 is not "hot".
const RELATIVE = 0.2
const ABSOLUTE = 8

/** 'pos' (hot), 'neg' (cold) or '' for a recent pace against the season pace. */
export function formTone(recent, season) {
  if (recent == null || season == null || season <= 0) return ''
  const gap = recent - season
  if (Math.abs(gap) < ABSOLUTE || Math.abs(gap) < season * RELATIVE) return ''
  return gap > 0 ? 'pos' : 'neg'
}
