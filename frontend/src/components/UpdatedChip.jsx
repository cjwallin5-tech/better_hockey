import { useEffect, useState } from 'react'
import { getJson } from '../lists.js'

const sameDay = (a, b) => a.toDateString() === b.toDateString()

/** Nav-bar chip: when the stats were last refreshed. Deliberately neutral: it states the time and never labels the data stale. */
export default function UpdatedChip() {
  const [at, setAt] = useState(null)
  useEffect(() => {
    getJson('/api/meta').then((m) => m.updated_at && setAt(new Date(m.updated_at))).catch(() => {})
  }, [])
  if (!at) return null
  const time = at.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
  const when = sameDay(at, new Date()) ? time : `${at.toLocaleDateString(undefined, { weekday: 'short' })} ${time}`
  const full = at.toLocaleString(undefined, { weekday: 'long', month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit' })
  return <span className="updated-chip" title={`Stats last updated ${full}`}>Updated {when}</span>
}
