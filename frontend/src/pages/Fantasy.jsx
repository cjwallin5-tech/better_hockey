import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import PageTabs from '../components/PageTabs.jsx'
import FantasyWeek from '../components/FantasyWeek.jsx'
import GoalieStarts from '../components/GoalieStarts.jsx'
import WaiverWire from '../components/WaiverWire.jsx'
import LineupOptimizer from '../components/LineupOptimizer.jsx'
import MatchupProjector from '../components/MatchupProjector.jsx'
import DraftHelper from '../components/DraftHelper.jsx'
import MockDraft from '../components/MockDraft.jsx'
import PlayoffPlanner from '../components/PlayoffPlanner.jsx'
import { useAuth } from '../auth.js'
import PageShell from '../components/PageShell.jsx'
import { useTakenMarks, withMarks } from '../takenMarks.js'
import { syncPrefs, usePrefs } from '../prefs.js'
import { refresh as refreshLeagues, setActive as setActiveLeague, startLeagueRoster, fullOwnership, takenByOthers, useLeagues } from '../leagues.js'
import { useRoster } from '../roster.js'
import { markOwners } from '../searchOwners.js'
import RosterTools from '../components/RosterTools.jsx'
import { useLuck } from '../components/Luck.jsx'
import { useRoles } from '../components/Roles.jsx'
import { GOALIE_CATS, SCORING_PRESETS, SKATER_CATS } from '../fantasy.js'
import { useLeague, useScoring } from '../settings.js'
import PlayerValues from '../components/PlayerValues.jsx'
import FantasyStart from '../components/FantasyStart.jsx'
import MyWeek from '../components/MyWeek.jsx'
import FantasySummary from '../components/FantasySummary.jsx'
import RosterTables from '../components/RosterTables.jsx'
import { useRosterForm, useRosterWeek } from '../fantasyData.js'
import TradeAnalyzer from '../components/TradeAnalyzer.jsx'
import TradePartners from '../components/TradePartners.jsx'
import TradeIdeas from '../components/TradeIdeas.jsx'
import StreamingGoalies from '../components/StreamingGoalies.jsx'
import { GROUPS, PAST_WEIGHTS, cleanLeague, playerValues } from '../value.js'
import { categoryValues } from '../categories.js'
import { CATEGORY_PRESETS, GOALIE_CATEGORIES, SKATER_CATEGORIES } from '../categoryDefs.js'
import { Skeleton } from '../components/Skeleton.jsx'
import SignInPrompt from '../components/SignInPrompt.jsx'
import { getJson } from '../lists.js'
import NeedRoster from '../components/NeedRoster.jsx'
import Info from '../components/Info.jsx'
import Note from '../components/Note.jsx'


function ScoringSettings({ scoring, setScoring }) {
  const setCat = (key, value) => {
    const next = { ...scoring }
    if (value === '' || Number.isNaN(Number(value))) delete next[key]
    else next[key] = Number(value)
    setScoring(next)
  }
  const field = ([key, label]) => (
    <label key={key} className="scoring-field">
      <input type="number" step="any" value={scoring[key] ?? ''} placeholder="0" onChange={(e) => setCat(key, e.target.value)} />
      <span>{label}</span>
    </label>
  )
  return (
    <details className="scoring" open>
      <summary>League scoring</summary>
      <Note label="How scoring works">Points per stat, to match your league's rules. Leave a stat blank to ignore it. Negative values work (e.g. goals against).</Note>
      <div className="tabs" role="group" aria-label="Scoring presets">
        {Object.entries(SCORING_PRESETS).map(([name, preset]) => (
          <button key={name} onClick={() => setScoring(preset)}>{name}</button>
        ))}
      </div>
      <h3>Skaters</h3>
      <div className="scoring-grid">{SKATER_CATS.map(field)}</div>
      <h3>Goalies</h3>
      <div className="scoring-grid">{GOALIE_CATS.map(field)}</div>
    </details>
  )
}

/** A number box that lets you type through values outside the range (the "1" on the way to "14") and only saves in-range ones.
 *  What you typed is shown only while the saved value is still the one you started from, so a change made elsewhere (another
 *  league selected, a sync) is never hidden behind stale text. */
