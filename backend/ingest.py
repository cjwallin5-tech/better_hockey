"""Pull skater stats from the NHL APIs into Postgres. Safe to re-run (upserts)."""
import json
import sys
import time
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
import requests

import config
import corsi
import edge
import era
import html_shifts
import internationals
import oldgames
import prospects as prospectlib
import nhle
import records
import shots as shotlib
import sweaters

FINAL_STATES = ('OFF', 'FINAL')

session = requests.Session()


PAGE_SIZE = 100  # the NHL stats API caps every response at 100 rows, whatever `limit` says (limit=-1 used to mean all)


def _page_sort(url, params):
    """A sort with a unique tie-breaker, so paging neither repeats nor skips rows."""
    game = str(params.get("isGame", "")).lower() == "true"
    if url.endswith("/shiftcharts"):
        keys = ["id"]
    elif "/team/" in url:
        keys = ["gameId", "teamId"] if game else ["teamId"]
    else:
        keys = ["gameId", "playerId"] if game else ["playerId"]
    return json.dumps([{"property": k, "direction": "ASC"} for k in keys])


def get_json(url, **params):
    """GET json. A stats-API call that asks for everything (limit=-1) and comes back truncated is re-read in pages."""
    data = _get_json_once(url, **params)
    if params.get("limit") != -1 or not isinstance(data, dict):
        return data
    rows, total = data.get("data"), data.get("total")
    if not isinstance(rows, list) or not isinstance(total, int) or total <= len(rows):
        return data
    params = {**params, "limit": PAGE_SIZE, "sort": params.get("sort") or _page_sort(url, params)}
    rows = []
    for start in range(0, total, PAGE_SIZE):
        page = _get_json_once(url, start=start, **params)
        rows += page["data"]
        if not page["data"]:
            break
    if len(rows) != total:
        # Rows were added or dropped while paging (a game ending mid-run). Better a loud log than silently short data.
        print(f"warning: {url} paged {len(rows)} rows, expected {total}")
    return {**data, "data": rows, "total": total}


def _get_json_once(url, **params):
    for attempt in range(8):
        try:
            r = session.get(url, params=params, timeout=60)
        except (requests.Timeout, requests.ConnectionError):
            # The NHL APIs time out now and then (this is what killed a nightly run); back off and retry.
            if attempt == 7:
                raise
            time.sleep(min(5 * 2 ** attempt, 60))
            continue
        if r.status_code == 429 or r.status_code >= 500:  # rate limited or flaky: honor Retry-After, else back off
            time.sleep(float(r.headers.get("Retry-After", min(5 * 2 ** attempt, 120))))
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()


def fetch_report(report):
    data = get_json(
        f"{config.STATS_API}/skater/{report}",
        limit=-1,
        cayenneExp=f"seasonId={config.SEASON_ID} and gameTypeId={config.GAME_TYPE}",
    )
    return {row["playerId"]: row for row in data["data"]}


# Extra season-level stats, one NHL stats-API report each: (column, report, field, SQL type).
# Columns are created on demand, so adding a stat is a one-line change here.
EXTRA_STATS = [
    # summary
    ("fo_win_pct", "summary", "faceoffWinPct", "REAL"),
    ("shooting_pct", "summary", "shootingPct", "REAL"),
    ("game_winning_goals", "summary", "gameWinningGoals", "INTEGER"),
    ("ev_points", "summary", "evPoints", "INTEGER"),
    ("pp_goals", "summary", "ppGoals", "INTEGER"),
    ("pp_points", "summary", "ppPoints", "INTEGER"),
    ("sh_points", "summary", "shPoints", "INTEGER"),
    # bio (one request covers every skater)
    ("birth_date", "bios", "birthDate", "DATE"),
    ("birth_country", "bios", "nationalityCode", "TEXT"),
    ("height_in", "bios", "height", "INTEGER"),
    ("weight_lb", "bios", "weight", "INTEGER"),
    ("shoots", "bios", "shootsCatches", "TEXT"),
    ("draft_year", "bios", "draftYear", "INTEGER"),
    ("draft_overall", "bios", "draftOverall", "INTEGER"),
    ("first_nhl_season", "bios", "firstSeasonForGameType", "INTEGER"),
    # 5v5 shot attempts: SAT = Corsi, USAT = Fenwick
    ("sat_for", "summaryshooting", "satFor", "INTEGER"),
    ("sat_against", "summaryshooting", "satAgainst", "INTEGER"),
    ("sat_rel", "summaryshooting", "satRelative", "REAL"),
    ("usat_for", "summaryshooting", "usatFor", "INTEGER"),
    ("usat_against", "summaryshooting", "usatAgainst", "INTEGER"),
    ("usat_rel", "summaryshooting", "usatRelative", "REAL"),
    ("toi_5v5_per_game", "summaryshooting", "timeOnIcePerGame5v5", "REAL"),
    ("sat_pct", "percentages", "satPercentage", "REAL"),
    ("usat_pct", "percentages", "usatPercentage", "REAL"),
    ("zone_start_pct_5v5", "percentages", "zoneStartPct5v5", "REAL"),
    ("pdo_5v5", "percentages", "skaterShootingPlusSavePct5v5", "REAL"),
    # even-strength goals while on the ice
    ("ev_goals_for", "goalsForAgainst", "evenStrengthGoalsFor", "INTEGER"),
    ("ev_goals_against", "goalsForAgainst", "evenStrengthGoalsAgainst", "INTEGER"),
    ("ev_goals_for_pct", "goalsForAgainst", "evenStrengthGoalsForPct", "REAL"),
    # ice time by situation
    ("ev_toi_per_game", "timeonice", "evTimeOnIcePerGame", "REAL"),
    ("pp_toi_per_game", "timeonice", "ppTimeOnIcePerGame", "REAL"),
    ("sh_toi_per_game", "timeonice", "shTimeOnIcePerGame", "REAL"),
    ("shifts_per_game", "timeonice", "shiftsPerGame", "REAL"),
    ("toi_per_shift", "timeonice", "timeOnIcePerShift", "REAL"),
    # special teams
    ("pp_points_per60", "powerplay", "ppPointsPer60", "REAL"),
    ("pp_toi_pct", "powerplay", "ppTimeOnIcePctPerGame", "REAL"),
    ("sh_toi_pct", "penaltykill", "shTimeOnIcePctPerGame", "REAL"),
    ("pk_goals_against_per60", "penaltykill", "ppGoalsAgainstPer60", "REAL"),
]


# Goalie season stats: (column, report, field, SQL type). The first report ("summary") defines
# which goalies exist; the rest are layered on by player id.
GOALIE_STATS = [
    ("team", "summary", "teamAbbrevs", "TEXT"),
    ("catches", "summary", "shootsCatches", "TEXT"),
    ("games_played", "summary", "gamesPlayed", "INTEGER"),
    ("games_started", "summary", "gamesStarted", "INTEGER"),
    ("wins", "summary", "wins", "INTEGER"),
    ("losses", "summary", "losses", "INTEGER"),
    ("ot_losses", "summary", "otLosses", "INTEGER"),
    ("saves", "summary", "saves", "INTEGER"),
    ("shots_against", "summary", "shotsAgainst", "INTEGER"),
    ("goals_against", "summary", "goalsAgainst", "INTEGER"),
    ("save_pct", "summary", "savePct", "REAL"),
    ("gaa", "summary", "goalsAgainstAverage", "REAL"),
    ("shutouts", "summary", "shutouts", "INTEGER"),
    ("toi_sec", "summary", "timeOnIce", "INTEGER"),
    ("goals", "summary", "goals", "INTEGER"),
    ("assists", "summary", "assists", "INTEGER"),
    ("pim", "summary", "penaltyMinutes", "INTEGER"),
    ("quality_starts", "advanced", "qualityStart", "INTEGER"),
    ("quality_start_pct", "advanced", "qualityStartsPct", "REAL"),
    ("complete_games", "advanced", "completeGames", "INTEGER"),
    ("shots_against_per60", "advanced", "shotsAgainstPer60", "REAL"),
    ("goal_support_avg", "advanced", "goalsForAverage", "REAL"),
    ("ev_saves", "savesByStrength", "evSaves", "INTEGER"),
    ("ev_shots_against", "savesByStrength", "evShotsAgainst", "INTEGER"),
    ("ev_save_pct", "savesByStrength", "evSavePct", "REAL"),
    ("pp_saves", "savesByStrength", "ppSaves", "INTEGER"),
    ("pp_shots_against", "savesByStrength", "ppShotsAgainst", "INTEGER"),
    ("pp_save_pct", "savesByStrength", "ppSavePct", "REAL"),
    ("sh_saves", "savesByStrength", "shSaves", "INTEGER"),
    ("sh_shots_against", "savesByStrength", "shShotsAgainst", "INTEGER"),
    ("sh_save_pct", "savesByStrength", "shSavePct", "REAL"),
    ("games_relieved", "startedVsRelieved", "gamesRelieved", "INTEGER"),
]


def fetch_goalie_report(report):
    data = get_json(
        f"{config.STATS_API}/goalie/{report}",
        limit=-1,
        cayenneExp=f"seasonId={config.SEASON_ID} and gameTypeId={config.GAME_TYPE}",
    )
    return {row["playerId"]: row for row in data["data"]}


def ingest_goalie_season(conn):
    for col, _, _, sql_type in GOALIE_STATS:
        conn.execute(f"ALTER TABLE goalie_season ADD COLUMN IF NOT EXISTS {col} {sql_type}")

    reports = {}
    for report in dict.fromkeys(r for _, r, _, _ in GOALIE_STATS):  # keeps order, "summary" first
        if reports:
            time.sleep(1)
        reports[report] = fetch_goalie_report(report)

    cols = [c for c, _, _, _ in GOALIE_STATS]
    rows = [
        [config.SEASON_ID, pid, s["goalieFullName"]]
        + [reports[report].get(pid, {}).get(field) for _, report, field, _ in GOALIE_STATS]
        for pid, s in reports["summary"].items()
    ]
    updates = ", ".join(f"{c}=EXCLUDED.{c}" for c in ["name"] + cols)
    with conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO goalie_season (season_id, player_id, name, {', '.join(cols)}) "
            f"VALUES ({', '.join(['%s'] * (3 + len(cols)))}) "
            f"ON CONFLICT (season_id, player_id) DO UPDATE SET {updates}, updated_at = now()",
            rows,
        )
    conn.commit()
    print(f"goalie season stats: {len(rows)} goalies")


# --- All-time career totals ------------------------------------------------------------------
# (column, report, field, SQL type); "summary" defines which players exist. Columns are created
# on demand. Early eras lack some stats (shots start in 1967-68, +/- in 1959-60), so many are NULL.
ALLTIME_SKATER = [
    ("position", "summary", "positionCode", "TEXT"),
    ("shoots", "summary", "shootsCatches", "TEXT"),
    ("games_played", "summary", "gamesPlayed", "INTEGER"),
    ("goals", "summary", "goals", "INTEGER"),
    ("assists", "summary", "assists", "INTEGER"),
    ("points", "summary", "points", "INTEGER"),
    ("points_per_game", "summary", "pointsPerGame", "REAL"),
    ("plus_minus", "summary", "plusMinus", "INTEGER"),
    ("pim", "summary", "penaltyMinutes", "INTEGER"),
    ("ev_goals", "summary", "evGoals", "INTEGER"),
    ("pp_goals", "summary", "ppGoals", "INTEGER"),
    ("pp_points", "summary", "ppPoints", "INTEGER"),
    ("sh_goals", "summary", "shGoals", "INTEGER"),
    ("sh_points", "summary", "shPoints", "INTEGER"),
    ("game_winning_goals", "summary", "gameWinningGoals", "INTEGER"),
    ("ot_goals", "summary", "otGoals", "INTEGER"),
    ("shots", "summary", "shots", "INTEGER"),
    ("shooting_pct", "summary", "shootingPct", "REAL"),
    ("fo_win_pct", "summary", "faceoffWinPct", "REAL"),
    # The NHL only began tracking these in 2005-06; earlier seasons are blanked out below.
    ("hits", "realtime", "hits", "INTEGER"),
    ("blocked_shots", "realtime", "blockedShots", "INTEGER"),
    ("takeaways", "realtime", "takeaways", "INTEGER"),
    ("giveaways", "realtime", "giveaways", "INTEGER"),
    ("missed_shots", "realtime", "missedShots", "INTEGER"),
    ("shot_attempts", "realtime", "totalShotAttempts", "INTEGER"),
    ("empty_net_goals", "realtime", "emptyNetGoals", "INTEGER"),
    ("first_goals", "realtime", "firstGoals", "INTEGER"),
    # Shootouts began in 2005-06; players who never took one have no row, so these stay NULL (regular season only).
    ("so_att", "shootout", "shootoutShots", "INTEGER"),
    ("so_goals", "shootout", "shootoutGoals", "INTEGER"),
    ("so_pct", "shootout", "shootoutShootingPct", "REAL"),
    ("so_gwg", "shootout", "shootoutGameDecidingGoals", "INTEGER"),
    ("birth_date", "bios", "birthDate", "DATE"),
    ("birth_country", "bios", "nationalityCode", "TEXT"),
    ("first_season", "bios", "firstSeasonForGameType", "INTEGER"),
    ("draft_year", "bios", "draftYear", "INTEGER"),
    ("hall_of_fame", "bios", "isInHallOfFameYn", "TEXT"),
]
ALLTIME_GOALIE = [
    ("catches", "summary", "shootsCatches", "TEXT"),
    ("games_played", "summary", "gamesPlayed", "INTEGER"),
    ("games_started", "summary", "gamesStarted", "INTEGER"),
    ("wins", "summary", "wins", "INTEGER"),
    ("losses", "summary", "losses", "INTEGER"),
    ("ot_losses", "summary", "otLosses", "INTEGER"),
    ("ties", "summary", "ties", "INTEGER"),
    ("saves", "summary", "saves", "INTEGER"),
    ("shots_against", "summary", "shotsAgainst", "INTEGER"),
    ("goals_against", "summary", "goalsAgainst", "INTEGER"),
    ("save_pct", "summary", "savePct", "REAL"),
    ("gaa", "summary", "goalsAgainstAverage", "REAL"),
    ("shutouts", "summary", "shutouts", "INTEGER"),
    ("toi_sec", "summary", "timeOnIce", "INTEGER"),
    ("goals", "summary", "goals", "INTEGER"),
    ("assists", "summary", "assists", "INTEGER"),
    ("pim", "summary", "penaltyMinutes", "INTEGER"),
    ("so_att", "shootout", "shootoutShotsAgainst", "INTEGER"),
    ("so_saves", "shootout", "shootoutSaves", "INTEGER"),
    ("so_sv_pct", "shootout", "shootoutSavePct", "REAL"),
    ("so_wins", "shootout", "shootoutWins", "INTEGER"),
    ("so_losses", "shootout", "shootoutLosses", "INTEGER"),
    ("birth_date", "bios", "birthDate", "DATE"),
    ("birth_country", "bios", "nationalityCode", "TEXT"),
    ("first_season", "bios", "firstSeasonForGameType", "INTEGER"),
    ("draft_year", "bios", "draftYear", "INTEGER"),
    ("hall_of_fame", "bios", "isInHallOfFameYn", "TEXT"),
]
ALLTIME_MAX_AGE_HOURS = 12  # career totals only need a refresh about once a day


