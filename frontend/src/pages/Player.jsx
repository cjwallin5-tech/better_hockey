import { useEffect, useState } from 'react'
import PenaltyKill from '../components/PenaltyKill.jsx'
import BackLink from '../components/BackLink.jsx'
import { useParams } from 'react-router-dom'
import PageTabs from '../components/PageTabs.jsx'
import PlayerNews from '../components/PlayerNews.jsx'
import Career from '../components/Career.jsx'
import LeagueFinishes from '../components/LeagueFinishes.jsx'
import Trophies from '../components/Trophies.jsx'
import Rankings, { rankNote, useRankings } from '../components/Rankings.jsx'
import CareerPlayer from './CareerPlayer.jsx'
import Context from '../components/Context.jsx'
import { Linemates } from '../components/Lines.jsx'
import { SkaterShots } from '../components/Shots.jsx'
import PaceHistory from '../components/PaceHistory.jsx'
import Similar from '../components/Similar.jsx'
import ScoutingCard from '../components/ScoutingCard.jsx'
import Comparables from '../components/Comparables.jsx'
import DefenseProfile from '../components/DefenseProfile.jsx'
import TrackingProfile from '../components/TrackingProfile.jsx'
import LuckPanel from '../components/Luck.jsx'
import Projection from '../components/Projection.jsx'
import Explain from '../components/Explain.jsx'
import ScoreState from '../components/ScoreState.jsx'
import ShooterZones from '../components/ShooterZones.jsx'
import { SkaterForm } from '../components/Form.jsx'
import { RolePanel } from '../components/Roles.jsx'
import Info from '../components/Info.jsx'
import { CorsiChart, DefenseBars, GameBars, PaceChart } from '../components/Charts.jsx'
import PlayerBanner from '../components/PlayerBanner.jsx'
import Awards from '../components/Awards.jsx'
import InternationalMedals from '../components/InternationalMedals.jsx'
import { describe } from '../glossary.js'
import PossessionGuide from '../components/PossessionGuide.jsx'
import PageSkeleton from '../components/Skeleton.jsx'
import { StatCards, Tile } from '../components/StatCards.jsx'

const fmt1 = (v) => (v == null ? '–' : v.toFixed(1))
const fmtToi = (sec) =>
  sec == null ? '–' : `${Math.floor(sec / 60)}:${String(Math.round(sec % 60)).padStart(2, '0')}`

const DEFENSIVE = [
  { key: 'hits_per60', label: 'Hits / 60', fmt: fmt1 },
  { key: 'blocks_per60', label: 'Blocked shots / 60', fmt: fmt1 },
  { key: 'takeaways_per60', label: 'Takeaways / 60', fmt: fmt1 },
  { key: 'giveaways_per60', label: 'Giveaways / 60', fmt: fmt1, note: 'lower is better' },
  { key: 'hits', label: 'Hits' },
  { key: 'blocked_shots', label: 'Blocked shots' },
  { key: 'takeaways', label: 'Takeaways' },
  { key: 'giveaways', label: 'Giveaways', note: 'lower is better' },
]

const fmtPct = (v) => (v == null ? '–' : (v * 100).toFixed(1))
const fmtSignedPct = (v) => (v == null ? '–' : `${v > 0 ? '+' : ''}${(v * 100).toFixed(1)}`)

const POSSESSION = [
  { key: 'sat_pct', label: 'Corsi % (CF%)', fmt: fmtPct },
  { key: 'usat_pct', label: 'Fenwick % (FF%)', fmt: fmtPct },
  { key: 'sat_rel', label: 'CF% relative', fmt: fmtSignedPct },
  { key: 'zone_start_pct_5v5', label: 'Offensive zone starts %', fmt: fmtPct },
  { key: 'ev_goals_for_pct', label: 'Even-strength goal share', fmt: fmtPct },
  { key: 'pp_points_per60', label: 'Power-play points / 60', fmt: fmt1 },
]

