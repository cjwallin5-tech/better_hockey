import { useEffect, useMemo, useState } from 'react'
import { getJson } from '../lists.js'
import { Link } from 'react-router-dom'
import PlayoffOdds from '../components/PlayoffOdds.jsx'
import TeamLogo from '../components/TeamLogo.jsx'
import { fmt1, fmtPct, STABLE_GP } from '../format.js'
import { describe } from '../glossary.js'
import PageSkeleton from '../components/Skeleton.jsx'
import { teamColor } from '../teamColors.js'
import { useUrlSync } from '../urlState.js'
import { TEAM_STATS, leagueRanks, sortByStat, statById, statValue } from '../teamStats.js'
import Note from '../components/Note.jsx'
import RankMove from '../components/RankMove.jsx'
import { standingsMove } from '../rank.js'

const VIEWS = [
  { id: 'division', label: 'Division', rank: 'division_rank', group: (t) => t.division, order: ['Atlantic', 'Metropolitan', 'Central', 'Pacific'] },
  { id: 'conference', label: 'Conference', rank: 'conference_rank', group: (t) => `${t.conference} Conference`, order: ['Eastern Conference', 'Western Conference'] },
  { id: 'league', label: 'League', rank: 'league_rank', group: () => 'League', order: ['League'] },
  { id: 'wildcard', label: 'Wild card' },
]

const WILD_CARD_SPOTS = 2
const CONFERENCES = [
  { name: 'Eastern', divisions: ['Atlantic', 'Metropolitan'] },
  { name: 'Western', divisions: ['Central', 'Pacific'] },
]

/** The playoff bracket's view: each conference's top three per division, then everyone else ranked for the wild cards. */
function wildCardGroups(teams) {
  const out = []
  for (const conf of CONFERENCES) {
    const inConf = teams.filter((t) => t.conference.startsWith(conf.name))
    for (const div of conf.divisions) {
      const rows = inConf.filter((t) => t.division === div && t.division_rank <= 3).sort((a, b) => a.division_rank - b.division_rank)
      out.push({ name: `${conf.name} Conference · ${div}`, rows, rank: 'division_rank' })
    }
    const rest = inConf.filter((t) => t.division_rank > 3).sort((a, b) => a.wildcard_rank - b.wildcard_rank)
    out.push({ name: `${conf.name} Conference · Wild card`, rows: rest, rank: 'wildcard_rank', cutAfter: WILD_CARD_SPOTS })
  }
  return out
}

