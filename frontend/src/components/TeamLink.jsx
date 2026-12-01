import { Link } from 'react-router-dom'
import TeamMark from './TeamMark.jsx'

/** A team's logo and abbreviation as one link to its page, for table cells. */
export default function TeamLink({ abbrev, size = 24 }) {
  return (
    <Link to={`/team/${abbrev}`} className="team-link">
      <TeamMark abbrev={abbrev} size={size} />
      <span>{abbrev}</span>
    </Link>
  )
}
