// Places in a ranking, with ties: players level on a value share a place, and each shows a "T" in front of it (T5, T-5th).

/** 1 -> "1st", 2 -> "2nd", 11 -> "11th", 22 -> "22nd". */
export function ordinal(n) {
  const v = n % 100
  if (v >= 11 && v <= 13) return `${n}th`
  return `${n}${{ 1: 'st', 2: 'nd', 3: 'rd' }[n % 10] ?? 'th'}`
}

/** "5th", or "T-5th" for a rank shared with another player. `r` is { rank, tied } as the API sends it. */
export const placeLabel = (r) => `${r.tied ? 'T-' : ''}${ordinal(r.rank)}`

const same = (a, b) => typeof a === 'number' && typeof b === 'number' && Math.abs(a - b) < 1e-9

/**
 * The place of each row of a list already sorted by `key`: [{ rank, tied }, ...]. Rows with equal values share the place of the first of
 * them (1, 2, 2, 4), and every one of those rows is tied. Rows without a number to compare (a text sort, or a missing value) just
 * count their position and are never tied.
 */
export function placesFor(rows, key) {
  return rows.map((row, i) => {
    const v = row[key]
    if (typeof v !== 'number') return { rank: i + 1, tied: false }
    let first = i
    while (first > 0 && same(rows[first - 1][key], v)) first--
    const nextSame = i + 1 < rows.length && same(rows[i + 1][key], v)
    return { rank: first + 1, tied: first < i || nextSame }
  })
}

/**
 * How far each row of a list moved since the last game day: positive is up the table. `rows` is sorted by `key` (high to low) and
 * `prevKey` holds the same stat as it stood before that day. Ties share a place on both sides, so a player who was tied and is now
 * alone moves by the tie's place, not by position in the list. If any row has no previous value (a past season has none at all) the
 * places before cannot be rebuilt, and ranking only the rest would make everyone below look as if they had slipped, so every row gets null.
 */
export function rankChanges(rows, key, prevKey) {
  if (rows.some((r) => typeof r[prevKey] !== 'number')) return rows.map(() => null)
  const now = placesFor(rows, key)
  const order = rows.map((_, i) => i).sort((a, b) => rows[b][prevKey] - rows[a][prevKey])
  const before = placesFor(order.map((i) => rows[i]), prevKey)
  const prevRank = new Map(order.map((rowIndex, pos) => [rowIndex, before[pos].rank]))
  return rows.map((_, i) => prevRank.get(i) - now[i].rank)
}

const MOVE_LIMIT = 100 // below this place so many players are level on a total that every scorer nudges the whole group down

/**
 * The move worth showing for a row, or 0. Level totals make rank moves noisy: when someone scores past a group of tied players, every
 * one of them slips a place without doing anything. So moves show only in the top places, and a one-place drop for a player who did not
 * score himself (he was just passed) stays hidden. His own moves up, and any drop of two or more, always show.
 */
export function shownMove(change, rank, scored) {
  if (!change || rank > MOVE_LIMIT) return 0
  if (change === -1 && !scored) return 0
  return change
}

/**
 * Places gained (positive) or lost in a standings group, from the place before the last game day and the place now. Nothing when either
 * is missing, or is 0: the feed gives a wild card place of 0 to a team in the top three of its division, so a team that has just moved
 * between the division list and the wild card list has no place before to compare with.
 */
export function standingsMove(prev, now) {
  if (!prev || !now) return 0
  return prev - now
}
