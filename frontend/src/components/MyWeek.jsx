import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { buildEntries, optimize } from '../lineup.js'
import { teamWeek, winChance } from '../h2h.js'
import { alertPlayers } from './FantasySummary.jsx'
import { luckSummary } from './Luck.jsx'
import { useLeagueLuck } from './TradeIdeas.jsx'
import { tradeIdeas } from '../tradeIdeas.js'
import { waiverRows } from '../waiver.js'
import { addDrops, fillGaps, rising, rosterGaps, routine } from '../weekPlan.js'
import { absenceOf, coverText, useAbsences } from '../absences.js'
import { dayName } from '../format.js'
import { readOpponent, saveOpponent } from '../opponent.js'
import { downYear } from '../downYear.js'
import Info from './Info.jsx'
import { RoleBadge } from './Roles.jsx'

const ok = (r) => (r.ok ? r.json() : null)
const link = (p) => `/${p.kind === 'goalie' || p.position === 'G' ? 'goalie' : 'player'}/${p.id}`

/** One step of the weekly routine: a number, a heading, the result, and a button into the full tool. */
function Step({ id, n, title, status, tab, label, goTab, children }) {
  return (
    <section className="week-step" id={`week-step-${id}`}>
      <header>
        <span className="week-step-n">{String(n).padStart(2, '0')}</span>
        <h3>{title}</h3>
        <span className="muted week-step-status">{status}</span>
      </header>
      <div className="week-step-body">{children}</div>
      {tab && <button type="button" className="week-step-link" onClick={() => goTab(tab)}>{label} <span aria-hidden="true">→</span></button>}
    </section>
  )
}

/**
 * The page you open on game day: your week as one routine instead of six tools. It walks through who needs a look, who to start today,
 * how the matchup stands, which pickups beat what you hold, and whether a trade is worth making, and links each step to its full tab.
 * players: your roster; data: { skaters, goalies }; values: the Map from value.js / categories.js; league: the cleaned league;
 * taken: Map of players held in your league (or null); leagueTeams: the other teams in your league; week: /api/fantasy/week for your roster;
 * luck: your roster's luck rows.
 */