def _aggregate_report(kind, report, game_type, **extra):
    """Career-aggregate rows for every player, keyed by player id."""
    data = get_json(
        f"{config.STATS_API}/{kind}/{report}",
        isAggregate="true", limit=-1, cayenneExp=f"gameTypeId={game_type}", **extra,
    )
    return {row["playerId"]: row for row in data["data"]}


def _season_player_ids(kind, season_id):
    data = get_json(
        f"{config.STATS_API}/{kind}/summary",
        limit=-1, cayenneExp=f"seasonId={season_id} and gameTypeId={config.GAME_TYPE}",
    )
    return {row["playerId"] for row in data["data"]}


def ingest_alltime(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT max(updated_at) > now() - make_interval(hours => %s) FROM career_skater",
                    (ALLTIME_MAX_AGE_HOURS,))
        if cur.fetchone()[0]:
            print("all-time: fresh, skipping")
            return

    prev = config.SEASON_ID - 10001  # 20262027 -> 20252026
    for kind, table, stats, name_field in (
        ("skater", "career_skater", ALLTIME_SKATER, "skaterFullName"),
        ("goalie", "career_goalie", ALLTIME_GOALIE, "goalieFullName"),
    ):
        for col, _, _, sql_type in stats:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {sql_type}")
        conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS active_season INTEGER")

        # "Active" = has games this season or last (so early-season injuries still count).
        current, previous = _season_player_ids(kind, config.SEASON_ID), _season_player_ids(kind, prev)
        time.sleep(1)
        cols = [c for c, _, _, _ in stats]
        for game_type in (2, 3):
            reports = {}
            for report in dict.fromkeys(r for _, r, _, _ in stats):
                reports[report] = _aggregate_report(kind, report, game_type)
                time.sleep(1)
            rows = []
            for pid, base in reports["summary"].items():
                active = config.SEASON_ID if pid in current else prev if pid in previous else None
                rows.append([pid, game_type, base[name_field], active]
                            + [reports[r].get(pid, {}).get(f) for _, r, f, _ in stats])
            updates = ", ".join(f"{c}=EXCLUDED.{c}" for c in ["name", "active_season"] + cols)
            with conn.cursor() as cur:
                cur.executemany(
                    f"INSERT INTO {table} (player_id, game_type, name, active_season, {', '.join(cols)}) "
                    f"VALUES ({', '.join(['%s'] * (4 + len(cols)))}) "
                    f"ON CONFLICT (player_id, game_type) DO UPDATE SET {updates}, updated_at = now()",
                    rows,
                )
            if kind == "skater":
                # The feed reports 0 (not null) for careers before tracking began; show those as unknown.
                conn.execute(
                    """UPDATE career_skater SET hits = NULL, blocked_shots = NULL, takeaways = NULL,
                              giveaways = NULL, missed_shots = NULL, shot_attempts = NULL
                       WHERE game_type = %s AND COALESCE(hits, 0) = 0 AND COALESCE(blocked_shots, 0) = 0
                         AND COALESCE(takeaways, 0) = 0 AND COALESCE(giveaways, 0) = 0""",
                    (game_type,),
                )
            conn.commit()
            print(f"all-time {kind} (game type {game_type}): {len(rows)} players")


HISTORY_SEASONS = 4  # how many past seasons feed the pace-history charts
HISTORY_WINDOW = 220   # games per request: ~38 skaters a game keeps each window under 10,000 rows


def game_windows(total, step=HISTORY_WINDOW):
    """[(lo, hi)] game-number windows (hi exclusive) that together cover games 1..total of a season."""
    return [(lo, lo + step) for lo in range(1, total + 1, step)]


def ingest_history(conn):
    """Past seasons' per-game results (immutable, so each season is fetched once) and season records."""
    for back in range(1, HISTORY_SEASONS + 1):
        season = config.SEASON_ID - 10001 * back
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM team_game_hist WHERE season_id = %s", (season,))
            have_team = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM skater_game_hist WHERE season_id = %s", (season,))
            have_skater = cur.fetchone()[0]
        first_game = season // 10000 * 1000000 + 20000  # e.g. 2025020000
        if not have_team:
            data = get_json(f"{config.STATS_API}/team/summary", isGame="true", limit=-1,
                            cayenneExp=f"seasonId={season} and gameTypeId={config.GAME_TYPE}")["data"]
            with conn.cursor() as cur:
                cur.executemany(
                    """INSERT INTO team_game_hist (team_name, season_id, game_id, game_date, points, wins, goals_for, goals_against)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                    [(r["teamFullName"], season, r["gameId"], r["gameDate"], r["points"], r["wins"], r["goalsFor"], r["goalsAgainst"])
                     for r in data],
                )
            conn.commit()
            print(f"history {season}: {len(data)} team games")
            time.sleep(1)
        if not have_skater:
            total = 0
            for lo, hi in game_windows(config.regular_season_games(season)):
                data = get_json(
                    f"{config.STATS_API}/skater/summary", isGame="true", limit=-1,
                    cayenneExp=f"seasonId={season} and gameTypeId={config.GAME_TYPE} and gameId>={first_game + lo} and gameId<{first_game + hi}",
                )["data"]
                with conn.cursor() as cur:
                    cur.executemany(
                        """INSERT INTO skater_game_hist (player_id, season_id, game_id, game_date, goals, assists, points)
                           VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                        [(r["playerId"], season, r["gameId"], r["gameDate"], r["goals"], r["assists"], r["points"]) for r in data],
                    )
                conn.commit()
                total += len(data)
                time.sleep(1)
            print(f"history {season}: {total} skater games")

    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM season_record")
        have_records = cur.fetchone()[0]
    if not have_records:
        for stat in ("goals", "assists", "points"):
            sort = json.dumps([{"property": stat, "direction": "DESC"}])
            top = get_json(f"{config.STATS_API}/skater/summary", limit=5, sort=sort, cayenneExp="gameTypeId=2")["data"]
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO season_record (stat, rank, player_id, name, season_id, games, value) VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                    [(stat, i, r["playerId"], r["skaterFullName"], r["seasonId"], r["gamesPlayed"], r[stat]) for i, r in enumerate(top, 1)],
                )
            conn.commit()
            time.sleep(1)
        print("season records stored")


def toi_to_sec(toi):
    if not toi:
        return None
    m, s = toi.split(":")
    return int(m) * 60 + int(s)


def ingest_extra_stats(conn, summary):
    """Layer the EXTRA_STATS columns onto skater_season (creating any that are missing)."""
    for col, _, _, sql_type in EXTRA_STATS:
        conn.execute(f"ALTER TABLE skater_season ADD COLUMN IF NOT EXISTS {col} {sql_type}")

    reports = {"summary": summary}
    for report in {r for _, r, _, _ in EXTRA_STATS} - set(reports):
        time.sleep(1)  # one request per report; be gentle with the API
        reports[report] = fetch_report(report)

    assignments = ", ".join(f"{col} = %s" for col, _, _, _ in EXTRA_STATS)
    rows = [
        [reports[report].get(pid, {}).get(field) for _, report, field, _ in EXTRA_STATS]
        + [config.SEASON_ID, pid]
        for pid in summary
    ]
    with conn.cursor() as cur:
        cur.executemany(
            f"UPDATE skater_season SET {assignments} WHERE season_id = %s AND player_id = %s", rows
        )
    conn.commit()
    print(f"extra stats: {len(EXTRA_STATS)} columns from {len(reports)} reports")


def ingest_season(conn):
    summary = fetch_report("summary")
    realtime = fetch_report("realtime")
    rows = []
    for pid, s in summary.items():
        r = realtime.get(pid, {})
        rows.append((
            config.SEASON_ID, pid, s["skaterFullName"], s.get("teamAbbrevs"),
            s.get("positionCode"), s["gamesPlayed"], s["goals"], s["assists"],
            s["points"], s.get("plusMinus"), s.get("penaltyMinutes"), s.get("shots"),
            s.get("timeOnIcePerGame"), r.get("hits"), r.get("blockedShots"),
            r.get("takeaways"), r.get("giveaways"), r.get("hitsPer60"),
            r.get("blockedShotsPer60"), r.get("takeawaysPer60"), r.get("giveawaysPer60"),
        ))
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO skater_season (
                season_id, player_id, name, team, position, games_played, goals,
                assists, points, plus_minus, pim, shots, toi_per_game_sec, hits,
                blocked_shots, takeaways, giveaways, hits_per60, blocks_per60,
                takeaways_per60, giveaways_per60)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (season_id, player_id) DO UPDATE SET
                name=EXCLUDED.name, team=EXCLUDED.team, position=EXCLUDED.position,
                games_played=EXCLUDED.games_played, goals=EXCLUDED.goals,
                assists=EXCLUDED.assists, points=EXCLUDED.points,
                plus_minus=EXCLUDED.plus_minus, pim=EXCLUDED.pim, shots=EXCLUDED.shots,
                toi_per_game_sec=EXCLUDED.toi_per_game_sec, hits=EXCLUDED.hits,
                blocked_shots=EXCLUDED.blocked_shots, takeaways=EXCLUDED.takeaways,
                giveaways=EXCLUDED.giveaways, hits_per60=EXCLUDED.hits_per60,
                blocks_per60=EXCLUDED.blocks_per60,
                takeaways_per60=EXCLUDED.takeaways_per60,
                giveaways_per60=EXCLUDED.giveaways_per60, updated_at=now()
            """,
            rows,
        )
    conn.commit()
    print(f"season stats: {len(rows)} skaters")
    ingest_extra_stats(conn, summary)


def ingest_teams(conn):
    """Standings (records, ranks, logos) joined with team-level stats from the stats API."""
    standings = get_json(f"{config.WEB_API}/standings/{date.today()}")["standings"]
    time.sleep(1)
    stats = get_json(
        f"{config.STATS_API}/team/summary",
        limit=-1,
        cayenneExp=f"seasonId={config.SEASON_ID} and gameTypeId={config.GAME_TYPE}",
    )["data"]
    by_name = {t["teamFullName"]: t for t in stats}

    rows = []
    for t in standings:
        if t["seasonId"] != config.SEASON_ID:
            continue
        name = t["teamName"]["default"]
        s = by_name.get(name, {})
        if not s:
            print(f"  warning: no team stats matched for {name!r}")
        rows.append((
            config.SEASON_ID, t["teamAbbrev"]["default"], s.get("teamId"), name,
            t["teamCommonName"]["default"], t["teamLogo"], t["teamLogoDark"],
            t["conferenceName"], t["divisionName"], t["leagueSequence"],
            t["conferenceSequence"], t["divisionSequence"], t["wildcardSequence"],
            t["gamesPlayed"], t["wins"], t["losses"], t["otLosses"], t["points"],
            t["pointPctg"], t["regulationWins"], t["regulationPlusOtWins"],
            t["goalFor"], t["goalAgainst"], t["goalDifferential"], t["l10Wins"],
            t["l10Losses"], t["l10OtLosses"], t["l10Points"], t["streakCode"],
            t["streakCount"],
            f"{t['homeWins']}-{t['homeLosses']}-{t['homeOtLosses']}",
            f"{t['roadWins']}-{t['roadLosses']}-{t['roadOtLosses']}",
            s.get("powerPlayPct"), s.get("penaltyKillPct"), s.get("shotsForPerGame"),
            s.get("shotsAgainstPerGame"), s.get("faceoffWinPct"), s.get("teamShutouts"),
        ))
    cols = ("season_id abbrev team_id name common_name logo_url logo_dark_url conference "
            "division league_rank conference_rank division_rank wildcard_rank games_played "
            "wins losses ot_losses points point_pct reg_wins reg_ot_wins goals_for "
            "goals_against goal_diff l10_wins l10_losses l10_ot_losses l10_points "
            "streak_code streak_count home_record road_record pp_pct pk_pct shots_for_pg "
            "shots_against_pg fo_win_pct shutouts").split()
    updates = ", ".join(f"{c}=EXCLUDED.{c}" for c in cols[2:])
    with conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO team_season ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) "
            f"ON CONFLICT (season_id, abbrev) DO UPDATE SET {updates}, updated_at = now()",
            rows,
        )
    conn.commit()
    print(f"teams: {len(rows)} teams")


SCHEDULE_LOOKAHEAD_DAYS = 200  # the whole regular season: playoff odds and the schedule grid need every remaining game
SCHEDULE_REWIND_DAYS = 21  # re-read recent weeks: postponements and score corrections


def ingest_schedule(conn):
    """Store every regular-season game (scores when finished, start times when upcoming)."""
    today = date.today()
    with conn.cursor() as cur:
        cur.execute("SELECT max(game_date) FROM game WHERE season_id = %s", (config.SEASON_ID,))
        last = cur.fetchone()[0]
    if last:
        cursor = today - timedelta(days=SCHEDULE_REWIND_DAYS)
    else:
        cursor = date.fromisoformat(get_json(f"{config.WEB_API}/schedule/{today}")["regularSeasonStartDate"])
    horizon = today + timedelta(days=SCHEDULE_LOOKAHEAD_DAYS)

    rows = {}
    while cursor <= horizon:
        week = get_json(f"{config.WEB_API}/schedule/{cursor}")
        for day in week["gameWeek"]:
            for g in day["games"]:
                if g["gameType"] != config.GAME_TYPE or g.get("season") != config.SEASON_ID:
                    continue
                rows[g["id"]] = (
                    g["id"], config.SEASON_ID, day["date"], g.get("startTimeUTC"),
                    (g.get("venue") or {}).get("default"), g["gameState"],
                    g["homeTeam"]["abbrev"], g["awayTeam"]["abbrev"],
                    g["homeTeam"].get("score"), g["awayTeam"].get("score"),
                    (g.get("gameOutcome") or {}).get("lastPeriodType"),
                )
        nxt = week.get("nextStartDate")
        if not nxt:
            break
        cursor = date.fromisoformat(nxt)
        time.sleep(0.3)
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO game (game_id, season_id, game_date, start_time, venue, state, home, away,
                                 home_score, away_score, last_period)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (game_id) DO UPDATE SET game_date=EXCLUDED.game_date,
                   start_time=EXCLUDED.start_time, venue=EXCLUDED.venue, state=EXCLUDED.state,
                   home_score=EXCLUDED.home_score, away_score=EXCLUDED.away_score,
                   last_period=EXCLUDED.last_period, updated_at=now()""",
            list(rows.values()),
        )
    conn.commit()
    print(f"schedule: {len(rows)} games")


