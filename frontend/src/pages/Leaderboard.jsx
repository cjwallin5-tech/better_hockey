import { useEffect, useMemo, useState } from 'react'
import RankBy from '../components/RankBy.jsx'
import Avatar from '../components/Avatar.jsx'
import RankBadge from '../components/RankBadge.jsx'
import RankMove from '../components/RankMove.jsx'
import TeamLink from '../components/TeamLink.jsx'
import { placesFor, rankChanges, shownMove } from '../rank.js'
import { Link } from 'react-router-dom'
import { useUrlSync } from '../urlState.js'
import { usePaging } from '../paging.js'
import Pager from '../components/Pager.jsx'
import PossessionGuide from '../components/PossessionGuide.jsx'
import TabGuide from '../components/TabGuide.jsx'
import ViewMenu from '../components/ViewMenu.jsx'
import FilterPanel from '../components/FilterPanel.jsx'
import { describe } from '../glossary.js'
import SeasonSwitch from '../components/SeasonSwitch.jsx'
import { seasonLabel } from '../career.js'
import PageSkeleton from '../components/Skeleton.jsx'
import PageShell from '../components/PageShell.jsx'
import { getJson } from '../lists.js'
import { fmt2 } from '../format.js'
import { formTone } from '../trend.js'
import { absenceMap, coverText, useAbsences } from '../absences.js'
import Note from '../components/Note.jsx'

// Pace from fewer games than this is mostly noise, so it's dimmed and flagged.
const STABLE_GP = 20

const VIEWS = [
  { id: 'scoring', label: 'Scoring', defaultSort: 'points', note: null },
  { id: 'defense', label: 'Defense', defaultSort: 'hits_per60', note: null },
  {
    id: 'possession',
    label: 'Possession',
    defaultSort: 'sat_pct',
    note: 'Shot-attempt stats are 5-on-5. L10 columns are computed per game from play-by-play and shift charts over each player\'s last 10 games with shift data; the NHL has published no shift data for some early-season games, so those are skipped (dimmed until a player has 10 usable games).',
  },
  {
    id: 'special',
    label: 'Special teams & usage',
    defaultSort: 'pp_toi_per_game',
    note: 'Ice time per game by situation (EV = even strength, PP = power play, SH = short-handed).',
  },
  {
    id: 'shootout',
    label: 'Shootouts & penalty shots',
    defaultSort: 'so_goals',
    note: 'Shootout attempts and penalty shots taken this season, from play-by-play. Only players with at least one are listed.',
  },
  {
    id: 'outlook',
    label: 'Projection & luck',
    defaultSort: 'proj_points',
    note: 'Projection is where the season is headed (current points plus the expected rest of the season, with an 80% range for the finish); it does not predict injuries or trades. Luck compares goals and points with what the player\'s shots and linemates\' shots predict; the gap fades over time. xP is expected points; Luck z says how unusual the gap is (1.5 or more is flagged hot or cold). Early in a season a few games swing all of this a lot.',
  },
  {
    id: 'speed',
    label: 'Speed & shots',
    defaultSort: 'top_speed_mph',
    note: 'From the NHL\'s EDGE tracking (speeds in mph, distance in miles). Players the NHL hasn\'t tracked yet show a dash.',
  },
]

// Views built from data only the current season has.
const CURRENT_VIEWS = ['outlook', 'shootout']

// How the views are grouped in the dropdown.
const VIEW_GROUPS = [
  { title: 'Results', ids: ['scoring', 'special', 'shootout', 'outlook'] },
  { title: 'How they play', ids: ['defense', 'possession', 'speed'] },
]