export default function MyWeek({ players, data, priors, values, scoring, league, taken, leagueKnown = false, marks = new Map(), onMark, onUnmark, info, week, luck, goTab, leagueTeams = [], leagueName = '' }) {
  const isCats = league.format === 'categories'
  const [opp, setOppState] = useState(readOpponent)
  const setOpp = (next) => { setOppState(next); saveOpponent(next) }
  const [state, setState] = useState({ key: null, week: null, streaming: null })
  const absences = useAbsences()
  const leagueLuck = useLeagueLuck()
  const rosterSet = useMemo(() => new Set(players.map((p) => p.id)), [players])

  // one fetch of the next 7 days for your players and the opponent's, shared by the lineup and the matchup
  const oppIds = isCats ? [] : opp.players.map((p) => p.id)
  const key = [...players.map((p) => p.id), '|', ...oppIds].join(',')
  const anyGoalie = players.some((p) => p.kind === 'goalie') || opp.players.some((p) => p.kind === 'goalie')
  useEffect(() => {
    if (players.length === 0) return undefined
    let ignore = false
    const ids = [...new Set([...players.map((p) => p.id), ...oppIds])].join(',')
    Promise.all([
      fetch(`/api/fantasy/week?ids=${ids}&days=7`).then(ok).catch(() => null),
      anyGoalie ? fetch('/api/streaming/goalies?days=7').then(ok).catch(() => null) : null,
    ]).then(([w, streaming]) => !ignore && setState({ key, week: w, streaming }))
    return () => { ignore = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, anyGoalie])
  const ready = state.key === key && state.week

  const build = (roster) => buildEntries({ roster, week: state.week.players, streaming: state.streaming?.goalies, values, scoring, isCats })
  const lineup = useMemo(() => {
    if (!ready) return null
    const entries = build(players)
    return { entries, plan: optimize({ entries, slots: league.slots, mode: 'daily' }) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, state, players, values, scoring, isCats, league.slots])
  const versus = useMemo(() => {
    if (!ready || isCats || opp.players.length === 0) return null
    const mine = build(players)
    const theirs = build(opp.players)
    const dates = [...new Set([...mine, ...theirs].flatMap((e) => e.games.map((g) => g.date)))].sort()
    const a = teamWeek({ entries: mine, slots: league.slots, mode: 'daily', scoring, dates })
    const b = teamWeek({ entries: theirs, slots: league.slots, mode: 'daily', scoring, dates })
    return { mine: a, theirs: b, chance: winChance(a, b), dates }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, state, players, opp.players, values, scoring, isCats, league.slots])

  // players scoring far below their own record, which the values still lean toward (see downYear.js)
  const skaterRows = useMemo(() => new Map((data?.skaters ?? []).map((r) => [r.player_id, r])), [data])
  const down = (id) => downYear(skaterRows.get(id), priors?.[id])
  const DownTag = ({ id }) => {
    const d = down(id)
    return d ? <span className="badge warn" title={`Scoring ${d.now.toFixed(2)} points a game this season against ${d.record.toFixed(2)} over his last two. His value still leans on that record, so check why before you rely on him.`}>down this year</span> : null
  }
  // who has moved up the power play or is getting more ice time lately (fails quietly: the rest of the page works without it)
  const [roles, setRoles] = useState(null)
  useEffect(() => {
    let ignore = false
    fetch('/api/roles/changes?dir=up&window=5&limit=200').then(ok).catch(() => null)
      .then((r) => !ignore && setRoles(new Map((r?.rows ?? []).map((x) => [x.player_id, x]))))
    return () => { ignore = true }
  }, [])
  const TakenButton = ({ id, name }) => (onMark
    ? <button type="button" className="link-button" title="Taken in your real league: stop suggesting him" onClick={() => onMark(id, name)}>Taken</button>
    : null)
  const gaps = useMemo(() => (values ? rosterGaps({ roster: players, values, slots: league.slots }) : null), [values, players, league.slots])
  const [fills, moves] = useMemo(() => {
    if (!values || !data || !gaps) return [null, null]
    const base = { values, roles: new Map(), luck: new Map(), schedule: new Map(), roster: rosterSet, league, taken, sort: 'value', filters: { hideHurt: true, hideTaken: true } }
    const candidates = [...waiverRows({ ...base, kind: 'skater', players: data.skaters }).slice(0, 25), ...waiverRows({ ...base, kind: 'goalie', players: data.goalies }).slice(0, 8)]
      .sort((a, b) => b.value - a.value)
    return [fillGaps({ open: gaps.open, candidates }), addDrops({ roster: players, values, candidates })]
  }, [values, data, rosterSet, league, taken, players, gaps])
  const trending = useMemo(() => {
    if (!values || !data || !roles || !fills || !moves) return null
    const base = { values, roles, luck: new Map(), schedule: new Map(), roster: rosterSet, league, taken, sort: 'role', filters: { hideHurt: true, hideTaken: true } }
    const already = new Set([...fills.map((f) => f.id), ...moves.map((m) => m.add.id)])
    return rising({ rows: waiverRows({ ...base, kind: 'skater', players: data.skaters }), exclude: already })
  }, [values, data, roles, fills, moves, rosterSet, league, taken])

  const idea = useMemo(() => {
    if (!leagueLuck || !values || !luck) return undefined
    const merged = new Map(leagueLuck)
    for (const [kind, goalie] of [['skaters', false], ['goalies', true]]) {
      for (const [id, row] of Object.entries(luck?.[kind] ?? {})) merged.set(Number(id), luckSummary(row, goalie))
    }
    return tradeIdeas({ values, luck: merged, roster: rosterSet, limit: 1 }).sell[0] ?? null
  }, [leagueLuck, values, luck, rosterSet])

  const alerts = alertPlayers(week, players)
  const name = (id) => info.get(id)?.name ?? `#${id}`
  const today = lineup?.plan.dates[0]
  const sortedEntries = lineup ? [...lineup.entries].sort((a, b) => (lineup.plan.byPlayer.get(b.id)?.score ?? 0) - (lineup.plan.byPlayer.get(a.id)?.score ?? 0)) : []
  const start = today ? sortedEntries.filter((e) => lineup.plan.starts.get(today)?.has(e.id)) : []
  const sit = today ? sortedEntries.filter((e) => e.games.some((g) => g.date === today) && !lineup.plan.starts.get(today)?.has(e.id)) : []
  const unit = isCats ? 'z' : 'pts'
  const clamp = (c) => (c <= 0 ? '<1%' : c >= 100 ? '>99%' : `${c}%`)
  const chance = versus ? Math.round(versus.chance * 100) : null
  const oppName = opp.name.trim() || 'your opponent'

  const steps = routine({
    alerts: week ? alerts.length : 0, gaps: gaps?.total ?? 0, benchToday: sit.length, hasOpponent: !isCats && opp.players.length > 0, chance: versus?.chance ?? null,
    moves: (fills?.length ?? 0) + (moves?.length ?? 0), idea: !!idea,
  })
  const status = Object.fromEntries(steps.map((s) => [s.id, s.note]))
  const jump = (id) => document.getElementById(`week-step-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })

  return (
    <section className="my-week">
      <h2>
        Your week
        <Info label="Your week">The routine for a fantasy week, in order. Each step shows what matters now from the tool behind it: roster problems, who to start today,
          your matchup, pickups that beat a player you hold, and a trade idea. Open a step's full tab for the details. Nothing here can see injuries, only recent games
          missed, so check the news before you lock a lineup.</Info>
      </h2>
      <ol className="week-checklist" aria-label="Weekly routine">
        {steps.map((s, i) => (
          <li key={s.id}>
            <button type="button" onClick={() => jump(s.id)}>
              <span className={`week-dot${s.done === true ? ' done' : s.done === false ? ' todo' : ''}`} aria-hidden="true" />
              <strong>{i + 1}. {s.title}</strong>
              <small>{s.note}</small>
            </button>
          </li>
        ))}
      </ol>

      <div className="week-steps">
        <Step id="roster" n={1} title="Check your roster" status={status.roster} tab="week" label="Open the schedule" goTab={goTab}>
          {gaps && gaps.total > 0 && (
            <div className="notice" role="group" aria-label="Open starting slots">
              <p>
                <strong>You need {gaps.total} more {gaps.total === 1 ? 'starter' : 'starters'}.</strong>{' '}
                Your league starts {Object.entries(league.slots).filter(([, n]) => n > 0).map(([g, n]) => `${n} ${g}`).join(', ')}, and you have{' '}
                {Object.entries(league.slots).filter(([, n]) => n > 0).map(([g]) => `${gaps.held[g] ?? 0} ${g}`).join(', ')}.
                Open: <strong>{Object.entries(gaps.open).map(([g, n]) => `${n} ${g}`).join(', ')}</strong>.
              </p>
              {fills && fills.length === 0 && (
                <p className="muted">No free player at those positions is above the baseline (the average regular) right now, so there is nobody worth suggesting for them.</p>
              )}
              {fills && fills.length > 0 && (
                <p className="muted">Best free players for those slots: {fills.map((f) => `${f.name} (${f.position}, ${f.value.toFixed(1)})`).join(', ')}. The pickups step below has them.</p>
              )}
            </div>
          )}
          {!week ? <div style={{ minHeight: 100 }}><p className="muted">Checking your lineup…</p></div> : alerts.length === 0 ? (
            gaps?.total > 0 ? null : <p className="glance-ok">Everyone on your roster is in their team's lineup.</p>
          ) : (
            <ul className="week-rows">
              {alerts.slice(0, 5).map((p) => {
                const w = week.players[p.id]
                return (
                  <li key={p.id}>
                    <span>
                      <Link to={link(p)}>{p.name}</Link>
                      <small>{[w.games_out >= 1 ? `Out of the last ${w.games_out} ${w.team} ${w.games_out === 1 ? 'game' : 'games'}` : 'Changed teams this season', coverText(absenceOf(absences, p.id))].filter(Boolean).join('. ')}</small>
                    </span>
                  </li>
                )
              })}
            </ul>
          )}
        </Step>

        <Step id="lineup" n={2} title="Set your lineup" status={status.lineup} tab="lineup" label="Open the lineup optimizer" goTab={goTab}>
          {!ready ? <div style={{ minHeight: 60 }}><p className="muted">Working out your best lineup…</p></div> : !today ? <p className="muted">None of your players has a game in the next 7 days.</p> : (
            <>
              <p>
                {dayName(today)}: start <strong>{start.map((e) => e.name).join(', ') || 'nobody'}</strong>
                {sit.length > 0 && <>; sit <strong>{sit.map((e) => e.name).join(', ')}</strong></>}.
              </p>
              <p className="muted">Expected over the next 7 days: {lineup.plan.total.toFixed(1)} {unit} with daily changes.</p>
            </>
          )}
        </Step>

        <Step id="matchup" n={3} title="Size up your matchup" status={status.matchup} tab="versus" label="Open the matchup projector" goTab={goTab}>
          {isCats ? (
            <p className="muted">The matchup projector handles points leagues only; your league counts categories.</p>
          ) : (
            <>
              {leagueTeams.length > 0 && (
                <div className="h2h-picks">
                  <label className="h2h-pick">This week's opponent
                    <select value="" onChange={(e) => { const t = leagueTeams.find((x) => String(x.id) === e.target.value); if (t) setOpp({ name: t.name, players: t.players }) }}>
                      <option value="">{opp.name ? `${opp.name} (change)` : `Choose a team from ${leagueName || 'your league'}…`}</option>
                      {leagueTeams.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.players.length} players)</option>)}
                    </select>
                  </label>
                </div>
              )}
              {opp.players.length === 0 ? (
                <p className="muted">{leagueTeams.length > 0 ? 'Choose who you play this week to see the projection.' : 'Enter your opponent\'s roster in the matchup projector to see the projection.'}</p>
              ) : !ready ? <p className="muted">Projecting the week…</p> : !versus || versus.dates.length === 0 ? (
                <p className="muted">Neither team has a game in the next 7 days.</p>
              ) : (
                <>
                  <p>
                    <strong className="accent">You {clamp(chance)}</strong> to beat {oppName}: projected {versus.mine.total.toFixed(1)} to {versus.theirs.total.toFixed(1)}
                    {' '}({versus.mine.total >= versus.theirs.total ? 'you lead by' : 'they lead by'} {Math.abs(versus.mine.total - versus.theirs.total).toFixed(1)}).
                  </p>
                  <p className="muted">Your biggest contributors: {versus.mine.starters.slice(0, 4).map((s) => `${s.name} ${s.score.toFixed(1)}`).join(', ') || 'none'}.</p>
                </>
              )}
            </>
          )}
        </Step>

        <Step id="pickups" n={4} title="Look at pickups" status={status.pickups} tab="pickups" label="Open the waiver wire" goTab={goTab}>
          {!leagueKnown && (
            <div className="week-note">
              {marks.size > 0 ? 'Best players by value, except the ones you marked taken' : 'Best players by value, taken or not'}
              <Info label="Who is taken">The site can only see who owns whom in a league set up here with your league mates' rosters. Without one, these are the best players regardless of owner, so some may already be on another team in your real league. Use Taken on a player who is gone in your league and he stops appearing (kept in this browser).</Info>
            </div>
          )}
          {marks.size > 0 && (
            <p className="muted">
              Marked taken: {[...marks].map(([id, n]) => <span key={id} style={{ marginRight: 10, whiteSpace: 'nowrap' }}>{n} <button type="button" className="link-button" onClick={() => onUnmark(id)}>Undo</button></span>)}
            </p>
          )}
          {!moves ? <div style={{ minHeight: 270 }}><p className="muted">Ranking free players…</p></div> : moves.length === 0 && fills.length === 0 ? <p className="muted">Nobody on the wire is a real upgrade on a player you hold.</p> : (
            <ul className="week-rows">
              {fills.map((f) => (
                <li key={`fill-${f.id}`}>
                  <span>
                    <span className="muted">Add</span> <Link to={link({ id: f.id, position: f.position })}>{f.name}</Link>
                    <DownTag id={f.id} />
                    <small>{f.position} · {f.team}, fills an open {f.group} slot</small>
                    <TakenButton id={f.id} name={f.name} />
                  </span>
                  <strong className="glance-num" title="Value over the baseline (the average regular at the position) for the rest of the season">{f.value.toFixed(1)}</strong>
                </li>
              ))}
              {moves.map((m) => (
                <li key={m.add.id}>
                  <span>
                    <span className="muted">Add</span> <Link to={link({ id: m.add.id, position: m.add.position })}>{m.add.name}</Link>
                    <span className="muted">, drop</span> <Link to={link(m.drop)}>{m.drop.name}</Link>
                    <DownTag id={m.add.id} />
                    <small>{m.add.position} · {m.add.team}, {m.add.value.toFixed(1)} against {m.drop.value.toFixed(1)}</small>
                    <TakenButton id={m.add.id} name={m.add.name} />
                  </span>
                  <strong className="glance-num" title="Value gained at that position over the rest of the season">+{m.gain.toFixed(1)}</strong>
                </li>
              ))}
            </ul>
          )}
          {trending && trending.length > 0 && (
            <>
              <h4 className="week-sub">
                Trending up
                <Info label="Trending up">Free players who have just moved up the power play or are getting more even-strength ice time, biggest move first, and only if they are above the baseline.
                  A bigger role is a lead, not a forecast: in a backtest, a hot scoring stretch did not predict the rest of a season, and role moves could not be tested, so this list does not change the picks above.</Info>
              </h4>
              <ul className="week-rows">
                {trending.map((r) => (
                  <li key={`rise-${r.id}`}>
                    <span>
                      <Link to={link({ id: r.id, position: r.position })}>{r.name}</Link> <RoleBadge row={r.role} />
                      <DownTag id={r.id} />
                      <small>{r.position} · {r.team}</small>
                      <TakenButton id={r.id} name={r.name} />
                    </span>
                    <strong className="glance-num" title="Value over the baseline (the average regular at the position) for the rest of the season">{r.value.toFixed(1)}</strong>
                  </li>
                ))}
              </ul>
            </>
          )}
        </Step>

        <Step id="trades" n={5} title="Consider a trade" status={status.trades} tab="ideas" label="More trade ideas" goTab={goTab}>
          {idea === undefined ? <p className="muted">Looking for a swap…</p> : idea === null ? (
            <p className="muted">None of your players is running hot enough to sell high.</p>
          ) : (
            <>
              <p>
                <strong>Sell {name(idea.id)}</strong>, scoring above what their shots support.
                {idea.targets[0] ? <> Swap for <strong>{name(idea.targets[0].id)}</strong>, who is running cold at a similar value.</> : ' No cold player of similar value to swap for yet.'}
              </p>
              {idea.targets[0] && <Link className="glance-cta" to={`/fantasy?tab=trade&give=${idea.id}&get=${idea.targets[0].id}`}>Analyze this trade</Link>}
            </>
          )}
        </Step>
      </div>
    </section>
  )
}
