import { Link } from 'react-router-dom'
import Avatar from './Avatar.jsx'
import { teamColor } from '../teamColors.js'
import { hotChips } from '../hotNow.js'

/** A band of who is hot: last night's best performers and goalie, and the hottest streak. Nothing at all when there is nobody to show. */
export default function HotNow({ data }) {
  const chips = hotChips(data)
  if (chips.length === 0) return null
  return (
    <section className="block hot-now" aria-label="Hot right now">
      <div className="eyebrow">Hot right now</div>
      <div className="hot-chips">
        {chips.map((c) => (
          <Link key={c.key} to={c.to} className="hot-chip" style={{ '--team': teamColor(c.team) }}>
            <Avatar playerId={c.playerId} team={c.team} name={c.name} size={44} />
            <span className="hot-text">
              <span className="hot-tag">{c.tag}</span>
              <strong>{c.name}</strong>
              <small>{c.team} · {c.line}</small>
            </span>
          </Link>
        ))}
      </div>
    </section>
  )
}
