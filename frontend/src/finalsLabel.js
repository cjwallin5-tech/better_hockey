const ymd = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

/**
 * What to call the list of finals for a game day, so it is never mistaken for today's games: "Last night" when the day was yesterday,
 * "Today's finals" when games have already finished today, otherwise the day's name ("Sunday's finals"). `iso` is 'YYYY-MM-DD'.
 */
export function finalsLabel(iso, now = new Date(), locale = undefined) {
  if (iso === ymd(now)) return "Today's finals"
  const yesterday = new Date(now)
  yesterday.setDate(yesterday.getDate() - 1)
  if (iso === ymd(yesterday)) return 'Last night'
  return `${new Date(`${iso}T00:00:00`).toLocaleDateString(locale, { weekday: 'long' })}'s finals`
}
