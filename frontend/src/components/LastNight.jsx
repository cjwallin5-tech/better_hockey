import { Link } from 'react-router-dom'
import TeamMark from './TeamMark.jsx'
import { finalsLabel } from '../finalsLabel.js'

const SHOWN = 8 // a full slate is 16 games, which would run far below the game beside it
const dayLabel = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })
const status = (period) => (period === 'REG' || !period ? 'Final' : `F/${period}`)

/** The last game day's finals as a compact list, each row a link to the game. `games` are { game_id, away, home, away_score, home_score, last_period }. */
export default function LastNight({ games, day }) {
  const rows = games.slice(0, SHOWN)
  const team = (abbrev, score, won) => (
    <span className={`ln-team${won ? ' win' : ''}`}>
      <TeamMark abbrev={abbrev} size={24} />
      <b>{abbrev}</b>
      <i>{score}</i>
    </span>
  )
  return (
    <section className="card last-night" aria-label={finalsLabel(day)}>
      <div className="eyebrow">{finalsLabel(day)} <span className="ln-day">{dayLabel(day)}</span></div>
      <div className="ln-list">
        {rows.map((g) => {
          const awayWon = g.away_score > g.home_score
          return (
            <Link key={g.game_id} to={`/game/${g.game_id}`} className="ln-row">
              {team(g.away, g.away_score, awayWon)}
              {team(g.home, g.home_score, !awayWon)}
              <span className="ln-status">{status(g.last_period)}</span>
            </Link>
          )
        })}
      </div>
      <p className="ln-more"><Link to={`/games?date=${day}`}>{games.length > SHOWN ? `All ${games.length} finals` : 'Game by game'} &rarr;</Link></p>
    </section>
  )
}