function NumberField({ value, min, max, onChange }) {
  const [draft, setDraft] = useState(null)   // { text, from }
  const shown = draft && draft.from === value ? draft.text : value
  return (
    <input
      type="number" min={min} max={max} value={shown}
      onChange={(e) => {
        const v = e.target.value
        setDraft({ text: v, from: draft?.from ?? value })
        const n = Number(v)
        if (v !== '' && Number.isFinite(n) && n >= min && n <= max) onChange(Math.round(n))
      }}
      onBlur={() => setDraft(null)}
    />
  )
}

const PAST_LABELS = { less: 'Less: this season counts more', default: 'Default', more: 'More: proven players count more' }

/** How much a player's last two seasons count against this season so far, for every value on this page. Saved to your account. */
function PastSeasons() {
  const { past, setPast } = usePrefs()
  return (
    <details className="scoring" open>
      <summary>Trust past seasons</summary>
      <Note label="How past seasons count">
        Early in a season a player's rate is pulled toward his own record from the last two seasons, worth {PAST_WEIGHTS.default} games by default. Less ({PAST_WEIGHTS.less} games)
        lets this season's production count for more, which helps players who are improving and hurts proven veterans: 25 games in, this season is about 56% of a player's
        rate instead of 38%. In a backtest on past seasons that was up to about 4% less accurate (under 2% for players over 30), so you trade some accuracy for it. More ({PAST_WEIGHTS.more} games) leans harder on
        track records and was within about 1 to 2% of the default. This changes every value, ranking and suggestion on the Fantasy page. Saved to your account.
      </Note>
      <div className="tabs" role="group" aria-label="Trust past seasons">
        {Object.keys(PAST_WEIGHTS).map((k) => (
          <button key={k} className={past === k ? 'on' : ''} onClick={() => setPast(k)}>{PAST_LABELS[k]}</button>
        ))}
      </div>
    </details>
  )
}

function LeagueSettings({ league, setLeague }) {
  const cfg = cleanLeague(league)
  const set = (patch) => setLeague({ ...cfg, ...patch })
  const toggle = (kind, key) => {
    const list = cfg.categories[kind]
    set({ categories: { ...cfg.categories, [kind]: list.includes(key) ? list.filter((k) => k !== key) : [...list, key] } })
  }
  const checks = (kind, defs) => (
    <div className="scoring-grid">
      {defs.map((d) => (
        <label key={d.key} className="scoring-field">
          <input type="checkbox" checked={cfg.categories[kind].includes(d.key)} onChange={() => toggle(kind, d.key)} />
          <span>{d.label}{d.sign < 0 ? ' (lower is better)' : ''}</span>
        </label>
      ))}
    </div>
  )
  return (
    <details className="scoring" open>
      <summary>League format and size</summary>
      <Note label="How values are worked out">
        Used for player values and the trade analyzer. Values are measured against the average regular at each position, or against the best free player once every team in your
        league has a roster entered. Saved to your account.
      </Note>
      <div className="tabs" role="group" aria-label="League format">
        <button className={cfg.format === 'points' ? 'on' : ''} onClick={() => set({ format: 'points' })}>Points league</button>
        <button className={cfg.format === 'categories' ? 'on' : ''} onClick={() => set({ format: 'categories' })}>Category league (head-to-head or roto)</button>
      </div>
      <div className="scoring-grid">
        <label className="scoring-field">
          <NumberField min={2} max={32} value={cfg.teams} onChange={(v) => set({ teams: v })} />
          <span>Teams</span>
        </label>
        {GROUPS.map((g) => (
          <label key={g} className="scoring-field">
            <NumberField min={0} max={10} value={cfg.slots[g]} onChange={(v) => set({ slots: { ...cfg.slots, [g]: v } })} />
            <span>{{ C: 'Center slots', L: 'Left wing slots', R: 'Right wing slots', D: 'Defense slots', G: 'Goalie slots' }[g]}</span>
          </label>
        ))}
      </div>
      {cfg.format === 'categories' && (
        <>
          <h3>Categories your league counts<Info label="Categories your league counts">Players are valued by how far above the rostered pool they are in each category you pick, added up (z-scores), over the
            rest of the season. Points-per-stat scoring doesn't apply in a category league.</Info></h3>
          <div className="tabs" role="group" aria-label="Category presets">
            {Object.entries(CATEGORY_PRESETS).map(([name, preset]) => (
              <button key={name} onClick={() => set({ categories: preset })}>{name}</button>
            ))}
          </div>
          <h3>Skaters</h3>
          {checks('skater', SKATER_CATEGORIES)}
          <h3>Goalies</h3>
          {checks('goalie', GOALIE_CATEGORIES)}
        </>
      )}
    </details>
  )
}