def schedule_final_game_ids(conn):
    """IDs of finished regular-season games we haven't stored yet, found via the weekly schedule."""
    with conn.cursor() as cur:
        # A game counts as stored only when both its skater and goalie lines are present.
        cur.execute(
            """SELECT game_id FROM skater_game WHERE season_id = %(s)s
               INTERSECT SELECT game_id FROM goalie_game WHERE season_id = %(s)s""",
            {"s": config.SEASON_ID},
        )
        known = {r[0] for r in cur.fetchall()}
        cur.execute("SELECT max(game_date) FROM skater_game WHERE season_id = %s", (config.SEASON_ID,))
        last = cur.fetchone()[0]
        # Stored games missing goalie lines (from before goalies were tracked) need a backfill.
        cur.execute(
            """SELECT min(game_date) FROM skater_game
               WHERE season_id = %s AND game_id NOT IN (SELECT game_id FROM goalie_game)""",
            (config.SEASON_ID,),
        )
        unfilled = cur.fetchone()[0]

    today = date.today()
    if last:
        # Rewind a couple of weeks so games that weren't final last time get picked up.
        start = min(last - timedelta(days=14), unfilled or last)
    else:
        start = date.fromisoformat(get_json(f"{config.WEB_API}/schedule/{today}")["regularSeasonStartDate"])

    todo, cursor = [], start
    while cursor <= today:
        week = get_json(f"{config.WEB_API}/schedule/{cursor}")
        for day in week["gameWeek"]:
            for g in day["games"]:
                if (g["gameType"] == config.GAME_TYPE and g["gameState"] in FINAL_STATES
                        and g["id"] not in known):
                    todo.append(g["id"])
        nxt = week.get("nextStartDate")
        if not nxt:
            break
        cursor = date.fromisoformat(nxt)
    return sorted(set(todo))


def fetch_boxscore(game_id):
    box = get_json(f"{config.WEB_API}/gamecenter/{game_id}/boxscore")
    time.sleep(0.25)  # stay well under the API's rate limit
    return game_id, box


def box_rows(game_id, box):
    """One skater_game row per skater who appeared in the game."""
    rows = []
    for side, other in (("homeTeam", "awayTeam"), ("awayTeam", "homeTeam")):
        team, opp = box[side]["abbrev"], box[other]["abbrev"]
        stats = box["playerByGameStats"][side]
        for p in stats["forwards"] + stats["defense"]:
            rows.append((
                p["playerId"], config.SEASON_ID, game_id, box["gameDate"], team, opp,
                side == "homeTeam", p["goals"], p["assists"], p["points"], p.get("sog"),
                p.get("plusMinus"), p.get("pim"), toi_to_sec(p.get("toi")), p.get("hits"),
                p.get("blockedShots"), p.get("takeaways"), p.get("giveaways"),
            ))
    return rows


LINES_VERSION = 4  # bump to redo every game's on-ice work (3: expected goals on the pair and line tables; 4: the split rebound flag in the xG model)
MIN_SHIFT_COVERAGE = 0.95  # below this, a game's shift data is treated as unusable


def fetch_html_shifts(game_id, pbp):
    """Shift rows rebuilt from the NHL's HTML time-on-ice reports (home and visitor)."""
    pages = []
    for kind in ("TH", "TV"):
        r = session.get(html_shifts.report_url(game_id, kind), headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        r.raise_for_status()
        pages.append(r.text)
        time.sleep(0.3)
    return html_shifts.shift_rows(
        pages[0], pages[1], pbp["rosterSpots"], pbp["homeTeam"]["id"], pbp["awayTeam"]["id"]
    )


def fetch_onice_inputs(game_id):
    """(game_id, play-by-play, shift rows, source, coverage), preferring the stats API and
    falling back to the HTML reports when the API's shift chart is missing or incomplete."""
    pbp = get_json(f"{config.WEB_API}/gamecenter/{game_id}/play-by-play")
    time.sleep(0.3)
    rows = get_json(f"{config.STATS_API}/shiftcharts", limit=-1, cayenneExp=f"gameId={game_id}")["data"]
    time.sleep(0.3)
    cov = corsi.coverage(pbp["plays"], rows)
    if cov >= MIN_SHIFT_COVERAGE:
        return game_id, pbp, rows, "api", cov
    try:
        html_rows = fetch_html_shifts(game_id, pbp)
        html_cov = corsi.coverage(pbp["plays"], html_rows)
        if html_cov > cov:
            return game_id, pbp, html_rows, "html", html_cov
    except requests.RequestException as e:
        print(f"  game {game_id}: HTML shift reports unavailable ({e})")
    return game_id, pbp, rows, "api", cov


def onice_xg(shots, shift_rows, skater_ids):
    """{player_id: [xG for, xG against]} at 5v5: each attempt's xG is credited to every skater on the ice."""
    spans, team_of = corsi.parse_shifts(shift_rows)
    onice = {pid: [0.0, 0.0] for pid in skater_ids}
    for r in shots:
        if r["xg"] is None or r["situation"] != corsi.FIVE_ON_FIVE:
            continue
        for pid, sp in spans.items():
            if pid in onice and corsi.on_ice(sp, r["time_sec"]):
                onice[pid][0 if team_of[pid] == r["team_id"] else 1] += r["xg"]
    return onice


def store_shots(cur, game_id, pbp, shift_rows, skater_ids):
    """Every shot attempt with its xG, plus each skater's 5v5 on-ice xG for/against."""
    abbrev = {pbp["homeTeam"]["id"]: pbp["homeTeam"]["abbrev"], pbp["awayTeam"]["id"]: pbp["awayTeam"]["abbrev"]}
    rows = shotlib.extract_shots(pbp)
    for r in rows:
        r["xg"] = shotlib.xg(r)
    cur.execute("DELETE FROM shot WHERE game_id = %s", (game_id,))
    cur.executemany(
        """INSERT INTO shot (game_id, event_id, season_id, period, time_sec, team, opponent, shooter_id, goalie_id,
                             kind, shot_type, x, y, distance, angle, strength, situation, empty_net, rebound, xg, quick_follow)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (game_id, event_id) DO NOTHING""",
        [(game_id, r["event_id"], config.SEASON_ID, r["period"], r["time_sec"], abbrev[r["team_id"]],
          abbrev[pbp["awayTeam"]["id"] if r["is_home"] else pbp["homeTeam"]["id"]], r["shooter_id"],
          r["goalie_id"], r["kind"], r["shot_type"], r["x"], r["y"], r["distance"], r["angle"],
          r["strength"], r["situation"], r["empty_net"], r["rebound"], r["xg"], r["quick_follow"]) for r in rows if r["event_id"] is not None],
    )
    onice = onice_xg(rows, shift_rows, skater_ids)
    cur.executemany(
        "UPDATE skater_game_onice SET xgf = %s, xga = %s WHERE player_id = %s AND game_id = %s",
        [(v[0], v[1], pid, game_id) for pid, v in onice.items()],
    )
    # the pair and line rows were just written by store_lines; add the expected goals shared by each group
    groups = corsi.group_xg(rows, shift_rows, pbp["rosterSpots"])
    # a group that shared the ice without a single 5v5 attempt with an xG has no entry above: that is 0 xG, not unknown
    cur.execute("UPDATE pair_game SET xgf = 0, xga = 0 WHERE game_id = %s", (game_id,))
    cur.execute("UPDATE line_game SET xgf = 0, xga = 0 WHERE game_id = %s", (game_id,))
    cur.executemany(
        "UPDATE pair_game SET xgf = %s, xga = %s WHERE game_id = %s AND team = %s AND p1 = %s AND p2 = %s",
        [(v[0], v[1], game_id, abbrev[k[0]], k[1], k[2]) for k, v in groups["pairs"].items()],
    )
    cur.executemany(
        "UPDATE line_game SET xgf = %s, xga = %s WHERE game_id = %s AND team = %s AND p1 = %s AND p2 = %s AND p3 = %s",
        [(v[0], v[1], game_id, abbrev[k[0]], k[1], k[2], k[3]) for k, v in groups["trios"].items()],
    )


def store_lines(cur, game_id, pbp, shift_rows, skater_ids):
    """Per-player 5v5 time plus the pair and forward-line tables for one game."""
    result = corsi.game_lines(pbp["plays"], shift_rows, pbp["rosterSpots"])
    abbrev = {pbp["homeTeam"]["id"]: pbp["homeTeam"]["abbrev"], pbp["awayTeam"]["id"]: pbp["awayTeam"]["abbrev"]}
    cur.executemany(
        "UPDATE skater_game_onice SET toi_5v5_sec = %s WHERE player_id = %s AND game_id = %s",
        [(result["toi"].get(pid, 0), pid, game_id) for pid in skater_ids],
    )
    cur.execute("DELETE FROM line_game WHERE game_id = %s", (game_id,))
    cur.execute("DELETE FROM pair_game WHERE game_id = %s", (game_id,))
    cur.executemany(
        "INSERT INTO line_game (game_id, team, p1, p2, p3, toi_sec, cf, ca, gf, ga) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        [(game_id, abbrev[k[0]], *k[1:], *v) for k, v in result["trios"].items() if v[0] > 0],
    )
    cur.executemany(
        "INSERT INTO pair_game (game_id, team, p1, p2, toi_sec, cf, ca, gf, ga) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        [(game_id, abbrev[k[0]], *k[1:], *v) for k, v in result["pairs"].items() if v[0] > 0],
    )


def ingest_onice(conn):
    """Per-game 5v5 Corsi/Fenwick for every skater, where the NHL has published shift data."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT g.game_id FROM skater_game g
            LEFT JOIN game_shift_status s USING (game_id)
            WHERE g.season_id = %s AND (
                s.game_id IS NULL
                OR (s.has_shifts AND s.lines_version < %s)
                OR (NOT s.has_shifts AND s.checked_at < now() - interval '12 hours'
                    AND g.game_date > current_date - 30))
            ORDER BY g.game_id
            """,
            (config.SEASON_ID, LINES_VERSION),
        )
        todo = [r[0] for r in cur.fetchall()]
        skaters = {}
        cur.execute("SELECT game_id, player_id FROM skater_game WHERE season_id = %s", (config.SEASON_ID,))
        for game_id, pid in cur.fetchall():
            skaters.setdefault(game_id, []).append(pid)
    print(f"on-ice: processing {len(todo)} games")

    missing = 0
    with ThreadPoolExecutor(max_workers=2) as pool, conn.cursor() as cur:
        for i, (game_id, pbp, shift_rows, source, cov) in enumerate(pool.map(fetch_onice_inputs, todo), 1):
            usable = cov >= MIN_SHIFT_COVERAGE
            if usable:
                totals = corsi.game_corsi(pbp["plays"], shift_rows)
                zero = dict(cf=0, ca=0, ff=0, fa=0, gf=0, ga=0)
                cur.executemany(
                    """INSERT INTO skater_game_onice (player_id, game_id, season_id, cf, ca, ff, fa, gf, ga)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (player_id, game_id) DO UPDATE SET
                           cf=EXCLUDED.cf, ca=EXCLUDED.ca, ff=EXCLUDED.ff, fa=EXCLUDED.fa,
                           gf=EXCLUDED.gf, ga=EXCLUDED.ga""",
                    [(pid, game_id, config.SEASON_ID, *(totals.get(pid, zero)[k] for k in ("cf", "ca", "ff", "fa", "gf", "ga")))
                     for pid in skaters[game_id]],
                )
                store_lines(cur, game_id, pbp, shift_rows, skaters[game_id])
                store_shots(cur, game_id, pbp, shift_rows, skaters[game_id])
            else:
                missing += 1
            cur.execute(
                """INSERT INTO game_shift_status (game_id, has_shifts, coverage, source, lines_version)
                   VALUES (%s,%s,%s,%s,%s)
                   ON CONFLICT (game_id) DO UPDATE SET has_shifts=EXCLUDED.has_shifts,
                       coverage=EXCLUDED.coverage, source=EXCLUDED.source,
                       lines_version=EXCLUDED.lines_version, checked_at=now()""",
                (game_id, usable, cov, source if usable else None, LINES_VERSION if usable else 0),
            )
            conn.commit()
            if i % 25 == 0:
                print(f"  {i}/{len(todo)}", flush=True)
    conn.execute("""UPDATE skater_game_onice o SET team = g.team FROM skater_game g
                    WHERE g.player_id = o.player_id AND g.game_id = o.game_id AND o.team IS NULL""")
    conn.commit()
    print(f"on-ice: {len(todo) - missing} games stored, {missing} without usable shift data")


PBP_VERSION = 3   # what a game's play-by-play read stores: 1 = who assisted each goal; 2 = also shootout attempts and penalty shots; 3 = whether each was on goal