// The stats people rank by most, per view (only those the current season's columns have are offered).
const QUICK_RANK = {
  scoring: [['points', 'Points'], ['goals', 'Goals'], ['assists', 'Assists'], ['point_pace', 'Pace'], ['plus_minus', '+/-'], ['shots', 'Shots'], ['toi_per_game_sec', 'Ice time']],
  defense: [['hits', 'Hits'], ['blocked_shots', 'Blocks'], ['takeaways', 'Takeaways'], ['sh_toi_per_game', 'PK time'], ['hits_per60', 'Hits/60'], ['blocks_per60', 'Blocks/60'], ['takeaways_per60', 'Takeaways/60']],
  possession: [['sat_pct', 'CF%'], ['xgf_pct', 'xGF%'], ['sat_rel', 'CF% Rel'], ['ixg', 'ixG'], ['goals_minus_ixg', 'G − ixG'], ['pdo_5v5', 'PDO']],
  shootout: [['so_goals', 'SO goals'], ['so_attempts', 'SO attempts'], ['so_pct', 'SO%'], ['ps_goals', 'Penalty-shot goals']],
  outlook: [['proj_points', 'Projected points'], ['proj_goals', 'Projected goals'], ['luck_points_diff', 'P − xP (hot)'], ['luck_points_z', 'Luck z']],
  speed: [['top_speed_mph', 'Top speed'], ['top_shot_mph', 'Hardest shot'], ['bursts_22_plus', '22+ mph bursts'], ['avg_shot_mph', 'Avg shot'], ['distance_per_game', 'Distance/GP']],
  special: [['pp_toi_per_game', 'PP time'], ['sh_toi_per_game', 'PK time'], ['pp_points', 'PP points'], ['toi_per_game_sec', 'Total ice time'], ['fo_win_pct', 'Faceoff %']],
}

const fmtPct = (v) => (v == null ? '–' : `${(v * 100).toFixed(1)}`)
const fmtSigned1 = (v) => (v == null ? '–' : `${v > 0 ? '+' : ''}${v.toFixed(1)}`)
const fmtSignedPct = (v) => (v == null ? '–' : `${v > 0 ? '+' : ''}${(v * 100).toFixed(1)}`)
const fmt1 = (v) => (v == null ? '–' : v.toFixed(1))
const fmtToi = (sec) =>
  sec == null ? '–' : `${Math.floor(sec / 60)}:${String(Math.round(sec % 60)).padStart(2, '0')}`

// Columns built from this season's game-by-game data, which past seasons don't have.
const CURRENT_ONLY = new Set([
  'point_pace', 'recent_points', 'recent_pace', 'ixg', 'goals_minus_ixg', 'xgf_pct', 'recent_cf_pct', 'recent_ff_pct', 'cf_pct_trend',
  'proj_points', 'proj_goals', 'proj_assists', 'proj_low', 'proj_high', 'luck_xpoints', 'luck_points_diff', 'luck_points_z',
  'luck_goals_diff', 'luck_goals_z', 'luck_flag',
])

// Columns dropped on phones so the ones that matter (GP, G, A, P ...) fit without sideways scrolling.
const PHONE_HIDDEN = new Set(['position', 'age'])