export default function Standings() {
  const [teams, setTeams] = useState(null)
  const [meta, setMeta] = useState(null)
  const [error, setError] = useState(null)
  const [viewId, setViewId] = useState('division')
  const [more, setMore] = useState(false) // every column, not just the essentials
  const [statId, setStatId] = useState(() => (statById(new URLSearchParams(window.location.search).get('stat') ?? '') ? new URLSearchParams(window.location.search).get('stat') : ''))
  useUrlSync([['stat', statId, '']])
  const stat = statById(statId)
  const [extras, setExtras] = useState({}) // source -> { abbrev -> that team's row }, fetched when a stat from it is first watched

  useEffect(() => {
    const url = { special: '/api/special-teams', score: '/api/score-effects' }[stat?.source]
    if (!url || extras[stat.source]) return undefined
    let ignore = false
    fetch(url)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`API returned ${r.status}`))))
      .then((d) => !ignore && setExtras((e) => ({ ...e, [stat.source]: Object.fromEntries(d.teams.map((x) => [x.team, x])) })))
      .catch(() => !ignore && setExtras((e) => ({ ...e, [stat.source]: {} })))
    return () => { ignore = true }
  }, [stat, extras])
  const statExtras = stat ? extras[stat.source] : undefined
  const statLoading = stat && stat.source !== 'team' && !statExtras
  const ranks = useMemo(() => (stat && teams && !statLoading ? leagueRanks(stat, teams, statExtras) : new Map()), [stat, teams, statExtras, statLoading])

  useEffect(() => {
    Promise.all([
      getJson('/api/meta'),
      fetch('/api/teams').then((r) => {
        if (!r.ok) throw new Error(`API returned ${r.status}`)
        return r.json()
      }),
    ])
      .then(([m, t]) => {
        setMeta(m)
        setTeams(t)
      })
      .catch((e) => setError(e.message))
  }, [])

  const view = VIEWS.find((v) => v.id === viewId) ?? VIEWS[0]
  const groups = useMemo(() => {
    if (!teams) return []
    if (view.id === 'wildcard') return wildCardGroups(teams)
    const byGroup = new Map()
    for (const t of teams) {
      const g = view.group(t)
      if (!byGroup.has(g)) byGroup.set(g, [])
      byGroup.get(g).push(t)
    }
    return view.order
      .filter((g) => byGroup.has(g))
      .map((g) => ({ name: g, rows: byGroup.get(g).sort((a, b) => a[view.rank] - b[view.rank]), rank: view.rank }))
  }, [teams, view])
  // Watching a stat orders each group by it (the wild card race keeps its own order) and numbers the rows by that order.
  const shownGroups = useMemo(() => {
    if (!stat || statLoading || view.id === 'wildcard') return groups
    return groups.map((g) => ({ ...g, rows: sortByStat(stat, g.rows, statExtras), byStat: true }))
  }, [groups, stat, statExtras, statLoading, view])

  if (error) return <main><p className="status">Couldn't load standings: {error}</p></main>
  if (!teams) return <main><PageSkeleton /></main>

  const games = meta.games_per_season
  const early = Math.max(...teams.map((t) => t.games_played)) < STABLE_GP

  return (
    <main>
      <header>
        <h1>Standings</h1>
        <p>Every team's record, points pace and playoff position.</p>
        <Note label="More detail">Pace projects each team's points over {games} games (max {games * 2}). A dot marks a team in a playoff position:
          the top three in its division, plus two wild cards in each conference.</Note>
      </header>
      {early && viewId !== 'odds' && (
        <p className="notice">
          Early season: teams have played at most {Math.max(...teams.map((t) => t.games_played))}{' '}
          games, so pace projections are very noisy (shown dimmed).
        </p>
      )}

      <div className="tabs standings-tabs" role="tablist">
        {VIEWS.map((v) => (
          <button
            key={v.id}
            role="tab"
            aria-selected={v.id === viewId}
            className={v.id === viewId ? 'on' : ''}
            onClick={() => setViewId(v.id)}
          >
            {v.label}
          </button>
        ))}
        <button role="tab" aria-selected={viewId === 'odds'} className={viewId === 'odds' ? 'on' : ''} onClick={() => setViewId('odds')}>
          Playoff odds
        </button>
        {viewId !== 'odds' && (
          <label className="stat-watch" title="Show another team stat next to the standings and order each group by it">
            Watch
            <select value={statId} onChange={(e) => setStatId(e.target.value)} aria-label="Stat to watch">
              <option value="">Standings order</option>
              <optgroup label="Team stats">
                {TEAM_STATS.filter((x) => x.source === 'team').map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
              </optgroup>
              <optgroup label="Expected goals and special teams">
                {TEAM_STATS.filter((x) => x.source !== 'team').map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
              </optgroup>
            </select>
          </label>
        )}
        {viewId !== 'odds' && (
          <button type="button" className="more-cols" aria-pressed={more} onClick={() => setMore(!more)}>
            {more ? 'Fewer stats' : 'More stats'}
          </button>
        )}
      </div>

      {viewId === 'odds' && <PlayoffOdds teams={teams} />}

      {viewId !== 'odds' && shownGroups.map(({ name, rows, rank, cutAfter, byStat }) => (
        <section key={name} className="standings-group">
          {view.id !== 'league' && <div className="eyebrow">{name}</div>}
          {rows.length === 0 && <p className="status">No teams yet.</p>}
          <div className="table-wrap fit">
            <table className={`standings-table${more ? ' more' : ''}${stat ? ' has-stat' : ''}`}>
              <colgroup>
                <col className="col-team" />
                {stat && <col className="col-watched" />}
                {Array.from({ length: more ? 16 : 9 }, (_, i) => <col key={i} />)}
              </colgroup>
              <thead>
                <tr>
                  <th className="left" title={describe('Team')}>Team</th>
                  {stat && <th className="watched" title={`${stat.label}: ${stat.tip}`}>{stat.short}</th>}
                  <th title={describe('GP')}>GP</th><th title={describe('W')}>W</th><th title={describe('L')}>L</th><th title={describe('OTL')}>OTL</th><th title={describe('PTS')}>PTS</th>
                  {more && <th title={describe('P%')}>P%</th>}
                  <th title={`Points pace over ${games} games`}>Pace</th>
                  {more && <><th title={describe('GF')}>GF</th><th title={describe('GA')}>GA</th></>}
                  <th title={describe('Diff')}>Diff</th>
                  {more && <><th title={describe('SRS')}>SRS</th><th title={describe('SOS')}>SOS</th></>}
                  {more && <><th title={describe('PP%')}>PP%</th><th title={describe('PK%')}>PK%</th></>}
                  <th title={describe('L10')}>L10</th><th title={describe('Strk')}>Strk</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((t, i) => {
                  const wildCard = t.wildcard_rank === 1 || t.wildcard_rank === 2
                  const inPlayoffs = t.division_rank <= 3 || wildCard
                  return (
                    <tr key={t.abbrev} className={cutAfter && i === cutAfter ? 'cut-line' : undefined} style={{ '--team': teamColor(t.abbrev) }}>
                      <td className="left team-cell">
                        <div className="team-inner">
                          <span className={`po-dot${inPlayoffs ? ' in' : ''}`} title={inPlayoffs ? 'In a playoff position' : undefined} />
                          <span className="rank">{byStat ? i + 1 : t[rank]}</span>
                          {!byStat && <RankMove change={standingsMove(t[`${rank}_prev`], t[rank])} />}
                          <TeamLogo team={t} />
                          <Link to={`/team/${t.abbrev}`}><span className="team-full">{t.name}</span><span className="team-short" title={t.name}>{t.abbrev}</span></Link>
                          {wildCard && view.id !== 'wildcard' && <span className="badge wc" title={`Wild card ${t.wildcard_rank}`}>WC{t.wildcard_rank}</span>}
                        </div>
                      </td>
                      {stat && (
                        <td className="watched accent">
                          {statLoading ? '…' : (() => { const v = statValue(stat, t, statExtras); return v == null ? '–' : stat.fmt(v) })()}
                          {ranks.get(t.abbrev) != null && <span className="league-rank" title="League rank in this stat (1 = best)"> #{ranks.get(t.abbrev)}</span>}
                        </td>
                      )}
                      <td>{t.games_played}</td><td>{t.wins}</td><td>{t.losses}</td>
                      <td>{t.ot_losses}</td><td><strong>{t.points}</strong></td>
                      {more && <td>{t.point_pct == null ? '–' : t.point_pct.toFixed(3).replace(/^0/, '')}</td>}
                      <td className={'accent' + (t.games_played < STABLE_GP ? ' low' : '')}>
                        {fmt1(t.points_pace)}
                      </td>
                      {more && <><td>{t.goals_for}</td><td>{t.goals_against}</td></>}
                      <td className={t.goal_diff > 0 ? 'pos' : t.goal_diff < 0 ? 'neg' : ''}>{t.goal_diff > 0 ? `+${t.goal_diff}` : t.goal_diff}</td>
                      {more && <><td className={t.srs > 0 ? 'pos' : t.srs < 0 ? 'neg' : ''}>{t.srs == null ? '–' : t.srs > 0 ? `+${t.srs.toFixed(2)}` : t.srs.toFixed(2)}</td><td>{t.sos == null ? '–' : t.sos > 0 ? `+${t.sos.toFixed(2)}` : t.sos.toFixed(2)}</td></>}
                      {more && <><td>{fmtPct(t.pp_pct)}</td><td>{fmtPct(t.pk_pct)}</td></>}
                      <td>{t.l10_wins}-{t.l10_losses}-{t.l10_ot_losses}</td>
                      <td className={`streak-${t.streak_code}`}>{t.streak_code}{t.streak_count}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </section>
      ))}
    </main>
  )
}
