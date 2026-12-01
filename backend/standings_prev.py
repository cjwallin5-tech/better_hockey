"""Yesterday's standings, rebuilt so the table can show how far each team moved since the last game day.

The NHL feed only gives today's division, conference, league and wild card ranks. To get the ranks before the most recent game day
we subtract that day's results from each team's totals (points, games played, wins, regulation wins, regulation-and-overtime wins, goal
difference) and rank the rewound table the way the NHL does. The order is checked against the stored ranks in tests/test_standings_prev.py:
points, then fewest games played, then regulation wins, regulation-and-overtime wins, wins and goal difference.
"""

WILD_CARD_FROM = 4  # a team below third in its division is in the wild card race

STATS = ("points", "games_played", "wins", "reg_wins", "reg_ot_wins", "goal_diff")


def tiebreak(t):
    """Sort key for a standings table, best first."""
    return (-t["points"], t["games_played"], -t["reg_wins"], -t["reg_ot_wins"], -t["wins"], -t["goal_diff"])


def _line(game, side):
    """What one finished game was worth to the home or away side, in the same units as the standings columns."""
    mine, theirs = (game["home_score"], game["away_score"]) if side == "home" else (game["away_score"], game["home_score"])
    won = mine > theirs
    extra = game["last_period"] in ("OT", "SO")
    return {
        "points": 2 if won else (1 if extra else 0),
        "games_played": 1,
        "wins": int(won),
        "reg_wins": int(won and game["last_period"] == "REG"),
        "reg_ot_wins": int(won and game["last_period"] in ("REG", "OT")),
        "goal_diff": mine - theirs,
    }


def rewind(teams, games):
    """Each team's totals before the most recent game day: {abbrev: stats}. `games` are finished games with game_date, home, away,
    home_score, away_score and last_period. None when there is nothing to rewind (no finished games, or a team without totals)."""
    if not games or any(t.get(k) is None for t in teams for k in STATS):
        return None
    last = max(g["game_date"] for g in games)
    before = {t["abbrev"]: {k: t[k] for k in STATS} for t in teams}
    for g in games:
        if g["game_date"] != last:
            continue
        for side in ("home", "away"):
            if g[side] in before:
                for k, v in _line(g, side).items():
                    before[g[side]][k] -= v
    return before


def ranks(table):
    """Division, conference, league and wild card place of every team: {abbrev: {...}}. `table` is a list of dicts with abbrev, conference,
    division and the STATS columns. Wild card is None for a team in the top three of its division."""
    out = {t["abbrev"]: {} for t in table}
    for key, field in (("league", None), ("conference", "conference"), ("division", "division")):
        groups = {}
        for t in table:
            groups.setdefault(t[field] if field else None, []).append(t)
        for rows in groups.values():
            for i, t in enumerate(sorted(rows, key=tiebreak), 1):
                out[t["abbrev"]][key] = i
    for t in table:
        out[t["abbrev"]]["wildcard"] = 0
    for conf in {t["conference"] for t in table}:
        rest = [t for t in table if t["conference"] == conf and out[t["abbrev"]]["division"] >= WILD_CARD_FROM]
        for i, t in enumerate(sorted(rest, key=tiebreak), 1):
            out[t["abbrev"]]["wildcard"] = i
    return out


def with_previous_ranks(rows, games):
    """`rows` (the teams table) with division_rank_prev, conference_rank_prev, league_rank_prev and wildcard_rank_prev added. All None when the
    previous standings cannot be rebuilt, so the page shows no moves rather than wrong ones."""
    before = rewind(rows, games)
    placed = ranks([{**t, **before[t["abbrev"]]} for t in rows]) if before else {}
    out = []
    for t in rows:
        p = placed.get(t["abbrev"], {})
        out.append({**t, "division_rank_prev": p.get("division"), "conference_rank_prev": p.get("conference"),
                    "league_rank_prev": p.get("league"), "wildcard_rank_prev": p.get("wildcard")})
    return out