def ingest_play_by_play(conn):
    """From each finished game's play-by-play, for games not read at this version yet (one request per game): who assisted each goal, and
    the shootout attempts and penalty shots (the NHL's season totals have none of these)."""
    with conn.cursor() as cur:
        cur.execute(
            """SELECT DISTINCT game_id FROM skater_game WHERE season_id = %s
               AND game_id NOT IN (SELECT game_id FROM goal_assist_game WHERE version >= %s) ORDER BY game_id""", (config.SEASON_ID, PBP_VERSION))
        todo = [r[0] for r in cur.fetchall()]
    print(f"play-by-play: reading {len(todo)} games", flush=True)
    failed = 0
    with ThreadPoolExecutor(max_workers=2) as pool, conn.cursor() as cur:
        futures = {gid: pool.submit(fetch_pbp, gid) for gid in todo}
        for gid, fut in futures.items():
            try:
                _, pbp = fut.result()
            except requests.RequestException as e:   # read again tomorrow
                failed += 1
                print(f"  game {gid}: {e}", flush=True)
                continue
            team = {pbp["homeTeam"]["id"]: pbp["homeTeam"]["abbrev"], pbp["awayTeam"]["id"]: pbp["awayTeam"]["abbrev"]}
            cur.execute("DELETE FROM goal_assist WHERE game_id = %s", (gid,))
            cur.executemany(
                "INSERT INTO goal_assist (game_id, event_id, season_id, scorer_id, assist1_id, assist2_id) VALUES (%s,%s,%s,%s,%s,%s)",
                [(gid, e, config.SEASON_ID, scorer, a1, a2) for e, scorer, a1, a2 in shotlib.extract_goal_assists(pbp) if e is not None])
            cur.execute("DELETE FROM special_shot WHERE game_id = %s", (gid,))
            cur.executemany(
                "INSERT INTO special_shot (game_id, event_id, season_id, kind, period, team, shooter_id, goalie_id, scored, on_goal) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                [(gid, r["event_id"], config.SEASON_ID, r["kind"], r["period"], team.get(r["team_id"]), r["shooter_id"], r["goalie_id"], r["scored"], r["on_goal"])
                 for r in shotlib.extract_special_shots(pbp) if r["event_id"] is not None])
            cur.execute("INSERT INTO goal_assist_game (game_id, version) VALUES (%s, %s) ON CONFLICT (game_id) DO UPDATE SET version = EXCLUDED.version",
                        (gid, PBP_VERSION))
            conn.commit()
    print(f"play-by-play: {len(todo) - failed} games read, {failed} to retry", flush=True)


def onice_rows(game_id, season_id, pbp, shift_rows, skater_ids):
    """One skater_game_onice row per skater for a game, computed without storing shots or lines:
    5v5 Corsi/Fenwick, goals, xG for/against, 5v5 time and the player's team."""
    totals = corsi.game_corsi(pbp["plays"], shift_rows)
    shots = shotlib.extract_shots(pbp)
    for r in shots:
        r["xg"] = shotlib.xg(r)
    xg = onice_xg(shots, shift_rows, skater_ids)
    toi = corsi.game_lines(pbp["plays"], shift_rows, pbp["rosterSpots"])["toi"]
    abbrev = {pbp["homeTeam"]["id"]: pbp["homeTeam"]["abbrev"], pbp["awayTeam"]["id"]: pbp["awayTeam"]["abbrev"]}
    team = {r["playerId"]: abbrev.get(r["teamId"]) for r in pbp["rosterSpots"]}
    zero = dict(cf=0, ca=0, ff=0, fa=0, gf=0, ga=0)
    return [(pid, game_id, season_id, *(totals.get(pid, zero)[k] for k in ("cf", "ca", "ff", "fa", "gf", "ga")),
             toi.get(pid, 0), xg[pid][0], xg[pid][1], team.get(pid)) for pid in skater_ids]


def backfill_onice(conn, seasons, limit=None):
    """On-ice stats for past seasons' games (from skater_game_hist), so defensive impact can be compared
    across seasons. Resumable: games already checked (game_shift_status) are skipped. Slow by design,
    about two requests per game at the NHL's rate limits; run it by hand, not in the nightly job."""
    with conn.cursor() as cur:
        cur.execute(
            """SELECT h.game_id, h.season_id, array_agg(h.player_id) FROM skater_game_hist h
               LEFT JOIN game_shift_status s USING (game_id)
               WHERE h.season_id = ANY(%s) AND s.game_id IS NULL
               GROUP BY h.game_id, h.season_id ORDER BY h.season_id, h.game_id""", (seasons,))
        todo = cur.fetchall()
    if limit:
        todo = todo[:limit]
    print(f"on-ice backfill: {len(todo)} games to process", flush=True)
    info = {game_id: (season_id, ids) for game_id, season_id, ids in todo}
    stored = unusable = 0
    started = time.time()
    with ThreadPoolExecutor(max_workers=2) as pool, conn.cursor() as cur:
        for i, (game_id, pbp, shift_rows, source, cov) in enumerate(pool.map(fetch_onice_inputs, [t[0] for t in todo]), 1):
            season_id, ids = info[game_id]
            usable = cov >= MIN_SHIFT_COVERAGE
            if usable:
                cur.executemany(
                    """INSERT INTO skater_game_onice (player_id, game_id, season_id, cf, ca, ff, fa, gf, ga,
                                                      toi_5v5_sec, xgf, xga, team)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (player_id, game_id) DO UPDATE SET cf=EXCLUDED.cf, ca=EXCLUDED.ca, ff=EXCLUDED.ff,
                           fa=EXCLUDED.fa, gf=EXCLUDED.gf, ga=EXCLUDED.ga, toi_5v5_sec=EXCLUDED.toi_5v5_sec,
                           xgf=EXCLUDED.xgf, xga=EXCLUDED.xga, team=EXCLUDED.team""",
                    onice_rows(game_id, season_id, pbp, shift_rows, ids))
                stored += 1
            else:
                unusable += 1
            cur.execute(
                """INSERT INTO game_shift_status (game_id, has_shifts, coverage, source, lines_version)
                   VALUES (%s,%s,%s,%s,%s)
                   ON CONFLICT (game_id) DO UPDATE SET has_shifts=EXCLUDED.has_shifts, coverage=EXCLUDED.coverage,
                       source=EXCLUDED.source, lines_version=EXCLUDED.lines_version, checked_at=now()""",
                (game_id, usable, cov, source if usable else None, 0))  # lines_version 0: no line tables for these games
            conn.commit()
            if i % 25 == 0:
                rate = i / (time.time() - started)
                print(f"  {i}/{len(todo)} ({stored} stored, {unusable} unusable, {(len(todo) - i) / rate / 60:.0f} min left)", flush=True)
    print(f"on-ice backfill: {stored} games stored, {unusable} without usable shift data")


def rescore_xg(conn, batch=20000):
    """Recompute rebound, quick_follow and xG for every stored shot (the shot table and shot_hist) from columns already in the
    database, with the current xg_model.json and shots.follow_flags, so a retrained model or a changed flag applies everywhere
    without a single NHL request. Attempts are taken in (period, time, event id) order, which matches the feed's order closely.
    Does not touch the on-ice xG stored per skater, pair and line: those need each game's shifts (bump LINES_VERSION)."""
    plans = [
        ("shot", "team", "SELECT game_id, event_id, period, time_sec, team AS side, kind, shot_type, x, distance, angle, strength, empty_net "
                         "FROM shot ORDER BY game_id, period, time_sec, event_id"),
        ("shot_hist", "is_home", "SELECT game_id, event_id, period, time_sec, is_home AS side, kind, shot_type, x, distance, angle, strength, empty_net "
                                 "FROM shot_hist WHERE time_sec IS NOT NULL ORDER BY game_id, period, time_sec, event_id"),
    ]
    for table, _, query in plans:
        with conn.cursor(name=f"rescore_{table}") as read:
            read.itersize = 50000
            read.execute(query)
            pending, game, updates, total, changed = [], None, [], 0, 0

            def flush(rows):
                nonlocal updates, total
                flags = shotlib.follow_flags([{"team_id": r["side"], "period": r["period"], "time_sec": r["time_sec"], "kind": r["kind"]} for r in rows])
                for r, (rebound, quick) in zip(rows, flags):
                    s = {**r, "team_id": r["side"], "rebound": rebound, "quick_follow": quick}
                    updates.append((rebound, quick, shotlib.xg(s), r["game_id"], r["event_id"]))
                total += len(rows)

            cols = [d.name for d in read.description]
            for tup in read:
                row = dict(zip(cols, tup))
                if game is not None and row["game_id"] != game:
                    flush(pending)
                    pending = []
                    if len(updates) >= batch:
                        conn.cursor().executemany(f"UPDATE {table} SET rebound = %s, quick_follow = %s, xg = %s WHERE game_id = %s AND event_id = %s", updates)
                        updates = []
                game = row["game_id"]
                pending.append(row)
            if pending:
                flush(pending)
            if updates:
                conn.cursor().executemany(f"UPDATE {table} SET rebound = %s, quick_follow = %s, xg = %s WHERE game_id = %s AND event_id = %s", updates)
        conn.commit()
        print(f"rescore xG: {total:,} rows of {table} rescored", flush=True)


def fetch_pbp(game_id):
    pbp = get_json(f"{config.WEB_API}/gamecenter/{game_id}/play-by-play")
    time.sleep(0.3)
    return game_id, pbp


def shot_hist_rows(game_id, season_id, pbp):
    """(game_id, event_id, season_id, shooter_id, goalie_id, kind, strength, xg, shot_type, x, y, distance, angle,
    rebound, empty_net, period, time_sec, is_home, quick_follow) for every shot attempt in a game."""
    rows = []
    for r in shotlib.extract_shots(pbp):
        if r["event_id"] is not None:
            rows.append((game_id, r["event_id"], season_id, r["shooter_id"], r["goalie_id"], r["kind"], r["strength"],
                         shotlib.xg(r), r["shot_type"], r["x"], r["y"], r["distance"], r["angle"], r["rebound"],
                         r["empty_net"], r["period"], r["time_sec"], r["is_home"], r["quick_follow"]))
    return rows


def backfill_shots(conn, seasons, limit=None):
    """Every shot attempt with its xG for past seasons' games (from skater_game_hist), into shot_hist, so the luck
    and regression views can look across seasons. Resumable: games already pulled (shot_hist_game) are skipped.
    One request per game at the NHL's rate limits; run it by hand, not in the nightly job."""
    with conn.cursor() as cur:
        cur.execute(
            """SELECT h.game_id, h.season_id FROM skater_game_hist h
               LEFT JOIN shot_hist_game s USING (game_id)
               WHERE h.season_id = ANY(%s) AND s.game_id IS NULL
               GROUP BY h.game_id, h.season_id ORDER BY h.season_id, h.game_id""", (seasons,))
        todo = cur.fetchall()
    if limit:
        todo = todo[:limit]
    print(f"shot backfill: {len(todo)} games to process", flush=True)
    season_of = dict(todo)
    stored = 0
    started = time.time()
    with ThreadPoolExecutor(max_workers=2) as pool, conn.cursor() as cur:
        for i, (game_id, pbp) in enumerate(pool.map(fetch_pbp, [t[0] for t in todo]), 1):
            rows = shot_hist_rows(game_id, season_of[game_id], pbp)
            cur.executemany(
                """INSERT INTO shot_hist (game_id, event_id, season_id, shooter_id, goalie_id, kind, strength, xg,
                                          shot_type, x, y, distance, angle, rebound, empty_net, period, time_sec, is_home, quick_follow)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (game_id, event_id) DO NOTHING""", rows)
            cur.execute("INSERT INTO shot_hist_game (game_id, season_id, shots, located, timed) VALUES (%s,%s,%s,true,true) ON CONFLICT (game_id) DO NOTHING",
                        (game_id, season_of[game_id], len(rows)))
            conn.commit()
            stored += 1
            if i % 50 == 0:
                rate = i / (time.time() - started)
                print(f"  {i}/{len(todo)} ({(len(todo) - i) / rate / 60:.0f} min left)", flush=True)
    print(f"shot backfill: {stored} games stored")


def backfill_shot_locations(conn, seasons, limit=None):
    """Adds location, shot type, rebound and empty-net flags to shot_hist rows stored before those columns existed
    (the goalie zone maps need them). One request per game, like backfill_shots; resumable, because a game is marked
    located (shot_hist_game.located) only once its rows are updated. Run it by hand, not in the nightly job."""
    with conn.cursor() as cur:
        cur.execute("SELECT game_id, season_id FROM shot_hist_game WHERE NOT located AND season_id = ANY(%s) "
                    "ORDER BY season_id, game_id", (seasons,))
        todo = cur.fetchall()
    if limit:
        todo = todo[:limit]
    print(f"shot location backfill: {len(todo)} games to process", flush=True)
    done = 0
    started = time.time()
    with ThreadPoolExecutor(max_workers=2) as pool, conn.cursor() as cur:
        for i, (game_id, pbp) in enumerate(pool.map(fetch_pbp, [t[0] for t in todo]), 1):
            rows = shot_hist_rows(game_id, None, pbp)
            cur.executemany(
                """UPDATE shot_hist SET shot_type = %s, x = %s, y = %s, distance = %s, angle = %s, rebound = %s, empty_net = %s,
                                        quick_follow = %s
                   WHERE game_id = %s AND event_id = %s""",
                [(r[8], r[9], r[10], r[11], r[12], r[13], r[14], r[18], r[0], r[1]) for r in rows])
            cur.execute("UPDATE shot_hist_game SET located = true WHERE game_id = %s", (game_id,))
            conn.commit()
            done += 1
            if i % 50 == 0:
                rate = i / (time.time() - started)
                print(f"  {i}/{len(todo)} ({(len(todo) - i) / rate / 60:.0f} min left)", flush=True)
    print(f"shot location backfill: {done} games updated")