export default function Player() {
  const { id } = useParams()
  // Keep the id with the result so navigating between players shows "Loading" without a reset effect.
  const [result, setResult] = useState({ id: null, data: null, error: null })
  const ranks = useRankings(Number(id))
  const rank = (stat) => rankNote(ranks?.season?.[stat], 'season')

  useEffect(() => {
    fetch(`/api/skaters/${id}`)
      .then((r) => {
        if (r.status === 404) throw new Error('Player not found')
        if (!r.ok) throw new Error(`API returned ${r.status}`)
        return r.json()
      })
      .then((data) => setResult({ id, data, error: null }))
      .catch((error) => setResult({ id, data: null, error: error.message }))
  }, [id])

  const current = result.id === id ? result : { data: null, error: null }
  const { data, error } = current

  const back = <BackLink to="/players" />
  // No current-season data (retired or inactive): show the career page instead of an error.
  if (error === 'Player not found') return <CareerPlayer id={Number(id)} goalie={false} />
  if (error) return <main>{back}<p className="status">{error}</p></main>
  if (!data) return <main>{back}<PageSkeleton /></main>

  const { player: p, games, games_per_season, percentiles, peer_group, peer_count, peer_min_gp } = data

  return (
    <main className="player-page">
      {back}
      <PlayerBanner
        p={p}
        stats={[
          { label: 'Points', value: p.points, rank: rank('points'), big: true },
          { label: 'Goals', value: p.goals, rank: rank('goals'), big: true },
          { label: 'Assists', value: p.assists, rank: rank('assists'), big: true },
          { label: 'GP', value: p.games_played, rank: rank('games_played'), big: true },
          { label: '1st / 2nd assists', value: `${p.primary_assists} / ${p.secondary_assists}` },
          { label: 'Point pace', value: fmt1(p.point_pace) },
          { label: `Last ${p.recent_games ?? 0} pace`, value: fmt1(p.recent_pace) },
          { label: '+/-', value: p.plus_minus, rank: rank('plus_minus') },
          { label: 'TOI / game', value: fmtToi(p.toi_per_game_sec) },
        ]}
      />

      <PageTabs
        tabs={[
          {
            id: 'stats',
            label: 'Stats',
            content: (
              <>
                <Context playerId={p.player_id} />
                <div className="player-overview">
                  <Explain playerId={p.player_id} name={p.name} team={p.team} gamesOut={p.games_out ?? 0} lastGame={p.last_game_date ?? null} />
                  <aside>
                    <Projection playerId={p.player_id} />
                  </aside>
                </div>
                <Rankings playerId={p.player_id} kind="skater" />
                <Career playerId={p.player_id} />
                <LeagueFinishes playerId={p.player_id} />
                <Comparables playerId={p.player_id} />
                <Trophies playerId={p.player_id} />
                <Awards playerId={p.player_id} />
                <InternationalMedals playerId={p.player_id} />
              </>
            ),
          },
          {
            id: 'log',
            label: 'Game log',
            content: (
              <>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th className="left">Date</th>
                      <th className="left">Opponent</th>
                      <th title={describe('G')}>G</th><th title={describe('A')}>A</th><th title={describe('P')}>P</th><th title={describe('Shots')}>Shots</th><th title={describe('+/-')}>+/-</th><th title={describe('PIM')}>PIM</th><th title={describe('TOI')}>TOI</th><th title={describe('Hits')}>Hits</th><th title={describe('BLK')}>BLK</th><th title={describe('TK')}>TK</th><th title={describe('GV')}>GV</th>
                    </tr>
                  </thead>
                  <tbody>
                    {games.map((g) => (
                      <tr key={g.game_id}>
                        <td className="left">{g.game_date}</td>
                        <td className="left">{g.is_home ? 'vs' : '@'} {g.opponent}</td>
                        <td>{g.goals}</td><td>{g.assists}</td><td>{g.points}</td>
                        <td>{g.shots ?? '–'}</td><td>{g.plus_minus ?? '–'}</td>
                        <td>{g.pim ?? '–'}</td><td>{fmtToi(g.toi_sec)}</td>
                        <td>{g.hits ?? '–'}</td><td>{g.blocked_shots ?? '–'}</td>
                        <td>{g.takeaways ?? '–'}</td><td>{g.giveaways ?? '–'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              </>
            ),
          },
          {
            id: 'advanced',
            label: 'Advanced',
            content: (
              <PageTabs
                param="view"
                pills
                tabs={[
                  {
                    id: 'profile',
                    label: 'Profile',
                    content: (
                      <>
                        <ScoutingCard playerId={p.player_id} />
                        <TrackingProfile playerId={p.player_id} />
                      </>
                    ),
                  },
                  {
                    id: 'role',
                    label: 'Role & usage',
                    content: (
                      <div className="role-usage">
                        <RolePanel playerId={p.player_id} />
                        <PenaltyKill p={p} />

                        <h2>Ice time</h2>
                        <section className="tiles usage">
                          <Tile label="EV TOI" value={fmtToi(p.ev_toi_per_game)} />
                          <Tile label="PP TOI" value={fmtToi(p.pp_toi_per_game)} />
                          <Tile label="PP points" value={p.pp_points} />
                          <Tile label="Faceoff %" value={p.fo_win_pct == null ? null : `${fmtPct(p.fo_win_pct)}%`} />
                        </section>
                        <h2>Possession &amp; special teams<Info label="Possession and special teams">
                          5v5 shot attempts: {p.sat_for ?? '–'} for, {p.sat_against ?? '–'} against
                          ({p.usat_for ?? '–'} / {p.usat_against ?? '–'} excluding blocked shots). Percentile among {peer_count} {peer_group} with at
                          least {peer_min_gp} GP.
                        </Info></h2>
                        <StatCards stats={POSSESSION} p={p} percentiles={percentiles} />
                      </div>
                    ),
                  },
                  {
                    id: 'defense',
                    label: 'Defense',
                    content: (
                      <div className="defense-tab">
                        <h2>Defensive game<Info label="Defensive game">
                          Percentile among {peer_count} {peer_group} with at least {peer_min_gp} GP. Higher bar is
                          better for every stat, including giveaways.
                        </Info></h2>
                        <StatCards stats={DEFENSIVE} p={p} percentiles={percentiles} />
                        <DefenseProfile playerId={p.player_id} />
                      </div>
                    ),
                  },
                  {
                    id: 'shooting',
                    label: 'Shooting',
                    content: (
                      <div className="shooting-tab">
                        <ShooterZones playerId={p.player_id} />
                        <SkaterShots playerId={p.player_id} />
                        <LuckPanel playerId={p.player_id} />
                        <ScoreState playerId={p.player_id} />
                      </div>
                    ),
                  },
                  {
                    id: 'teammates',
                    label: 'Teammates',
                    content: (
                      <>
                        <Linemates playerId={p.player_id} />
                        <Similar playerId={p.player_id} />
                      </>
                    ),
                  },
                ]}
              />
            ),
          },
          {
            id: 'trends',
            label: 'Trends',
            content: (
              <>
              <SkaterForm games={[...games].reverse()} />

              <PaceHistory base={`/api/skaters/${p.player_id}/pace-history`} title="This season vs. past seasons" selectable />

              <div className="charts">
                <PaceChart
                  games={[...games].reverse()}
                  seasonGames={games_per_season}
                  pace={p.point_pace}
                />
                <GameBars games={[...games].reverse()} />
                <DefenseBars games={[...games].reverse()} />
                <CorsiChart games={[...games].reverse()} />
              </div>
              <PossessionGuide />
              </>
            ),
          },
          { id: 'news', label: 'News', content: <PlayerNews playerId={p.player_id} name={p.name} team={p.team} /> },
        ]}
      />
    </main>
  )
}
