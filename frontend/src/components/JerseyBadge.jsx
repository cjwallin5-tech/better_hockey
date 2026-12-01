import { useEffect, useState } from 'react'
import { fetchBio } from '../playerBio.js'
import { readableOn } from '../teamColors.js'

/** The player's sweater number as a small badge in his team's color, on the corner of his picture. Nothing when the number is unknown. */
export default function JerseyBadge({ playerId, color }) {
  const [number, setNumber] = useState(null)
  useEffect(() => {
    let ignore = false
    fetchBio(playerId).then((b) => !ignore && setNumber(b?.sweater ?? null))
    return () => { ignore = true }
  }, [playerId])
  if (number == null) return null
  return <span className="jersey-badge" style={{ background: color, color: readableOn(color) }} title={`Sweater number ${number}`}>{number}</span>
}