def backfill_shot_times(conn, seasons, limit=None):
    """Adds period, game time and the shooting side to shot_hist rows stored before those columns existed (score-state
    splits need them). Same shape as backfill_shot_locations: one request per game, resumable through
    shot_hist_game.timed, run by hand."""
    with conn.cursor() as cur:
        cur.execute("SELECT game_id, season_id FROM shot_hist_game WHERE NOT timed AND season_id = ANY(%s) "
                    "ORDER BY season_id, game_id", (seasons,))
        todo = cur.fetchall()
    if limit:
        todo = todo[:limit]
    print(f"shot time backfill: {len(todo)} games to process", flush=True)
    done = 0
    started = time.time()
    with ThreadPoolExecutor(max_workers=2) as pool, conn.cursor() as cur:
        for i, (game_id, pbp) in enumerate(pool.map(fetch_pbp, [t[0] for t in todo]), 1):
            rows = shot_hist_rows(game_id, None, pbp)
            cur.executemany("UPDATE shot_hist SET period = %s, time_sec = %s, is_home = %s WHERE game_id = %s AND event_id = %s",
                            [(r[15], r[16], r[17], r[0], r[1]) for r in rows])
            cur.execute("UPDATE shot_hist_game SET timed = true WHERE game_id = %s", (game_id,))
            conn.commit()
            done += 1
            if i % 50 == 0:
                rate = i / (time.time() - started)
                print(f"  {i}/{len(todo)} ({(len(todo) - i) / rate / 60:.0f} min left)", flush=True)
    print(f"shot time backfill: {done} games updated")


def goalie_rows(game_id, box):
    """One goalie_game row per goalie who actually played (backups who sat have 0 ice time)."""
    rows = []
    for side, other in (("homeTeam", "awayTeam"), ("awayTeam", "homeTeam")):
        team, opp = box[side]["abbrev"], box[other]["abbrev"]
        for p in box["playerByGameStats"][side].get("goalies", []):
            toi = toi_to_sec(p.get("toi"))
            if not toi:
                continue
            rows.append((
                p["playerId"], config.SEASON_ID, game_id, box["gameDate"], team, opp,
                side == "homeTeam", p.get("starter"), p.get("decision"), p.get("shotsAgainst"),
                p.get("saves"), p.get("goalsAgainst"), toi, p.get("evenStrengthGoalsAgainst"),
                p.get("powerPlayGoalsAgainst"), p.get("shorthandedGoalsAgainst"),
            ))
    return rows


def ingest_games(conn):
    """Store every skater's line for each finished game: one boxscore request per game."""
    todo = schedule_final_game_ids(conn)
    print(f"games: fetching {len(todo)} boxscores")

    with ThreadPoolExecutor(max_workers=2) as pool, conn.cursor() as cur:
        for i, (game_id, box) in enumerate(pool.map(fetch_boxscore, todo), 1):
            cur.executemany(
                """
                INSERT INTO skater_game (player_id, season_id, game_id, game_date, team,
                    opponent, is_home, goals, assists, points, shots, plus_minus, pim,
                    toi_sec, hits, blocked_shots, takeaways, giveaways)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (player_id, game_id) DO UPDATE SET
                    goals=EXCLUDED.goals, assists=EXCLUDED.assists, points=EXCLUDED.points,
                    shots=EXCLUDED.shots, plus_minus=EXCLUDED.plus_minus, pim=EXCLUDED.pim,
                    toi_sec=EXCLUDED.toi_sec, hits=EXCLUDED.hits,
                    blocked_shots=EXCLUDED.blocked_shots, takeaways=EXCLUDED.takeaways,
                    giveaways=EXCLUDED.giveaways
                """,
                box_rows(game_id, box),
            )
            cur.executemany(
                """
                INSERT INTO goalie_game (player_id, season_id, game_id, game_date, team, opponent,
                    is_home, started, decision, shots_against, saves, goals_against, toi_sec,
                    ev_goals_against, pp_goals_against, sh_goals_against)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (player_id, game_id) DO UPDATE SET
                    started=EXCLUDED.started, decision=EXCLUDED.decision,
                    shots_against=EXCLUDED.shots_against, saves=EXCLUDED.saves,
                    goals_against=EXCLUDED.goals_against, toi_sec=EXCLUDED.toi_sec,
                    ev_goals_against=EXCLUDED.ev_goals_against,
                    pp_goals_against=EXCLUDED.pp_goals_against,
                    sh_goals_against=EXCLUDED.sh_goals_against
                """,
                goalie_rows(game_id, box),
            )
            conn.commit()  # a game is stored all-or-nothing, so re-runs never see half a game
            if i % 25 == 0:
                print(f"  {i}/{len(todo)}", flush=True)


FIRST_NHL_SEASON = 1917
NO_SEASON = {20042005}  # the lockout year: nothing to fetch
SEASON_HISTORY_REFRESH = 2  # finished seasons never change; only the latest few are fetched again