export default function Leaderboard({ embedded = false }) {
  const initial = new URLSearchParams(window.location.search) // the URL carries the saved view
  const [meta, setMeta] = useState(null)
  const absences = useAbsences()
  const absentById = useMemo(() => absenceMap(absences), [absences])
  const [season, setSeason] = useState(() => (initial.get('season') ? Number(initial.get('season')) : null)) // null = current
  const [rows, setRows] = useState(null)
  const [error, setError] = useState(null)
  const [search, setSearch] = useState(() => initial.get('q') ?? '')
  const [position, setPosition] = useState(() => initial.get('pos') ?? 'ALL')
  const [minGpInput, setMinGpInput] = useState(() => (initial.get('min_gp') ? Number(initial.get('min_gp')) : null)) // null = auto
  const [team, setTeam] = useState(() => initial.get('team') ?? 'ALL')
  const [country, setCountry] = useState(() => initial.get('country') ?? 'ALL')
  const [ageMin, setAgeMin] = useState(() => initial.get('age_min') ?? '')
  const [ageMax, setAgeMax] = useState(() => initial.get('age_max') ?? '')
  const [rookiesOnly, setRookiesOnly] = useState(() => initial.get('rookies') === '1')
  const [viewId, setViewId] = useState(() => (VIEWS.some((v) => v.id === initial.get('view')) ? initial.get('view') : 'scoring'))
  const [sort, setSort] = useState(() => ({
    key: initial.get('sort') ?? VIEWS.find((v) => v.id === (initial.get('view') ?? 'scoring'))?.defaultSort ?? 'points',
    dir: initial.get('dir') ?? 'desc',
  }))

  useUrlSync([
    ['view', viewId, 'scoring'], ['sort', sort.key, VIEWS.find((v) => v.id === viewId)?.defaultSort], ['dir', sort.dir, 'desc'],
    ['season', season, null], ['q', search, ''], ['pos', position, 'ALL'], ['team', team, 'ALL'], ['country', country, 'ALL'],
    ['age_min', ageMin, ''], ['age_max', ageMax, ''], ['rookies', rookiesOnly, false], ['min_gp', minGpInput, null],
  ])

  useEffect(() => {
    getJson('/api/meta').then(setMeta).catch((e) => setError(e.message))
  }, [])

  useEffect(() => {
    let ignore = false
    getJson(season ? `/api/skaters?season=${season}` : '/api/skaters')
      .then((s) => !ignore && setRows(s))
      .catch((e) => !ignore && setError(e.message))
    return () => { ignore = true }
  }, [season])

  // A past season has no game-by-game data stored, so the pace, last-N-games and expected-goals columns are left out.
  const isPast = season != null
  // Projections and luck come from their own endpoints, fetched once the tab is first opened (current season only).
  const [outlook, setOutlook] = useState(null)
  useEffect(() => {
    if (viewId !== 'outlook' || isPast || outlook) return undefined
    let ignore = false
    Promise.all([getJson('/api/projections?limit=1000'), getJson('/api/luck/skaters?limit=1000')])
      .then(([proj, luck]) => !ignore && setOutlook({
        proj: new Map(proj.rows.map((r) => [r.player_id, r])),
        luck: new Map(luck.rows.map((r) => [r.player_id, r])),
      }))
      .catch(() => !ignore && setOutlook({ proj: new Map(), luck: new Map() }))
    return () => { ignore = true }
  }, [viewId, isPast, outlook])
  useEffect(() => {
    if (isPast && CURRENT_VIEWS.includes(viewId)) { setViewId('scoring'); setSort({ key: 'points', dir: 'desc' }) }
  }, [isPast, viewId])
  const allRows = useMemo(() => {
    if (!rows || !outlook) return rows
    return rows.map((r) => {
      const p = outlook.proj.get(r.player_id)
      const l = outlook.luck.get(r.player_id)
      return {
        ...r,
        proj_points: p?.final_points ?? null, proj_goals: p?.final_goals ?? null, proj_assists: p?.final_assists ?? null,
        proj_low: p?.low_points ?? null, proj_high: p?.high_points ?? null,
        luck_xpoints: l?.xpoints_adj ?? null, luck_points_diff: l?.points_diff_adj ?? null, luck_points_z: l?.points_z_adj ?? null,
        luck_goals_diff: l?.diff_adj ?? null, luck_goals_z: l?.z_adj ?? null, luck_flag: l?.points_flag_adj ?? null,
      }
    })
  }, [rows, outlook])
  const onSeason = (id) => { setRows(null); setSeason(id) }

  const maxGp = useMemo(() => Math.max(0, ...(rows ?? []).map((r) => r.games_played)), [rows])
  // Auto cutoff: half the games the busiest player has played, so it scales through the season.
  const minGp = minGpInput ?? Math.max(1, Math.ceil(maxGp / 2))

  const view = VIEWS.find((v) => v.id === viewId)

  const teamOptions = useMemo(
    () => [...new Set((rows ?? []).flatMap((r) => (r.team ?? '').split(',')).filter(Boolean))].sort(),
    [rows],
  )
  const countryOptions = useMemo(
    () => [...new Set((rows ?? []).map((r) => r.birth_country).filter(Boolean))].sort(),
    [rows],
  )
  const columns = useMemo(() => {
    const games = meta?.games_per_season ?? 84
    const window = meta?.recent_window ?? 10
    const recent = (key, label) => ({
      key,
      label: `L${window} ${label}`,
      fmt: fmt1,
      lowIf: (r) => r.recent_games < window,
    })
    // Rolling Corsi uses the last N games that have NHL shift data, so it may span fewer games.
    const onIceLow = (r) => (r.recent_onice_games ?? 0) < window
    const stats = {
      scoring: [
        { key: 'goals', label: 'G' },
        { key: 'assists', label: 'A' },
        ...(isPast ? [] : [{ key: 'primary_assists', label: 'A1' }, { key: 'secondary_assists', label: 'A2' }]),   // who assisted is only stored for this season
        { key: 'points', label: 'P' },
        ...(isPast ? [] : [{ key: 'primary_points', label: 'P1' }]),
        { key: 'point_pace', label: `Pace (${games})`, fmt: fmt1, accent: true, lowIf: (r) => r.games_played < STABLE_GP },
        { key: 'recent_points', label: `L${window} P` },
        { key: 'recent_pace', label: `L${window} Pace`, fmt: fmt1, accent: true, lowIf: (r) => r.recent_games < Math.min(window, STABLE_GP), tone: (r) => formTone(r.recent_pace, r.point_pace) },
        { key: 'plus_minus', signed: true, label: '+/-' },
        { key: 'toi_per_game_sec', label: 'TOI', fmt: fmtToi },
        { key: 'shots', label: 'Shots' },
        { key: 'shooting_pct', label: 'S%', fmt: fmtPct },
        { key: 'game_winning_goals', label: 'GWG' },
      ],
      defense: [
        { key: 'hits', label: 'Hits' },
        { key: 'blocked_shots', label: 'BLK' },
        { key: 'takeaways', label: 'TK' },
        { key: 'giveaways', label: 'GV' },
        { key: 'hits_per60', label: 'Hits/60', fmt: fmt1 },
        { key: 'blocks_per60', label: 'BLK/60', fmt: fmt1 },
        { key: 'takeaways_per60', label: 'TK/60', fmt: fmt1 },
        { key: 'giveaways_per60', label: 'GV/60', fmt: fmt1 },
        { key: 'sh_toi_per_game', label: 'SH TOI', fmt: fmtToi },
        { key: 'sh_toi_pct', label: 'SH TOI%', fmt: fmtPct },
        recent('recent_hits_per60', 'Hits/60'),
        recent('recent_blocks_per60', 'BLK/60'),
        recent('recent_takeaways_per60', 'TK/60'),
        recent('recent_giveaways_per60', 'GV/60'),
      ],
      possession: [
        { key: 'toi_5v5_per_game', label: '5v5 TOI', fmt: fmtToi },
        { key: 'sat_for', label: 'CF' },
        { key: 'sat_against', label: 'CA' },
        { key: 'sat_pct', label: 'CF%', fmt: fmtPct, accent: true },
        { key: 'sat_rel', signed: true, label: 'CF% Rel', fmt: fmtSignedPct },
        { key: 'usat_for', label: 'FF' },
        { key: 'usat_against', label: 'FA' },
        { key: 'usat_pct', label: 'FF%', fmt: fmtPct, accent: true },
        { key: 'usat_rel', signed: true, label: 'FF% Rel', fmt: fmtSignedPct },
        { key: 'zone_start_pct_5v5', label: 'OZ Start%', fmt: fmtPct },
        { key: 'ev_goals_for', label: 'EV GF' },
        { key: 'ev_goals_against', label: 'EV GA' },
        { key: 'ev_goals_for_pct', label: 'EV GF%', fmt: fmtPct },
        { key: 'ev_gf_per60', label: 'EV GF/60', fmt: fmt2 },
        { key: 'ev_ga_per60', label: 'EV GA/60', fmt: fmt2 },
        { key: 'pdo_5v5', label: 'PDO', fmt: fmtPct },
        { key: 'ixg', label: 'ixG', fmt: fmt1 },
        { key: 'goals_minus_ixg', signed: true, label: 'G − ixG', fmt: fmtSigned1 },
        { key: 'xgf_pct', label: 'xGF%', fmt: fmtPct, accent: true },
        { key: 'recent_cf_pct', label: `L${window} CF%`, fmt: fmtPct, accent: true, lowIf: onIceLow },
        { key: 'recent_ff_pct', label: `L${window} FF%`, fmt: fmtPct, lowIf: onIceLow },
        { key: 'cf_pct_trend', signed: true, label: `L${window} CF% vs season`, fmt: fmtSignedPct, lowIf: onIceLow },
      ],
      shootout: [
        { key: 'so_attempts', label: 'SO Att' },
        { key: 'so_goals', label: 'SO G', accent: true },
        { key: 'so_pct', label: 'SO%', fmt: fmtPct },
        { key: 'ps_attempts', label: 'PS Att' },
        { key: 'ps_goals', label: 'PS G' },
      ],
      outlook: [
        { key: 'points', label: 'P' },
        { key: 'proj_points', label: 'Proj P', fmt: fmt1, accent: true },
        { key: 'proj_low', label: 'P low', fmt: fmt1 },
        { key: 'proj_high', label: 'P high', fmt: fmt1 },
        { key: 'proj_goals', label: 'Proj G', fmt: fmt1 },
        { key: 'proj_assists', label: 'Proj A', fmt: fmt1 },
        { key: 'luck_xpoints', label: 'xP', fmt: fmt1 },
        { key: 'luck_points_diff', signed: true, label: 'P − xP', fmt: fmtSigned1, accent: true },
        { key: 'luck_points_z', signed: true, label: 'Luck z', fmt: fmtSigned1 },
        { key: 'luck_goals_diff', signed: true, label: 'G − xG', fmt: fmtSigned1 },
        { key: 'luck_goals_z', signed: true, label: 'G luck z', fmt: fmtSigned1 },
        { key: 'luck_flag', label: 'Luck', text: true },
      ],
      speed: [
        { key: 'top_speed_mph', label: 'Top speed', fmt: fmt1, accent: true },
        { key: 'top_shot_mph', label: 'Hardest shot', fmt: fmt1, accent: true },
        { key: 'bursts_22_plus', label: '22+ mph bursts' },
        { key: 'avg_shot_mph', label: 'Avg shot', fmt: fmt1 },
        { key: 'hard_shots', label: '90+ mph shots' },
        { key: 'distance_per_game', label: 'Miles/GP', fmt: (v) => v.toFixed(2) },
        { key: 'distance_miles', label: 'Miles', fmt: fmt1 },
        { key: 'edge_oz_pct', label: 'OZ time', fmt: fmtPct },
        { key: 'edge_dz_pct', label: 'DZ time', fmt: fmtPct },
        { key: 'hd_sog', label: 'HD SOG' },
      ],
      special: [
        { key: 'toi_per_game_sec', label: 'TOI', fmt: fmtToi },
        { key: 'ev_toi_per_game', label: 'EV TOI', fmt: fmtToi },
        { key: 'pp_toi_per_game', label: 'PP TOI', fmt: fmtToi },
        { key: 'sh_toi_per_game', label: 'SH TOI', fmt: fmtToi },
        { key: 'pp_toi_pct', label: 'PP TOI%', fmt: fmtPct },
        { key: 'sh_toi_pct', label: 'SH TOI%', fmt: fmtPct },
        { key: 'shifts_per_game', label: 'Shifts/GP', fmt: fmt1 },
        { key: 'toi_per_shift', label: 'Sec/Shift', fmt: (v) => v.toFixed(0) },
        { key: 'pp_goals', label: 'PPG' },
        { key: 'pp_points', label: 'PPP' },
        { key: 'pp_points_per60', label: 'PPP/60', fmt: fmt1 },
        { key: 'sh_points', label: 'SHP' },
        { key: 'pk_goals_against_per60', label: 'PP GA/60 on ice', fmt: fmt1 },
        { key: 'fo_win_pct', label: 'FO%', fmt: fmtPct },
      ],
    }
    return [
      { key: 'name', label: 'Player', text: true },
      { key: 'team', label: 'Team', text: true },
      { key: 'position', label: 'Pos', text: true },
      { key: 'age', label: 'Age' },
      { key: 'games_played', label: 'GP' },
      ...stats[viewId].filter((c) => !isPast || !CURRENT_ONLY.has(c.key)),
    ]
  }, [meta, viewId, isPast])

  const onView = (id) => {
    setViewId(id)
    setSort({ key: VIEWS.find((v) => v.id === id).defaultSort, dir: 'desc' })
  }

  const visible = useMemo(() => {
    if (!allRows) return []
    const q = search.trim().toLowerCase()
    const filtered = allRows.filter(
      (r) =>
        r.games_played >= minGp &&
        (position === 'ALL' ||
          (position === 'F' ? r.position !== 'D' : r.position === position)) &&
        (team === 'ALL' || (r.team ?? '').split(',').includes(team)) &&
        (country === 'ALL' || r.birth_country === country) &&
        (ageMin === '' || (r.age != null && r.age >= Number(ageMin))) &&
        (ageMax === '' || (r.age != null && r.age <= Number(ageMax))) &&
        (!rookiesOnly || r.rookie) &&
        (viewId !== 'shootout' || r.so_attempts > 0 || r.ps_attempts > 0) &&
        (!q || r.name.toLowerCase().includes(q) || (r.team ?? '').toLowerCase().includes(q)),
    )
    const { key, dir } = sort
    const sign = dir === 'asc' ? 1 : -1
    return filtered.sort((a, b) => {
      const x = a[key]
      const y = b[key]
      if (x == null && y == null) return 0
      if (x == null) return 1 // nulls always last
      if (y == null) return -1
      return (typeof x === 'string' ? x.localeCompare(y) : x - y) * sign
    })
  }, [allRows, search, position, minGp, sort, team, country, ageMin, ageMax, rookiesOnly, viewId])

  const { rows: pageRows, offset, page, lastPage, setPage } = usePaging(visible, { resetKey: [viewId, sort, season, search, position, minGp, team, country, ageMin, ageMax, rookiesOnly] })

  const places = useMemo(() => placesFor(visible, sort.key), [visible, sort.key])
  // Moves since the last game day: only meaningful in the points ranking, and only for a season with game-by-game data.
  const moves = useMemo(() => (sort.key === 'points' && sort.dir === 'desc' ? rankChanges(visible, 'points', 'points_prev') : null), [visible, sort.key, sort.dir])

  const onSort = (col) =>
    setSort((s) =>
      s.key === col.key
        ? { key: col.key, dir: s.dir === 'desc' ? 'asc' : 'desc' }
        : { key: col.key, dir: col.text ? 'asc' : 'desc' },
    )

  if (error) return <PageShell embedded={embedded}><p className="status">Couldn't load stats: {error}</p></PageShell>
  if (!rows) return <PageShell embedded={embedded}><PageSkeleton /></PageShell>

  const seasonName = seasonLabel(season ?? meta?.season_id ?? '')

  return (
    <PageShell embedded={embedded}>
      <SeasonSwitch kind="skater" value={season} onChange={onSeason} />
      <header>
        <h1>Skater Stats <span>{meta || season ? seasonName : ''}</span></h1>
        <p>Every skater's season line, with pace and recent form.</p>
        <Note label="More detail">{isPast
            ? `Final regular-season totals for ${seasonName}. Pace, last-games form and expected goals are only kept for the current season.`
            : `Pace projects points over ${meta?.games_per_season ?? 84} games. L${meta?.recent_window ?? 10} Pace uses only each player's last ${meta?.recent_window ?? 10} games.`}</Note>
      </header>
      {maxGp < STABLE_GP && (
        <p className="notice">
          Early season: teams have played at most {maxGp} games, so pace projections are very
          noisy (shown dimmed). Players below {minGp} GP are hidden by default; lower Min GP to
          see everyone.
        </p>
      )}

      <div className="toolbar-row">
        <ViewMenu
          groups={VIEW_GROUPS.map((g) => ({
            label: g.title,
            views: VIEWS.filter((v) => g.ids.includes(v.id) && !(isPast && CURRENT_VIEWS.includes(v.id))),
          }))}
          activeId={viewId}
          onSelect={onView}
        />
        <RankBy
          options={(QUICK_RANK[viewId] ?? []).filter(([key]) => columns.some((c) => c.key === key)).map(([key, label]) => ({ key, label }))}
          sort={sort}
          onPick={(key) => onSort(columns.find((c) => c.key === key))}
        />
      </div>
      {viewId === 'possession' && <PossessionGuide />}
      <TabGuide id={viewId} />
      {view.note && <p className="view-note">{view.note}</p>}

      <FilterPanel
        count={(position !== 'ALL' ? 1 : 0) + (country !== 'ALL' ? 1 : 0) + (ageMin !== '' || ageMax !== '' ? 1 : 0) + (rookiesOnly ? 1 : 0) + (minGpInput != null ? 1 : 0)}
        onClear={() => { setPosition('ALL'); setCountry('ALL'); setAgeMin(''); setAgeMax(''); setRookiesOnly(false); setMinGpInput(null) }}
        main={<>
          <input type="search" placeholder="Search player or team" value={search} onChange={(e) => setSearch(e.target.value)} />
          <select value={team} onChange={(e) => setTeam(e.target.value)} aria-label="Team">
            <option value="ALL">All teams</option>
            {teamOptions.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        </>}
        extra={<>
          <select value={position} onChange={(e) => setPosition(e.target.value)}>
            <option value="ALL">All positions</option>
            <option value="F">Forwards</option>
            <option value="C">Centers</option>
            <option value="L">Left wings</option>
            <option value="R">Right wings</option>
            <option value="D">Defense</option>
          </select>
          <select value={country} onChange={(e) => setCountry(e.target.value)} aria-label="Country">
            <option value="ALL">All countries</option>
            {countryOptions.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          <label>
            Age
            <input type="number" min="16" max="50" placeholder="min" value={ageMin} onChange={(e) => setAgeMin(e.target.value)} />
            –
            <input type="number" min="16" max="50" placeholder="max" value={ageMax} onChange={(e) => setAgeMax(e.target.value)} />
          </label>
          <label className="inline-check">
            <input type="checkbox" checked={rookiesOnly} onChange={(e) => setRookiesOnly(e.target.checked)} />
            Rookies
          </label>
          <label>
            Min GP
            <input type="number" min="1" value={minGp} onChange={(e) => setMinGpInput(Math.max(1, Number(e.target.value) || 1))} />
          </label>
        </>}
        tail={<>
          {team !== 'ALL' && <button className="link-button" onClick={() => setTeam('ALL')}>Clear team</button>}
          <span className="count">{visible.length} players</span>
        </>}
      />

      <div className="table-wrap">
        <table className="board">
          <thead>
            <tr>
              {columns.map((c) => (
                <th
                  key={c.key}
                  className={(c.text ? 'left ' : '') + (PHONE_HIDDEN.has(c.key) ? 'hide-sm' : '')}
                  title={describe(c.label)}
                  onClick={() => onSort(c)}
                  aria-sort={
                    sort.key === c.key ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none'
                  }
                >
                  {c.label}
                  {sort.key === c.key && <i>{sort.dir === 'asc' ? ' ▲' : ' ▼'}</i>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {pageRows.map((r, i) => { const rankIndex = offset + i; return (
              <tr key={r.player_id}>
                {columns.map((c) => (
                  <td
                    key={c.key}
                    className={(c.text ? 'left ' : '') + (c.accent ? 'accent ' : '') + (c.lowIf?.(r) ? 'low ' : '') + (sort.key === c.key ? 'sorted ' : '') + (c.signed && r[c.key] != null ? (r[c.key] > 0 ? 'pos ' : r[c.key] < 0 ? 'neg ' : '') : '') + (c.tone && !c.lowIf?.(r) ? c.tone(r) + ' ' : '') + (PHONE_HIDDEN.has(c.key) ? 'hide-sm' : '')}
                    title={c.lowIf?.(r) ? 'Small sample: treat this pace with caution' : ({ pos: 'Hot: the recent pace is well above the season pace', neg: 'Cold: the recent pace is well below the season pace' })[c.tone?.(r)]}
                  >
                    {c.key === 'name' ? (
                      <span className="player-cell">
                        <RankBadge n={places[rankIndex].rank} tied={places[rankIndex].tied} />
                        {moves && <RankMove change={shownMove(moves[rankIndex], places[rankIndex].rank, r.points !== r.points_prev)} />}
                        <Avatar playerId={r.player_id} team={r.team} season={season ?? undefined} name={r.name} size={34} />
                        <Link to={`/player/${r.player_id}`}>{r.name}</Link>
                        {r.traded && <span className="badge" title="Played for more than one team this season">↔ traded</span>}
                        {r.games_out >= 2 && (
                          <span className="badge warn" title={`Not in the lineup for the team's last ${r.games_out} games (the NHL feed doesn't say why)${coverText(absentById.get(r.player_id)) ? `. ${coverText(absentById.get(r.player_id))}` : ''}`}>
                            out {r.games_out}
                          </span>
                        )}
                      </span>
                    ) : c.key === 'team' && r.team ? (
                      r.team.split(',').map((abbr, i) => (
                        <span key={abbr}>
                          {i > 0 && ' '}
                          <TeamLink abbrev={abbr} />
                        </span>
                      ))
                    ) : r[c.key] == null ? (
                      '–'
                    ) : c.fmt ? (
                      c.fmt(r[c.key])
                    ) : (
                      r[c.key]
                    )}
                  </td>
                ))}
              </tr>
            )})}
          </tbody>
        </table>
      </div>
      <Pager page={page} lastPage={lastPage} setPage={setPage} />
    </PageShell>
  )
}