/** Says whose scoring and league settings the tab below is editing: the selected league's, or the account-wide ones. */
function SettingsNote({ source, leagueName }) {
  if (source === 'personal') return <p className="muted">These are your account-wide settings, used when no league is selected. Select a league above to give it settings of its own.</p>
  const text = {
    account: 'Until you change something here it uses your account-wide settings.',
    shared: 'It uses the settings its owner shared; change anything here and they become your own for this league.',
    own: 'These are your own settings for this league.',
  }[source]
  return <p className="notice">Settings for <strong>{leagueName}</strong>. {text} Your other leagues and your account-wide settings are not affected.</p>
}

/** Shown when a league is active but your team there still follows your personal roster: choose how it gets a roster of its own. */
function StartRoster({ leagueName, personalCount }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const start = async (mode) => {
    setBusy(true)
    setError(null)
    try {
      await startLeagueRoster(mode)
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }
  return (
    <div className="notice" role="group" aria-label={`Start a roster for ${leagueName}`}>
      <p>
        <strong>{leagueName}</strong> doesn't have its own roster yet, so it is showing your personal roster ({personalCount} {personalCount === 1 ? 'player' : 'players'}).
        Give it one of its own so changes here don't touch your other leagues.
      </p>
      <p>
        <button disabled={busy || personalCount === 0} onClick={() => start('copy')}>Copy my personal roster</button>{' '}
        <button disabled={busy} onClick={() => start('empty')}>Start empty</button>
      </p>
      {error && <p className="error">{error}</p>}
    </div>
  )
}

function FantasyPage({ embedded = false }) {
  const { list, togglePlayer, replacePlayers, source, personalCount } = useRoster()
  const [params, setParams] = useSearchParams()
  const { user, sync } = useAuth()
  const leagues = useLeagues()
  const leagueOwned = useMemo(() => takenByOthers(leagues.active), [leagues.active])
  const { marks, mark, unmark } = useTakenMarks(leagues.active?.id)
  const leagueTaken = useMemo(() => withMarks(leagueOwned, marks), [leagueOwned, marks])   // other teams' players plus ones you marked
  useEffect(() => { if (user) refreshLeagues() }, [user])
  useEffect(() => {
    if (!user) return undefined
    syncPrefs()                                   // your preferences and Taken marks come from your account
    const again = () => document.visibilityState === 'visible' && syncPrefs()   // and again when you come back to this tab
    document.addEventListener('visibilitychange', again)
    return () => document.removeEventListener('visibilitychange', again)
  }, [user])
  const { past } = usePrefs()   // other members' rosters change, so reload them when you come here
  const { scoring, setScoring, source: settingsSource, leagueName: settingsLeague } = useScoring()
  const { league, setLeague } = useLeague()
  const [extras, setExtras] = useState(null) // games left per team and each skater's record, for player values
  const [data, setData] = useState(null)
  const [kind, setKind] = useState('skater')
  const [query, setQuery] = useState('')
  const playerInfo = useMemo(() => {
    const m = new Map()
    for (const r of data?.skaters ?? []) m.set(r.player_id, { name: r.name, team: r.team, position: r.position, kind: 'skater' })
    for (const r of data?.goalies ?? []) m.set(r.player_id, { name: r.name, team: r.team, position: 'G', kind: 'goalie' })
    return m
  }, [data])
  const luck = useLuck(list.players.map((p) => p.id))
  const roles = useRoles(list.players.filter((p) => p.kind === 'skater').map((p) => p.id))
  const rosterIds = useMemo(() => list.players.map((p) => p.id), [list])
  const form = useRosterForm(rosterIds)
  const week = useRosterWeek(rosterIds)
  const goTab = (id) => { const next = new URLSearchParams(params); next.set('tab', id); setParams(next) }

  useEffect(() => {
    Promise.all([getJson('/api/skaters'), getJson('/api/goalies')])
      .then(([skaters, goalies]) => setData({ skaters, goalies: goalies.goalies }))
      .catch(() => setData({ skaters: [], goalies: [] }))
  }, [])

  useEffect(() => {
    Promise.all([fetch('/api/fantasy/games-left').then((r) => r.json()), fetch('/api/fantasy/priors').then((r) => r.json())])
      .then(([gl, pri]) => setExtras({ gamesLeft: gl.teams, gamesPerSeason: gl.games_per_season, priors: pri.players }))
      .catch(() => setExtras({ gamesLeft: {}, gamesPerSeason: 84, priors: {} })) // values still work, with rougher estimates
  }, [])

  // Value over replacement for every player, under your scoring and league (see value.js)
  const leagueCfg = useMemo(() => cleanLeague(league), [league])
  const ownership = useMemo(() => fullOwnership(leagues.active, leagueCfg.slots), [leagues.active, leagueCfg])   // null unless every team's roster is known
  const isCats = leagueCfg.format === 'categories'
  const values = useMemo(() => {
    if (!data || !extras) return null
    const args = { skaters: data.skaters, goalies: data.goalies, league, ownership, pastWeight: PAST_WEIGHTS[past], ...extras }
    return isCats ? categoryValues(args) : playerValues({ ...args, scoring })
  }, [data, extras, scoring, league, isCats, ownership, past])

  const taken = useMemo(() => new Set(list.players.map((p) => p.id)), [list])
  const matches = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q || !data) return []
    const pool = kind === 'goalie' ? data.goalies : data.skaters
    // players held by a league-mate are still offered (their roster may be out of date, or you may be after a trade) but come last, labelled
    return markOwners(pool.filter((r) => r.name.toLowerCase().includes(q) && !taken.has(r.player_id)), leagueOwned).slice(0, 8)
  }, [query, kind, data, taken, leagueOwned])

  const loadRoster = ({ players, scoring: sc }) => {
    replacePlayers(players)
    if (sc && Object.keys(sc).length) setScoring(sc)
    if (params.has('roster')) setParams({}, { replace: true }) // the link has done its job
  }

  const add = (r) => {
    togglePlayer({ id: r.player_id, kind, name: r.name })
    setQuery('')
  }
  const addValued = (r, k) => togglePlayer({ id: r.player_id, kind: k, name: r.name })

  const compareKind = list.players.some((p) => p.kind === 'skater') ? 'skater' : 'goalie'

  return (
    <PageShell embedded={embedded}>
      <header>
        {!embedded && <h1>Your fantasy team</h1>}
        <p>
          Track your fantasy players under your league's scoring.{' '}
          {source.kind === 'league'
            ? <>This is your roster for <Link to={`/league/${source.id}`}>{source.name}</Link>; choose League: None to see your personal roster. It is saved to your account.</>
            : user ? <>Synced to your account ({user.email}).</> : <>The roster is saved in this browser only. <Link to="/account">Log in</Link> to sync it across devices.</>}
        </p>
      </header>

      <div className="tabs" role="tablist">
        <button role="tab" aria-selected={kind === 'skater'} className={kind === 'skater' ? 'on' : ''} onClick={() => setKind('skater')}>Skaters</button>
        <button role="tab" aria-selected={kind === 'goalie'} className={kind === 'goalie' ? 'on' : ''} onClick={() => setKind('goalie')}>Goalies</button>
      </div>
      <div className="picker">
        <div className="search-box">
          <input
            type="search"
            placeholder={`Add a ${kind}…`}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {matches.length > 0 && (
            <ul className="results">
              {matches.map((m) => (
                <li key={m.player_id}>
                  <button onClick={() => add(m)} title={m.ownedBy ? `On ${m.ownedBy} in ${leagues.active?.name ?? 'your league'}` : undefined}>
                    <span className="who">{m.name}{m.ownedBy && <> <span className="badge warn">on {m.ownedBy}</span></>}</span>
                    <span>{m.team} · {kind === 'goalie' ? 'G' : m.position}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {source.kind === 'personal' && source.needsStart && <StartRoster leagueName={source.leagueName} personalCount={personalCount} />}

      {leagues.signedIn && (
        <p className="sub">
          {leagues.leagues.length > 0 ? (
            <>
              League:{' '}
              <select value={leagues.activeId ?? ''} onChange={(e) => setActiveLeague(e.target.value ? Number(e.target.value) : null)} aria-label="Active league">
                <option value="">None</option>
                {leagues.leagues.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
              </select>{' '}
              {leagues.active ? <>Other teams' rosters make the waiver wire exact. <Link to={`/league/${leagues.active.id}`}>Open league</Link>.</> : null}{' '}
              <Link to="/fantasy?section=leagues">All leagues</Link>
            </>
          ) : <>Playing in a league with friends? <Link to="/fantasy?section=leagues">Start or join one</Link> so the waiver wire knows who is available.</>}
        </p>
      )}

      {sync === 'conflict' && <p className="notice">Your account has a different roster than this browser. <Link to="/account">Choose which to keep →</Link></p>}

      <RosterTools only="banner" shared={params.get('roster')} onLoad={loadRoster} />

      <FantasySummary players={list.players} data={data} values={values} isCats={isCats} scoring={scoring} luck={luck} week={week} />

      <PageTabs
        tabs={[
          {
            id: 'overview',
            group: 'Week',
            label: 'My week',
            content: list.players.length === 0
              ? <FantasyStart values={values} info={playerInfo} onAdd={(id) => { const i = playerInfo.get(id); togglePlayer({ id, kind: i.kind, name: i.name }) }} />
              : <MyWeek players={list.players} data={data} priors={extras?.priors} values={values} scoring={scoring} league={leagueCfg} taken={leagueTaken} leagueKnown={Boolean(leagues.active)} marks={marks} onMark={mark} onUnmark={unmark} info={playerInfo} week={week} luck={luck} goTab={goTab} leagueTeams={(leagues.active?.teams ?? []).filter((t) => !t.mine)} leagueName={leagues.active?.name} />,
          },
          {
            id: 'roster',
            group: 'Team',
            label: `Roster${list.players.length ? ` (${list.players.length})` : ''}`,
            content: (
              <>
              {list.players.length === 0 && (
                <FantasyStart values={values} info={playerInfo} onAdd={(id) => { const i = playerInfo.get(id); togglePlayer({ id, kind: i.kind, name: i.name }) }} />
              )}
              {list.players.length > 0 && !data && <Skeleton />}

              {data && <RosterTables data={data} players={list.players} values={values} isCats={isCats} scoring={scoring} luck={luck} roles={roles} form={form} onRemove={togglePlayer} />}
              {list.players.length > 1 && (
                <p><Link to={`/compare?ids=${list.players.filter((p) => p.kind === compareKind).slice(0, 3).map((p) => p.id).join(',')}`}>Compare your players →</Link></p>
              )}
              </>
            ),
          },
          {
            id: 'week',
            group: 'Week',
            label: 'Schedule',
            content: list.players.length > 0 ? <><GoalieStarts players={list.players} /><FantasyWeek players={list.players} /></> : <NeedRoster what="see their games this week" />,
          },
          {
            id: 'lineup',
            group: 'Week',
            label: 'Lineup optimizer',
            content: values ? <LineupOptimizer players={list.players} values={values} scoring={scoring} league={leagueCfg} /> : <Skeleton />,
          },
          {
            id: 'playoffs',
            group: 'Team',
            label: 'Playoff weeks',
            content: values ? <PlayoffPlanner players={list.players} values={values} scoring={scoring} league={leagueCfg} /> : <Skeleton />,
          },
          {
            id: 'versus',
            group: 'Week',
            label: 'Matchup projector',
            content: values && data ? <MatchupProjector data={data} players={list.players} values={values} scoring={scoring} league={leagueCfg} leagueTeams={(leagues.active?.teams ?? []).filter((t) => !t.mine)} leagueName={leagues.active?.name} /> : <Skeleton />,
          },
          {
            id: 'draft',
            group: 'Draft',
            label: 'Draft helper',
            content: values && data ? <DraftHelper data={data} values={values} league={leagueCfg} roster={list.players} /> : <Skeleton />,
          },
          {
            id: 'mock',
            group: 'Draft',
            label: 'Mock draft',
            content: values && data ? <MockDraft data={data} values={values} league={leagueCfg} /> : <Skeleton />,
          },
          {
            id: 'pickups',
            group: 'Pickups',
            label: 'Waiver wire',
            content: data ? (
              <>
                <div className="tabs" role="tablist">
                  <button role="tab" aria-selected={kind === 'skater'} className={kind === 'skater' ? 'on' : ''} onClick={() => setKind('skater')}>Skaters</button>
                  <button role="tab" aria-selected={kind === 'goalie'} className={kind === 'goalie' ? 'on' : ''} onClick={() => setKind('goalie')}>Goalies</button>
                </div>
                <WaiverWire data={data} kind={kind} values={values} rosterIds={taken} league={leagueCfg} taken={leagueTaken} leagueKnown={Boolean(leagues.active)} marks={marks} onMark={mark} onUnmark={unmark} leagueName={leagues.active?.name} onAdd={addValued} />
              </>
            ) : <Skeleton />,
          },
          {
            id: 'stream',
            group: 'Pickups',
            label: 'Streaming goalies',
            content: <StreamingGoalies scoring={scoring} categories={isCats ? leagueCfg.categories : null} rosterIds={taken} onAdd={addValued} />,
          },
          {
            id: 'values',
            group: 'Draft',
            label: 'Player values',
            content: values ? <PlayerValues data={data} values={values} rosterIds={taken} onAdd={addValued} categories={isCats ? leagueCfg.categories : null} /> : <Skeleton />,
          },
          {
            id: 'ideas',
            group: 'Trades',
            label: 'Trade ideas',
            content: values ? <TradeIdeas data={data} values={values} roster={list.players} /> : <Skeleton />,
          },
          {
            id: 'trade',
            group: 'Trades',
            label: 'Trade analyzer',
            content: values ? <TradeAnalyzer data={data} values={values} roster={list.players} categories={isCats ? leagueCfg.categories : null} /> : <Skeleton />,
          },
          {
            id: 'partners',
            group: 'Trades',
            label: 'Trade partners',
            content: values && data ? <TradePartners league={leagues.active} roster={list.players} values={values} info={playerInfo} slots={leagueCfg.slots} isCats={isCats} /> : <Skeleton />,
          },
          {
            id: 'settings',
            group: 'Team',
            label: 'Scoring & backup',
            content: (
              <>
                <SettingsNote source={settingsSource} leagueName={settingsLeague} />
                {isCats ? <p className="notice">Your league counts categories, so points-per-stat scoring doesn't apply. Switch to a points league below to use it.</p> : <ScoringSettings scoring={scoring} setScoring={setScoring} />}
                <LeagueSettings league={league} setLeague={setLeague} />
                <PastSeasons />
                <RosterTools only="buttons" players={list.players} scoring={scoring} onLoad={loadRoster} />
              </>
            ),
          },
        ]}
      />
    </PageShell>
  )
}

/** Fantasy is an account feature: signed out, this page asks you to log in (a signed-in roster is saved to the account and synced). */
export default function Fantasy({ embedded = false }) {
  const { user, ready } = useAuth()
  if (!ready) return <PageShell embedded={embedded}><Skeleton /></PageShell>
  if (!user) {
    return (
      <PageShell embedded={embedded}>
        <header>{!embedded && <h1>Your fantasy team</h1>}<p>Track your fantasy players under your league's scoring.</p></header>
        <SignInPrompt lead="Your roster, lineup optimizer, waiver wire, draft helper and matchup tools are saved to a free account, so they follow you to any device and power your daily email." />
      </PageShell>
    )
  }
  return <FantasyPage embedded={embedded} />
}