def ingest_career_seasons(conn):
    """Every skater's regular-season line for every NHL season: one request per season."""
    have = {r[0] for r in conn.execute("SELECT DISTINCT season_id FROM career_season")}
    recent = {config.SEASON_ID - 10001 * i for i in range(SEASON_HISTORY_REFRESH)}
    todo = [s for s in (y * 10000 + y + 1 for y in range(FIRST_NHL_SEASON, config.SEASON_ID // 10000 + 1))
            if s not in NO_SEASON and (s not in have or s in recent)]
    for season in todo:
        data = get_json(f"{config.STATS_API}/skater/summary", limit=-1,
                        cayenneExp=f"seasonId={season} and gameTypeId={config.GAME_TYPE}")
        rows = [(r["playerId"], season, r.get("teamAbbrevs"), r["gamesPlayed"] or 0,
                 r["goals"] or 0, r["assists"] or 0, r["points"] or 0) for r in data["data"]]
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO career_season (player_id, season_id, team, games_played, goals, assists, points)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (player_id, season_id) DO UPDATE SET team=EXCLUDED.team,
                       games_played=EXCLUDED.games_played, goals=EXCLUDED.goals,
                       assists=EXCLUDED.assists, points=EXCLUDED.points""",
                rows)
        conn.commit()
        time.sleep(0.5)
    print(f"career seasons: fetched {len(todo)} season(s)")


FIRST_TRACKED_SEASON = 2005  # hits, blocks, takeaways and giveaways were not counted before 2005-06


def ingest_defense_seasons(conn):
    """Hits, blocks, takeaways and giveaways for every skater-season since tracking began."""
    have = {r[0] for r in conn.execute("SELECT DISTINCT season_id FROM defense_season")}
    recent = {config.SEASON_ID - 10001 * i for i in range(SEASON_HISTORY_REFRESH)}
    todo = [s for s in (y * 10000 + y + 1 for y in range(FIRST_TRACKED_SEASON, config.SEASON_ID // 10000 + 1))
            if s not in have or s in recent]
    for season in todo:
        data = get_json(f"{config.STATS_API}/skater/realtime", limit=-1,
                        cayenneExp=f"seasonId={season} and gameTypeId={config.GAME_TYPE}")
        rows = [(r["playerId"], season, r.get("teamAbbrevs"), r.get("positionCode"), r["gamesPlayed"] or 0,
                 r.get("timeOnIcePerGame"), r["hits"] or 0, r["blockedShots"] or 0,
                 r["takeaways"] or 0, r["giveaways"] or 0) for r in data["data"]]
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO defense_season (player_id, season_id, team, position, games_played,
                       toi_per_game_sec, hits, blocked_shots, takeaways, giveaways)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (player_id, season_id) DO UPDATE SET team=EXCLUDED.team,
                       position=EXCLUDED.position, games_played=EXCLUDED.games_played,
                       toi_per_game_sec=EXCLUDED.toi_per_game_sec, hits=EXCLUDED.hits,
                       blocked_shots=EXCLUDED.blocked_shots, takeaways=EXCLUDED.takeaways,
                       giveaways=EXCLUDED.giveaways""",
                rows)
        conn.commit()
        time.sleep(0.5)
    print(f"defense seasons: fetched {len(todo)} season(s)")


def ingest_era_adjusted(conn):
    """Era-adjusted career goals, assists and points for every skater (regular season), from career_season."""
    rows = era.load_rows(conn)
    rates = era.league_rates(rows)
    fac = era.factors(rates, era.reference_rates(rates, config.SEASON_ID - 10001))
    adj = era.adjust_careers(rows, fac)
    with conn.cursor() as cur:
        cur.executemany(
            """UPDATE career_skater SET adj_goals = %s, adj_assists = %s, adj_points = %s, adj_points_per_game = %s
               WHERE player_id = %s AND game_type = 2""",
            [(a["adj_goals"], a["adj_assists"], a["adj_points"], a["adj_points_per_game"], pid) for pid, a in adj.items()])
    conn.commit()
    print(f"era-adjusted: {len(adj)} skaters")


FIRST_NHL_YEAR = 1917
NOTABLE_FILTER = "(goals>=3 or assists>=3 or points>=4)"


NOTABLE_WORKERS = 4  # each list takes several seconds to build on the NHL's side, so a few at once keep the first run under ten minutes


def _fetch_notable(season, game_type):
    return get_json(f"{config.STATS_API}/skater/summary", isGame="true", limit=-1,
                    cayenneExp=f"gameTypeId={game_type} and seasonId={season} and {NOTABLE_FILTER}")["data"]


def ingest_notable_games(conn):
    """Every skater game with 3+ goals, 3+ assists or 4+ points, back to 1917-18 (regular season and playoffs). Finished seasons are
    fetched once; the season in progress is re-read each run, since new hat tricks keep arriving."""
    done = {tuple(r) for r in conn.execute("SELECT season_id, game_type FROM notable_game_fetched").fetchall()}
    todo = [(y * 10000 + y + 1, gt) for y in range(FIRST_NHL_YEAR, config.SEASON_ID // 10000 + 1) for gt in (2, 3)
            if (y * 10000 + y + 1, gt) not in done]
    with ThreadPoolExecutor(NOTABLE_WORKERS) as pool:
        for (season, game_type), data in zip(todo, pool.map(lambda t: _fetch_notable(*t), todo)):  # results arrive in order; writes stay on this thread
            rows = [(r["playerId"], r["gameId"], season, game_type, r["gameDate"], r["skaterFullName"], r.get("positionCode"),
                     r.get("teamAbbrev"), r.get("opponentTeamAbbrev"), r.get("homeRoad"), r["goals"] or 0, r["assists"] or 0, r["points"] or 0)
                    for r in data]
            with conn.cursor() as cur:
                if rows:
                    cur.executemany(
                        """INSERT INTO notable_game (player_id, game_id, season_id, game_type, game_date, name, position, team, opponent,
                                                     home_road, goals, assists, points)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                           ON CONFLICT (player_id, game_id) DO UPDATE SET name=EXCLUDED.name, position=EXCLUDED.position, team=EXCLUDED.team,
                               opponent=EXCLUDED.opponent, home_road=EXCLUDED.home_road, goals=EXCLUDED.goals, assists=EXCLUDED.assists,
                               points=EXCLUDED.points""", rows)
                if season < config.SEASON_ID:
                    cur.execute("INSERT INTO notable_game_fetched (season_id, game_type) VALUES (%s, %s) ON CONFLICT DO NOTHING", (season, game_type))
            conn.commit()
    print(f"notable games: fetched {len(todo)} season/game-type lists")


def ingest_records(conn):
    """Writes records.py's figures onto career_skater: big-game counts (both game types), milestone and best seasons and the rookie
    line (regular season), and goals and assists per game."""
    cols = [c for c, _ in records.COLUMNS if c not in records.RATE_COLUMNS]
    # Start from a clean slate so a player who drops out of a list (a corrected game, a changed rule) doesn't keep an old figure.
    conn.execute("UPDATE career_skater SET " + ", ".join(f"{c} = NULL" for c in cols))
    games = [dict(zip(("player_id", "game_type", "goals", "assists", "points"), r)) for r in conn.execute(
        "SELECT player_id, game_type, goals, assists, points FROM notable_game").fetchall()]
    seasons = [dict(zip(("player_id", "season_id", "games_played", "goals", "assists", "points"), r)) for r in conn.execute(
        "SELECT player_id, season_id, games_played, goals, assists, points FROM career_season").fetchall()]
    births = dict(conn.execute("SELECT player_id, birth_date FROM career_skater WHERE game_type = 2").fetchall())
    counts = records.game_counts(games)
    figures = records.season_figures(seasons, config.SEASON_ID)
    rookies = records.rookie_lines(seasons, births)
    with conn.cursor() as cur:
        for game_type in (2, 3):
            # Everyone with a career row gets zeros, not blanks: "no hat tricks" is a real answer, unlike an unknown.
            cur.execute("SELECT player_id FROM career_skater WHERE game_type = %s", (game_type,))
            for (pid,) in cur.fetchall():
                row = {**dict.fromkeys(records.GAME_COLUMNS, 0), **counts.get((pid, game_type), {})}
                if game_type == 2:
                    row.update(figures.get(pid) or {})
                    row.update(rookies.get(pid) or {})
                if not row:
                    continue
                cur.execute(f"UPDATE career_skater SET {', '.join(f'{c} = %s' for c in row)} WHERE player_id = %s AND game_type = %s",
                            [*row.values(), pid, game_type])
        cur.execute("""UPDATE career_skater SET goals_per_game = round(goals::numeric / NULLIF(games_played, 0), 3),
                                                assists_per_game = round(assists::numeric / NULLIF(games_played, 0), 3)""")
    conn.commit()
    print(f"records: {len(counts)} players with big games, {len(figures)} with seasons, {len(rookies)} rookie lines")


# The Coyotes' games count toward the same franchise as Utah, so head-to-head history carries over the move.
TEAM_ALIASES = {"Arizona Coyotes": "UTA", "Utah Hockey Club": "UTA"}


def ingest_team_abbrevs(conn):
    """Give past-season team results an abbreviation and an opponent (each game has one row per team)."""
    names = {name: abbrev for abbrev, name in conn.execute(
        "SELECT abbrev, name FROM team_season WHERE season_id = %s", (config.SEASON_ID,))}
    names.update(TEAM_ALIASES)
    with conn.cursor() as cur:
        cur.executemany("UPDATE team_game_hist SET team = %s WHERE team_name = %s AND team IS NULL",
                        [(abbrev, name) for name, abbrev in names.items()])
        cur.execute("""UPDATE team_game_hist t SET opponent = o.team FROM team_game_hist o
                       WHERE o.game_id = t.game_id AND o.team_name <> t.team_name AND t.opponent IS NULL""")
        cur.execute("SELECT count(*) FROM team_game_hist WHERE team IS NULL OR opponent IS NULL")
        loose = cur.fetchone()[0]
    conn.commit()
    print(f"team abbreviations: {loose} past team-games still unmatched")


def ingest_home_flags(conn):
    """Whether each past team-game was at home. The team summary report carries it (homeRoad), one request a season."""
    for back in range(1, HISTORY_SEASONS + 1):
        season = config.SEASON_ID - 10001 * back
        have = conn.execute("SELECT count(*) FROM team_game_hist WHERE season_id = %s AND is_home IS NULL", (season,)).fetchone()[0]
        if not have:
            continue
        data = get_json(f"{config.STATS_API}/team/summary", isGame="true", limit=-1,
                        cayenneExp=f"seasonId={season} and gameTypeId={config.GAME_TYPE}")["data"]
        with conn.cursor() as cur:
            cur.executemany("UPDATE team_game_hist SET is_home = %s WHERE team_name = %s AND game_id = %s",
                            [(r["homeRoad"] == "H", r["teamFullName"], r["gameId"]) for r in data if r.get("homeRoad")])
        conn.commit()
        print(f"home flags {season}: {len(data)} team games")
        time.sleep(1)


def ingest_game_hist(conn, seasons=None, limit=None):
    """Regular-season results from 2005-06 up to the seasons stored game by game (see oldgames.py): each club's season
    schedule, a request per team-season. Past seasons never change, so each is fetched once and a run cut short resumes."""
    stored_from = config.SEASON_ID - 40004   # the oldest season team_game_hist has
    seasons = seasons or [s for s in range(oldgames.FIRST_SEASON, stored_from, 10001) if s != 20042005]
    seasons = [s for s in seasons if s != 20042005]   # the lockout year had no season
    teams = [r[0] for r in conn.execute("SELECT abbrev FROM team_season WHERE season_id = %s ORDER BY abbrev", (config.SEASON_ID,))]
    done = {tuple(r) for r in conn.execute("SELECT team, season_id FROM game_hist_fetched")}
    jobs = [(t, s) for s in seasons for t in teams if (t, s) not in done]
    if limit:
        jobs = jobs[:limit]
    print(f"game history: {len(jobs)} team-seasons to fetch", flush=True)

    def fetch(job):
        team, season = job
        try:
            return job, get_json(f"{config.WEB_API}/club-schedule-season/{oldgames.code_in_season(team, season)}/{season}")
        except requests.HTTPError:
            return job, {}

    started = time.time()
    with ThreadPoolExecutor(max_workers=2) as pool, conn.cursor() as cur:
        for n, ((team, season), data) in enumerate(pool.map(fetch, jobs), 1):
            cur.executemany(
                """INSERT INTO game_hist (game_id, season_id, game_date, home, away, home_score, away_score, last_period)
                   VALUES (%(game_id)s, %(season_id)s, %(game_date)s, %(home)s, %(away)s, %(home_score)s, %(away_score)s, %(last_period)s)
                   ON CONFLICT DO NOTHING""", oldgames.parse_schedule(data))
            cur.execute("INSERT INTO game_hist_fetched (team, season_id) VALUES (%s, %s) ON CONFLICT DO NOTHING", (team, season))
            if n % 25 == 0:
                conn.commit()
                left = (len(jobs) - n) / (n / (time.time() - started)) / 60
                print(f"  {n}/{len(jobs)} ({left:.0f} min left)", flush=True)
        conn.commit()
    total = conn.execute("SELECT count(*) FROM game_hist").fetchone()[0]
    print(f"game history: {total} games stored", flush=True)


PROSPECT_FRESH_HOURS = 18   # a prospect fetched this recently is skipped, so an interrupted run resumes


def store_prospect_seasons(cur, pid, seasons):
    """Save a prospect's season rows (prospects.parse_landing), keeping the games and points from before a change so the nightly
    alerts can say what moved."""
    cur.executemany(
        """INSERT INTO prospect_season (player_id, season_id, game_type, league, team_name, games, goals, assists, points,
                                        pim, plus_minus, wins, save_pct, gaa)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (player_id, season_id, game_type, league, team_name) DO UPDATE SET
               prev_games = CASE WHEN EXCLUDED.games <> prospect_season.games THEN prospect_season.games ELSE prospect_season.prev_games END,
               prev_points = CASE WHEN EXCLUDED.games <> prospect_season.games THEN prospect_season.points ELSE prospect_season.prev_points END,
               changed_at = CASE WHEN EXCLUDED.games <> prospect_season.games THEN now() ELSE prospect_season.changed_at END,
               games = EXCLUDED.games,
               goals = EXCLUDED.goals, assists = EXCLUDED.assists, points = EXCLUDED.points, pim = EXCLUDED.pim,
               plus_minus = EXCLUDED.plus_minus, wins = EXCLUDED.wins, save_pct = EXCLUDED.save_pct, gaa = EXCLUDED.gaa""",
        [(pid, s["season_id"], s["game_type"], s["league"] or "", s["team_name"], s["games"], s["goals"], s["assists"],
          s["points"], s["pim"], s["plus_minus"], s["wins"], s["save_pct"], s["gaa"]) for s in seasons])


def ingest_prospects(conn):
    """Every NHL team's prospect list, then each prospect's draft details and season-by-season stats (the nightly run
    refreshes all of them: a few hundred requests, committed as it goes, and a run cut short resumes where it stopped).
    Prospects who drop off every list keep their rows with on_list = false."""
    teams = [r[0] for r in conn.execute("SELECT abbrev FROM team_season WHERE season_id = %s ORDER BY abbrev", (config.SEASON_ID,))]
    bios = {}
    for team in teams:
        try:
            data = get_json(f"{config.WEB_API}/prospects/{team}")
        except requests.HTTPError as e:
            print(f"prospects {team}: {e}", flush=True)
            continue
        for p in prospectlib.parse_list(data):
            bios[p["player_id"]] = {**p, "team": team}
        time.sleep(0.2)
    print(f"prospects: {len(bios)} on {len(teams)} teams' lists", flush=True)

    def fetch(pid):
        try:
            return pid, get_json(f"{config.WEB_API}/player/{pid}/landing")
        except requests.HTTPError:
            return pid, None

    with conn.cursor() as cur:
        # who is on a list now; everyone else keeps their rows with on_list = false, except players found from the draft (from_draft),
        # who are on no list but stay prospects until they have played in the NHL
        cur.execute("""UPDATE prospect p SET on_list = (p.player_id = ANY(%s) OR (p.from_draft AND NOT EXISTS (
                           SELECT 1 FROM prospect_season s WHERE s.player_id = p.player_id AND s.league = 'NHL' AND s.games > 0)))""",
                    (list(bios),))
        # a run that was interrupted resumes where it stopped: prospects fetched in the last PROSPECT_FRESH_HOURS are skipped
        cur.execute("SELECT player_id FROM prospect WHERE updated_at > now() - make_interval(hours => %s)", (PROSPECT_FRESH_HOURS,))
        fresh = {r[0] for r in cur.fetchall()}
    todo = [pid for pid in bios if pid not in fresh]
    print(f"prospects: {len(todo)} to fetch, {len(bios) - len(todo)} fetched recently", flush=True)
    started = time.time()
    with ThreadPoolExecutor(max_workers=2) as pool, conn.cursor() as cur:
        for n, (pid, landing) in enumerate(pool.map(fetch, todo), 1):
            b = bios[pid]
            draft, seasons = prospectlib.parse_landing(landing) if landing else (None, [])
            drafted = tuple(draft[k] for k in ("year", "round", "pick", "overall", "team")) if draft else (None,) * 5
            cur.execute(
                """INSERT INTO prospect (player_id, team, name, position, shoots, birth_date, birth_country, height_in, weight_lb,
                                         headshot, draft_year, draft_round, draft_pick, draft_overall, draft_team, on_list, updated_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true,now())
                   ON CONFLICT (player_id) DO UPDATE SET team = EXCLUDED.team, name = EXCLUDED.name, position = EXCLUDED.position,
                       shoots = EXCLUDED.shoots, birth_date = EXCLUDED.birth_date, birth_country = EXCLUDED.birth_country,
                       height_in = EXCLUDED.height_in, weight_lb = EXCLUDED.weight_lb, headshot = EXCLUDED.headshot,
                       draft_year = coalesce(EXCLUDED.draft_year, prospect.draft_year), draft_round = coalesce(EXCLUDED.draft_round, prospect.draft_round),
                       draft_pick = coalesce(EXCLUDED.draft_pick, prospect.draft_pick), draft_overall = coalesce(EXCLUDED.draft_overall, prospect.draft_overall),
                       draft_team = coalesce(EXCLUDED.draft_team, prospect.draft_team), on_list = true, updated_at = now()""",
                (pid, b["team"], b["name"], b["position"], b["shoots"], b["birth_date"], b["birth_country"], b["height_in"],
                 b["weight_lb"], b["headshot"], *drafted))
            store_prospect_seasons(cur, pid, seasons)
            if n % 25 == 0:
                conn.commit()
                left = (len(todo) - n) / (n / (time.time() - started)) / 60
                print(f"  {n}/{len(todo)} ({left:.0f} min left)", flush=True)
        conn.commit()
    print(f"prospects: stored {len(bios)}", flush=True)


PICK_RETRY_DAYS = 7   # a pick that could not be matched to a player is asked about again after this long (the NHL adds players over time)
PLAYER_SEARCH = "https://search.d3.nhle.com/api/v1/search/player"


def resolve_pick(pick):
    """(player id, landing record) for a draft pick, or (None, None): the pick's name is searched, and a candidate is accepted only
    when his landing record says he was drafted in that year at that overall pick. When the exact name finds nobody (the pick list
    says 'Thomas', the NHL's records say 'Tommy'), the last name is searched and the same check applies."""
    for query, loose in ((pick["name"], False), (prospectlib.last_word(pick["name"]), True)):
        if not query:
            continue
        try:
            results = get_json(PLAYER_SEARCH, culture="en-us", limit=10, q=query)
        except requests.RequestException:
            continue
        for pid in prospectlib.search_candidates(pick["name"], results, loose=loose)[:4]:
            time.sleep(0.2)
            try:
                landing = get_json(f"{config.WEB_API}/player/{pid}/landing")
            except requests.HTTPError:
                continue
            if prospectlib.confirms_pick(landing, pick["year"], pick["overall"]):
                return pid, landing
    return None, None


def ingest_draft_picks(conn, years=None):
    """Prospect pages for the drafted players that the NHL's team prospect lists leave out. The lists hold only some of a draft class
    (about a quarter of 2026's); the draft's pick list names every player but carries no player ids, so each pick that has no stored
    prospect is matched by name and confirmed by his draft year and pick number (resolve_pick), then stored with his bio, draft details
    and every season line, marked from_draft. By default the latest draft; `years` picks others. Safe to repeat: matched picks are
    remembered, unmatched ones are retried weekly."""
    teams = {r[0] for r in conn.execute("SELECT abbrev FROM team_season WHERE season_id = %s", (config.SEASON_ID,))}
    if years is None:
        latest = get_json(f"{config.WEB_API}/draft/picks/now").get("draftYear")
        years = [latest] if latest else []
    for year in years:
        try:
            picks = prospectlib.parse_picks(get_json(f"{config.WEB_API}/draft/picks/{year}/all"))
        except requests.HTTPError as e:
            print(f"draft picks {year}: {e}", flush=True)
            continue
        with conn.cursor() as cur:
            cur.execute("SELECT draft_overall FROM prospect WHERE draft_year = %s AND draft_overall IS NOT NULL", (year,))
            have = {r[0] for r in cur.fetchall()}
            cur.execute("""SELECT overall FROM draft_pick_lookup WHERE draft_year = %s
                           AND (player_id IS NOT NULL OR tried_at > now() - make_interval(days => %s))""", (year, PICK_RETRY_DAYS))
            skip = {r[0] for r in cur.fetchall()}
        todo = [p for p in picks if p["overall"] not in have and p["overall"] not in skip]
        print(f"draft {year}: {len(picks)} picks, {len(have)} already stored, {len(todo)} to look up", flush=True)
        found = 0
        with conn.cursor() as cur:
            for n, pick in enumerate(todo, 1):
                pid, landing = resolve_pick(pick)
                if pid:
                    draft, seasons = prospectlib.parse_landing(landing)
                    bio = prospectlib.parse_bio(landing)
                    d = tuple(draft[k] for k in ("year", "round", "pick", "overall", "team"))
                    cur.execute(
                        """INSERT INTO prospect (player_id, team, name, position, shoots, birth_date, birth_country, height_in, weight_lb,
                                                 headshot, draft_year, draft_round, draft_pick, draft_overall, draft_team, on_list, from_draft, updated_at)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true,now())
                           ON CONFLICT (player_id) DO UPDATE SET headshot = coalesce(EXCLUDED.headshot, prospect.headshot),
                               draft_year = coalesce(EXCLUDED.draft_year, prospect.draft_year), draft_round = coalesce(EXCLUDED.draft_round, prospect.draft_round),
                               draft_pick = coalesce(EXCLUDED.draft_pick, prospect.draft_pick), draft_overall = coalesce(EXCLUDED.draft_overall, prospect.draft_overall),
                               draft_team = coalesce(EXCLUDED.draft_team, prospect.draft_team), updated_at = now()""",
                        (pid, prospectlib.class_team(landing, pick, teams), bio["name"], bio["position"], bio["shoots"], bio["birth_date"],
                         bio["birth_country"], bio["height_in"], bio["weight_lb"], bio["headshot"], *d, not prospectlib.reached_nhl(seasons)))
                    store_prospect_seasons(cur, pid, seasons)
                    found += 1
                cur.execute(
                    """INSERT INTO draft_pick_lookup (draft_year, overall, player_id, tried_at) VALUES (%s, %s, %s, now())
                       ON CONFLICT (draft_year, overall) DO UPDATE SET player_id = EXCLUDED.player_id, tried_at = now()""",
                    (year, pick["overall"], pid))
                if n % 20 == 0:
                    conn.commit()
                    print(f"  {n}/{len(todo)} looked up, {found} matched", flush=True)
                time.sleep(0.2)
        conn.commit()
        print(f"draft {year}: matched {found} of {len(todo)} new picks", flush=True)


EDGE_FIRST_SEASON = 20212022   # the NHL's tracking data starts here
EDGE_BASE = f"{config.WEB_API}/edge"
EDGE_REFRESH_WINDOW_HOURS = 30   # keep refreshing a player for this long after his latest game: the NHL's tracking lags the box score


def edge_get(path):
    """One EDGE response, or None when the NHL has none for that player and season (HTTP 404)."""
    try:
        return get_json(f"{EDGE_BASE}/{path}")
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 404:
            return None
        raise


# Columns only the two speed-detail endpoints fill. The nightly run refreshes the core stats from the summary
# endpoint and these only weekly: each skater needs three requests otherwise, and the NHL allows about 70 a minute.
EDGE_EXTRA_COLUMNS = {"avg_shot_mph", "avg_shot_pctile", "shots_100_plus", "shots_90_100", "shots_80_90", "shots_70_80",
                      "bursts_22_plus", "bursts_22_pctile", "bursts_20_22", "bursts_18_20",
                      "top_shot_game_id", "top_speed_game_id"}
# The speed endpoints also carry the top speeds with more decimals, and the games they happened in.
EDGE_REFINED_COLUMNS = {"top_shot_mph", "top_shot_pctile", "top_shot_date", "top_speed_mph", "top_speed_pctile", "top_speed_date"}
EDGE_EXTRAS_REFRESH_DAYS = 7


def fetch_edge_skater(job):
    """The summary response: top shot and speed, distance, zone time, shots."""
    player_id, season = job
    return job, [edge_get(f"skater-detail/{player_id}/{season}/{config.GAME_TYPE}")]


def fetch_edge_skater_extras(job):
    """The two speed-detail responses: bursts, average shot speed and shot-speed bands."""
    player_id, season = job
    tail = f"{player_id}/{season}/{config.GAME_TYPE}"
    skating = edge_get(f"skater-skating-speed-detail/{tail}")
    time.sleep(0.15)
    return job, [skating, edge_get(f"skater-shot-speed-detail/{tail}")]


def fetch_edge_goalie(job):
    player_id, season = job
    return job, [edge_get(f"goalie-detail/{player_id}/{season}/{config.GAME_TYPE}")]


def ensure_edge_columns(conn):
    for table, cols in (("edge_skater_season", edge.SKATER_COLUMNS), ("edge_goalie_season", edge.GOALIE_COLUMNS)):
        for col, sql_type in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {sql_type}")
    conn.commit()


def edge_current_candidates(last_game, fetched, window_hours=EDGE_REFRESH_WINDOW_HOURS):
    """Current-season players whose tracking stats need (re)fetching: anyone never fetched, and anyone who was
    last fetched less than `window_hours` after the start of his latest game. last_game: {player_id: start of
    his latest game}; fetched: {player_id: when we last fetched him}. Past that window the tracking data has
    caught up with the box score, so the player is left alone until he plays again."""
    return [p for p, started in last_game.items()
            if p not in fetched or fetched[p] < started + timedelta(hours=window_hours)]


def edge_jobs(conn, seasons, limit=None):
    """(skater jobs, goalie jobs): player-seasons still to fetch. Past seasons are fetched once; the current
    season again for players who have played since we last looked."""
    skaters, goalies = [], []
    for season in seasons:
        have = {r[0]: r[1] for r in conn.execute(
            "SELECT player_id, fetched_at FROM edge_skater_season WHERE season_id = %s", (season,))}
        if season == config.SEASON_ID:
            last_game = {r[0]: r[1] for r in conn.execute(
                """SELECT g.player_id, max(m.start_time) FROM skater_game g JOIN game m USING (game_id)
                   WHERE g.season_id = %s GROUP BY g.player_id""", (season,))}
            ids = edge_current_candidates(last_game, have)
        else:
            ids = [r[0] for r in conn.execute(
                "SELECT player_id FROM career_season WHERE season_id = %s AND games_played > 0", (season,)) if r[0] not in have]
        skaters += [(p, season) for p in ids]

        have_g = {r[0]: r[1] for r in conn.execute(
            "SELECT player_id, fetched_at FROM edge_goalie_season WHERE season_id = %s", (season,))}
        if season == config.SEASON_ID:
            last_game = {r[0]: r[1] for r in conn.execute(
                """SELECT g.player_id, max(m.start_time) FROM goalie_game g JOIN game m USING (game_id)
                   WHERE g.season_id = %s GROUP BY g.player_id""", (season,))}
            gids = edge_current_candidates(last_game, have_g)
        else:
            gids = [p for p in _season_player_ids("goalie", season) if p not in have_g]
        goalies += [(p, season) for p in gids]
    if limit:
        skaters, goalies = skaters[:limit], goalies[: max(1, limit // 10)]
    return skaters, goalies


def edge_extras_jobs(conn, seasons, limit=None):
    """Skater-seasons that have core stats but not the speed-detail extras (or, for the current season, whose
    extras are a week old)."""
    jobs = [(p, s) for p, s in conn.execute(
        """SELECT player_id, season_id FROM edge_skater_season
           WHERE has_data AND season_id = ANY(%s)
             AND (extras_at IS NULL OR (season_id = %s AND extras_at < now() - make_interval(days => %s)))
           ORDER BY season_id DESC, player_id""", (seasons, config.SEASON_ID, EDGE_EXTRAS_REFRESH_DAYS))]
    return jobs[:limit] if limit else jobs


def ingest_edge(conn, seasons, limit=None, extras=True):
    """Tracking stats (shot speed, skating speed, distance, zone time) for skaters and goalies. Core stats come
    first for everyone; the speed extras follow. Past seasons are fetched once (see `ingest.py backfill-edge`);
    the nightly run only tops up the current season."""
    ensure_edge_columns(conn)
    skater_jobs, goalie_jobs = edge_jobs(conn, seasons, limit)
    print(f"edge: {len(skater_jobs)} skater-seasons and {len(goalie_jobs)} goalie-seasons to fetch", flush=True)
    started, done = time.time(), 0

    def progress(total):
        nonlocal done
        done += 1
        if done % 100 == 0:
            left = (total - done) / (done / (time.time() - started)) / 60
            print(f"  {done}/{total} ({left:.0f} min left)", flush=True)

    def upsert(kind, columns, skip=()):
        names = [c for c, _ in columns if c not in skip]
        return names, (
            f"INSERT INTO edge_{kind}_season (player_id, season_id, has_data, fetched_at, {', '.join(names)}) "
            f"VALUES (%s, %s, %s, now(), {', '.join(['%s'] * len(names))}) "
            f"ON CONFLICT (player_id, season_id) DO UPDATE SET has_data = EXCLUDED.has_data, fetched_at = now(), "
            + ", ".join(f"{c} = EXCLUDED.{c}" for c in names))

    total = len(skater_jobs) + len(goalie_jobs)
    # Skaters: core stats only (the extras columns are left as they are)
    names, sql = upsert("skater", edge.SKATER_COLUMNS, skip=EDGE_EXTRA_COLUMNS)
    with ThreadPoolExecutor(max_workers=2) as pool, conn.cursor() as cur:
        for (player_id, season), responses in pool.map(fetch_edge_skater, skater_jobs):
            row = edge.parse_skater(responses[0], None, None)
            cur.execute(sql, (player_id, season, responses[0] is not None, *(row[c] for c in names)))
            conn.commit()
            progress(total)
    names, sql = upsert("goalie", edge.GOALIE_COLUMNS)
    with ThreadPoolExecutor(max_workers=2) as pool, conn.cursor() as cur:
        for (player_id, season), responses in pool.map(fetch_edge_goalie, goalie_jobs):
            row = edge.parse_goalie(responses[0])
            cur.execute(sql, (player_id, season, responses[0] is not None, *(row[c] for c in names)))
            conn.commit()
            progress(total)

    if extras:
        extra_jobs = edge_extras_jobs(conn, seasons, limit)
        print(f"edge: {len(extra_jobs)} skater-seasons need the speed extras", flush=True)
        total, done, started = len(extra_jobs), 0, time.time()
        names = sorted(EDGE_EXTRA_COLUMNS)
        refined = sorted(EDGE_REFINED_COLUMNS)
        sql = ("UPDATE edge_skater_season SET extras_at = now(), "
               + ", ".join(f"{c} = %s" for c in names)
               + ", " + ", ".join(f"{c} = COALESCE(%s, {c})" for c in refined)
               + " WHERE player_id = %s AND season_id = %s")
        with ThreadPoolExecutor(max_workers=2) as pool, conn.cursor() as cur:
            for (player_id, season), (skating, shot) in pool.map(fetch_edge_skater_extras, extra_jobs):
                row = edge.parse_skater(None, skating, shot)
                cur.execute(sql, (*(row[c] for c in names), *(row[c] for c in refined), player_id, season))
                conn.commit()
                progress(total)
    print(f"edge: finished, {done} fetched in the last pass")


SEASON_LEADERBOARD_FIRST = 20052006   # first season with hits, blocks and the other tracked stats (the NHL's modern era)


def past_season_ids(current=None, first=SEASON_LEADERBOARD_FIRST):
    """Every season from `first` up to (not including) the current one, oldest first."""
    return list(range(first, (current or config.SEASON_ID), 10001))


def backfill_seasons(conn, seasons):
    """Full-season skater and goalie leaderboards for past seasons, so the leaderboards can show them. A finished season
    never changes, so one with rows already is skipped. The ingest functions read config.SEASON_ID, so it is pointed at each
    season in turn (and put back after)."""
    real = config.SEASON_ID
    try:
        for season in seasons:
            have_skaters = conn.execute("SELECT 1 FROM skater_season WHERE season_id = %s LIMIT 1", (season,)).fetchone()
            have_goalies = conn.execute("SELECT 1 FROM goalie_season WHERE season_id = %s LIMIT 1", (season,)).fetchone()
            if have_skaters and have_goalies:
                print(f"{season}: already loaded")
                continue
            config.SEASON_ID = season
            print(f"{season}: loading")
            if not have_skaters:
                ingest_season(conn)
            if not have_goalies:
                ingest_goalie_season(conn)
    finally:
        config.SEASON_ID = real


def parse_backfill_args(args, default_seasons):
    """(seasons, limit) from `[20222023,20232024,...] [--limit N]`. The number after --limit is the limit, never a season."""
    limit = None
    rest = list(args)
    if "--limit" in rest:
        i = rest.index("--limit")
        limit = int(rest[i + 1])
        del rest[i:i + 2]
    wanted = [a for a in rest if a.isdigit() or "," in a]
    seasons = [int(x) for x in wanted[0].split(",")] if wanted else default_seasons
    return seasons, limit


def toi_rows(data, season_id):
    """skater_game_toi tuples from the stats API's per-game time-on-ice rows."""
    return [(r["playerId"], r["gameId"], season_id, r["gameDate"], r["teamAbbrev"], r.get("positionCode"),
             r["evTimeOnIce"] or 0, r["ppTimeOnIce"] or 0, r["shTimeOnIce"] or 0, r.get("otTimeOnIce") or 0,
             r["timeOnIce"] or 0, r.get("shifts")) for r in data]


def ingest_toi(conn):
    """Even-strength, power-play and shorthanded ice time for every skater game this season: one request for the
    whole season, upserted (it is cheap, and it picks up the NHL's later corrections)."""
    data = get_json(f"{config.STATS_API}/skater/timeonice", isGame="true", limit=-1,
                    cayenneExp=f"seasonId={config.SEASON_ID} and gameTypeId={config.GAME_TYPE}")["data"]
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO skater_game_toi (player_id, game_id, season_id, game_date, team, position, ev_sec, pp_sec,
                                            sh_sec, ot_sec, total_sec, shifts)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (player_id, game_id) DO UPDATE SET team=EXCLUDED.team, position=EXCLUDED.position,
                   ev_sec=EXCLUDED.ev_sec, pp_sec=EXCLUDED.pp_sec, sh_sec=EXCLUDED.sh_sec, ot_sec=EXCLUDED.ot_sec,
                   total_sec=EXCLUDED.total_sec, shifts=EXCLUDED.shifts""",
            toi_rows(data, config.SEASON_ID))
    conn.commit()
    print(f"toi: {len(data)} skater games")


LEAGUE_WORKERS = 6   # a landing page the NHL has not cached takes ~3 s, so this backfill runs wider than the others (429s back off in get_json)


def parse_league_args(args):
    """(limit, refresh season) from `[--limit N] [--refresh 20262027]`; either is None when not given. Raises ValueError on a bad value."""
    rest = list(args)
    values = {}
    for flag in ("--limit", "--refresh"):
        if flag in rest:
            i = rest.index(flag)
            if i + 1 >= len(rest):
                raise ValueError(f"{flag} needs a value")
            values[flag] = rest[i + 1]
            del rest[i:i + 2]
    limit = int(values["--limit"]) if "--limit" in values else None
    refresh = None
    if "--refresh" in values:
        v = values["--refresh"]
        if not (v.isdigit() and len(v) == 8 and int(v[4:]) == int(v[:4]) + 1):
            raise ValueError(f"--refresh needs a season id like 20262027, not {v!r}")
        refresh = int(v)
    if rest:
        raise ValueError(f"unexpected arguments: {' '.join(rest)}")
    return limit, refresh


def stale_league_players(conn, season):
    """Players who played in `season` (they have a skater_season row for it) whose league history was fetched before that season's last
    game day ended, so the season's rows in player_league_season may hold partial totals from mid-season."""
    return [r[0] for r in conn.execute(
        """SELECT f.player_id FROM player_league_fetched f
           WHERE f.player_id IN (SELECT player_id FROM skater_season WHERE season_id = %(s)s)
             AND f.fetched_at < (SELECT max(game_date) FROM game WHERE season_id = %(s)s) + interval '1 day'
           ORDER BY f.player_id""", {"s": season})]


def backfill_leagues(conn, limit=None, refresh_season=None):
    """Every NHL skater's season-by-season record in every league they have played in (player_league_season), for the NHLe factors in
    nhle.py: one landing-page request per player who first appears in our stored NHL seasons from 2006-07 on (a few thousand, about
    an hour at the NHL's rate limits). Resumable: players already fetched are skipped, and a run cut short is simply run again.

    refresh_season (the season that just finished, e.g. at the October rollover) also fetches again every player of that season whose
    history was fetched before it ended. A player is fetched once, mid-career, so his rows for the season in progress then are partial
    (stored games and points fall behind the NHL's within a day), and the NHLe pairs use the NHL season that follows a league season:
    without this, last season's partial rows would stay in the factors for good. Rows are updated in place."""
    new = [r[0] for r in conn.execute(
        """SELECT player_id FROM skater_season GROUP BY player_id HAVING min(season_id) >= %s
           AND player_id NOT IN (SELECT player_id FROM player_league_fetched) ORDER BY player_id""", (nhle.FIRST_NHL_SEASON,))]
    stale = stale_league_players(conn, refresh_season) if refresh_season else []
    is_new = set(new)
    todo = new + [p for p in stale if p not in is_new]
    if limit:
        todo = todo[:limit]
    done = conn.execute("SELECT count(*) FROM player_league_fetched").fetchone()[0]
    print(f"league history: {len(todo)} players to fetch ({len(new)} new, {len(stale)} to refresh), {done} already fetched", flush=True)

    def fetch(pid):
        try:
            return pid, get_json(f"{config.WEB_API}/player/{pid}/landing")
        except requests.HTTPError:
            return pid, None

    started = time.time()
    failed = 0
    with ThreadPoolExecutor(max_workers=LEAGUE_WORKERS) as pool, conn.cursor() as cur:
        for n, (pid, landing) in enumerate(pool.map(fetch, todo), 1):
            if landing is None:      # left unmarked, so the next run tries again
                failed += 1
                continue
            birth, position, seasons = nhle.landing_rows(landing)
            cur.executemany(
                """INSERT INTO player_league_season (player_id, season_id, game_type, league, team_name, games, goals, assists, points)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (player_id, season_id, game_type, league, team_name) DO UPDATE SET
                       games = EXCLUDED.games, goals = EXCLUDED.goals, assists = EXCLUDED.assists, points = EXCLUDED.points""",
                [(pid, s["season_id"], s["game_type"], s["league"] or "", s["team_name"], s["games"], s["goals"], s["assists"], s["points"])
                 for s in seasons])
            cur.execute("""INSERT INTO player_league_fetched (player_id, birth_date, position) VALUES (%s, %s, %s)
                           ON CONFLICT (player_id) DO UPDATE SET fetched_at = now(),
                               birth_date = coalesce(EXCLUDED.birth_date, player_league_fetched.birth_date),
                               position = coalesce(EXCLUDED.position, player_league_fetched.position)""",
                        (pid, birth, position))
            if n % 25 == 0:
                conn.commit()
                left = (len(todo) - n) / (n / (time.time() - started)) / 60
                print(f"  {n}/{len(todo)} ({left:.0f} min left, {failed} failed)", flush=True)
        conn.commit()
    total = conn.execute("SELECT count(*) FROM player_league_season").fetchone()[0]
    print(f"league history: {total} player-seasons stored, {failed} players failed this run (run again to retry)", flush=True)


def backfill_international(conn, limit=None):
    """Every player's international tournaments (player_international) and NHL awards (player_award), from one landing-page request per
    player not yet fetched: all the skaters and goalies in the career tables, longest careers first so a run cut short already covers the
    best-known players. Resumable (fetched players are skipped), and the same request rate as backfill-leagues (about 8,800 players, roughly
    two hours). Only the Olympics, World Championship, World Cup / Canada Cup, 4 Nations and World Juniors rows are kept as tournaments
    (internationals.LEAGUES); every award is kept. A player fetched before awards were collected is fetched again."""
    todo = [r[0] for r in conn.execute(
        """SELECT player_id FROM (
               SELECT player_id, games_played FROM career_skater WHERE game_type = 2
               UNION ALL SELECT player_id, games_played FROM career_goalie WHERE game_type = 2) p
           WHERE player_id NOT IN (SELECT player_id FROM player_international_fetched WHERE awards_done)
           GROUP BY player_id ORDER BY max(games_played) DESC NULLS LAST, player_id""")]
    if limit:
        todo = todo[:limit]
    done = conn.execute("SELECT count(*) FROM player_international_fetched WHERE awards_done").fetchone()[0]
    print(f"international and awards: {len(todo)} players to fetch, {done} already done", flush=True)

    def fetch(pid):
        try:
            return pid, get_json(f"{config.WEB_API}/player/{pid}/landing")
        except requests.HTTPError:
            return pid, None

    started, failed = time.time(), 0
    with ThreadPoolExecutor(max_workers=LEAGUE_WORKERS) as pool, conn.cursor() as cur:
        for n, (pid, landing) in enumerate(pool.map(fetch, todo), 1):
            if landing is None:      # left unmarked, so the next run tries again
                failed += 1
                continue
            cur.executemany(
                """INSERT INTO player_international (player_id, season_id, league, team_name, games, goals, assists, points)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (player_id, season_id, league, team_name) DO UPDATE SET
                       games = EXCLUDED.games, goals = EXCLUDED.goals, assists = EXCLUDED.assists, points = EXCLUDED.points""",
                [(pid, r["season_id"], r["league"], r["team_name"], r["games"], r["goals"], r["assists"], r["points"])
                 for r in internationals.rows_from_landing(landing)])
            cur.executemany("INSERT INTO player_award (player_id, trophy, season_id) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                            [(pid, trophy, season) for trophy, season in internationals.awards_from_landing(landing)])
            cur.execute("""INSERT INTO player_international_fetched (player_id, awards_done) VALUES (%s, true)
                           ON CONFLICT (player_id) DO UPDATE SET fetched_at = now(), awards_done = true""", (pid,))
            if n % 50 == 0:
                conn.commit()
                left = (len(todo) - n) / (n / (time.time() - started)) / 60
                print(f"  {n}/{len(todo)} ({left:.0f} min left, {failed} failed)", flush=True)
        conn.commit()
    total = conn.execute("SELECT count(*) FROM player_international").fetchone()[0]
    awards = conn.execute("SELECT count(*) FROM player_award").fetchone()[0]
    print(f"international and awards: {total} tournament rows and {awards} awards stored, {failed} players failed this run (run again to retry)", flush=True)


def ingest_sweaters(conn, current_only=False, limit=None):
    """Sweater numbers from the team rosters. Past seasons never change, so each (season, team) roster is read once; the current
    season is read again every run (numbers change with trades). `current_only` skips the history, which `backfill-sweaters` reads."""
    if current_only:
        teams = [r[0] for r in conn.execute("SELECT abbrev FROM team_season WHERE season_id = %s", (config.SEASON_ID,))]
    else:
        teams = [t["triCode"] for t in get_json(f"{config.STATS_API}/team")["data"]]
    done = set(conn.execute("SELECT season_id, team FROM player_number_done").fetchall())
    todo = []
    for team in teams:
        try:
            seasons = [config.SEASON_ID] if current_only else get_json(f"{config.WEB_API}/roster-season/{team}")
        except requests.HTTPError:
            continue
        todo += [(s, team) for s in seasons if s == config.SEASON_ID or (s, team) not in done]
        time.sleep(0.3)
    todo = todo[:limit]
    started, stored = time.time(), 0
    for n, (season, team) in enumerate(todo, 1):
        try:
            rows = sweaters.roster_rows(get_json(f"{config.WEB_API}/roster/{team}/{season}"), season, team)
        except requests.HTTPError:      # no roster for that season (a lockout, say)
            rows = []
        with conn.cursor() as cur:
            cur.execute("DELETE FROM player_number WHERE season_id = %s AND team = %s", (season, team))
            cur.executemany("INSERT INTO player_number (player_id, season_id, team, number, name, position) VALUES (%s,%s,%s,%s,%s,%s) "
                            "ON CONFLICT DO NOTHING", rows)
            if season != config.SEASON_ID:
                cur.execute("INSERT INTO player_number_done (season_id, team) VALUES (%s, %s) ON CONFLICT DO NOTHING", (season, team))
        stored += len(rows)
        if n % 50 == 0:
            conn.commit()
            print(f"  {n}/{len(todo)} rosters ({(len(todo) - n) / (n / (time.time() - started)) / 60:.0f} min left)", flush=True)
        time.sleep(0.3)
    conn.commit()
    print(f"sweaters: {len(todo)} rosters read, {stored} numbers stored", flush=True)


def main():
    with psycopg.connect(config.DATABASE_URL) as conn:
        conn.execute((Path(__file__).parent / "schema.sql").read_text())
        conn.commit()
        ingest_season(conn)
        ingest_teams(conn)
        ingest_schedule(conn)
        ingest_goalie_season(conn)
        ingest_games(conn)
        ingest_play_by_play(conn)
        ingest_sweaters(conn, current_only=True)
        ingest_toi(conn)
        ingest_onice(conn)
        ingest_alltime(conn)
        ingest_career_seasons(conn)
        ingest_defense_seasons(conn)
        ingest_era_adjusted(conn)
        ingest_notable_games(conn)
        ingest_records(conn)
        ingest_history(conn)
        ingest_team_abbrevs(conn)
        ingest_home_flags(conn)
        ingest_prospects(conn)
        try:
            ingest_draft_picks(conn)
        except requests.RequestException as e:   # an optional extra: never let it stop the rest of the nightly run
            print(f"draft picks skipped: {e}", flush=True)
        ingest_edge(conn, [config.SEASON_ID])


if __name__ == "__main__":
    if sys.argv[1:2] == ["backfill-edge"]:
        # python ingest.py backfill-edge [20212022,20222023,...] [--limit N]
        seasons, limit = parse_backfill_args(sys.argv[2:], list(range(EDGE_FIRST_SEASON, config.SEASON_ID, 10001)))
        with psycopg.connect(config.DATABASE_URL) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
            conn.commit()
            ingest_edge(conn, seasons, limit)
    elif sys.argv[1:2] == ["backfill-onice"]:
        # python ingest.py backfill-onice [20222023,20232024,...] [--limit N]
        seasons, limit = parse_backfill_args(sys.argv[2:], [config.SEASON_ID - 10001 * i for i in range(1, 5)])
        with psycopg.connect(config.DATABASE_URL) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
            conn.commit()
            backfill_onice(conn, seasons, limit)
    elif sys.argv[1:2] == ["backfill-games-hist"]:
        # python ingest.py backfill-games-hist [20052006,20062007,...] [--limit N]   (default: 2005-06 up to the stored seasons)
        seasons, limit = parse_backfill_args(sys.argv[2:], None)
        with psycopg.connect(config.DATABASE_URL) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
            conn.commit()
            ingest_game_hist(conn, seasons, limit)
    elif sys.argv[1:2] == ["backfill-leagues"]:
        # python ingest.py backfill-leagues [--limit N] [--refresh 20262027]
        # (every NHL skater's record in every league, for NHLe; --refresh also re-fetches that season's players whose history predates its end)
        try:
            limit, refresh = parse_league_args(sys.argv[2:])
        except ValueError as e:
            sys.exit(f"backfill-leagues: {e}")
        with psycopg.connect(config.DATABASE_URL) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
            conn.commit()
            backfill_leagues(conn, limit, refresh)
    elif sys.argv[1:2] == ["backfill-international"]:
        # python ingest.py backfill-international [--limit N]   (every player's Olympic, World Championship, World Cup, 4 Nations and World Junior rows)
        rest = sys.argv[2:]
        if rest and not (len(rest) == 2 and rest[0] == "--limit" and rest[1].isdigit()):
            sys.exit("backfill-international: usage: backfill-international [--limit N]")
        with psycopg.connect(config.DATABASE_URL) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
            conn.commit()
            backfill_international(conn, int(rest[1]) if rest else None)
    elif sys.argv[1:2] == ["prospects"]:
        # python ingest.py prospects   (just the prospect lists and their stats; the nightly run includes it)
        with psycopg.connect(config.DATABASE_URL) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
            conn.commit()
            ingest_prospects(conn)
    elif sys.argv[1:2] == ["draft-picks"]:
        # python ingest.py draft-picks [2025 2026 ...]   (prospect pages for drafted players the team lists leave out; the nightly run does the latest draft)
        with psycopg.connect(config.DATABASE_URL) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
            conn.commit()
            ingest_draft_picks(conn, [int(y) for y in sys.argv[2:]] or None)
    elif sys.argv[1:2] == ["backfill-seasons"]:
        # python ingest.py backfill-seasons [20222023,20232024,...]   (default: every season since 2005-06)
        seasons, _ = parse_backfill_args(sys.argv[2:], past_season_ids())
        with psycopg.connect(config.DATABASE_URL) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
            conn.commit()
            backfill_seasons(conn, seasons)
    elif sys.argv[1:2] == ["backfill-shots"]:
        # python ingest.py backfill-shots [20222023,20232024,...] [--limit N]
        seasons, limit = parse_backfill_args(sys.argv[2:], [config.SEASON_ID - 10001 * i for i in range(1, 5)])
        with psycopg.connect(config.DATABASE_URL) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
            conn.commit()
            backfill_shots(conn, seasons, limit)
    elif sys.argv[1:2] == ["backfill-sweaters"]:
        # python ingest.py backfill-sweaters [--limit N]   (every team's roster back to 1917; resumable, about 1,700 requests)
        rest = sys.argv[2:]
        with psycopg.connect(config.DATABASE_URL) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
            conn.commit()
            ingest_sweaters(conn, limit=int(rest[1]) if rest[:1] == ["--limit"] else None)
    elif sys.argv[1:2] == ["backfill-shot-locations"]:
        # python ingest.py backfill-shot-locations [20222023,20232024,...] [--limit N]
        seasons, limit = parse_backfill_args(sys.argv[2:], [config.SEASON_ID - 10001 * i for i in range(1, 5)])
        with psycopg.connect(config.DATABASE_URL) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
            conn.commit()
            backfill_shot_locations(conn, seasons, limit)
    elif sys.argv[1:2] == ["rescore-xg"]:
        # python ingest.py rescore-xg   (after retraining xg_model.json or changing the shot flags; no NHL requests)
        with psycopg.connect(config.DATABASE_URL) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
            conn.commit()
            rescore_xg(conn)
    elif sys.argv[1:2] == ["backfill-shot-times"]:
        # python ingest.py backfill-shot-times [20222023,20232024,...] [--limit N]
        seasons, limit = parse_backfill_args(sys.argv[2:], [config.SEASON_ID - 10001 * i for i in range(1, 5)])
        with psycopg.connect(config.DATABASE_URL) as conn:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
            conn.commit()
            backfill_shot_times(conn, seasons, limit)
    else:
        main()
