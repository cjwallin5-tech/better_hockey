"""Backtest: are the site's early-season projections too high for older players?

Run from backend/: .venv/bin/python -I analysis/backtest_age_bias.py

Projects points per game for the rest of a season the way the site does (the first N games pulled toward the last two seasons, 2:1
recency, worth 40 games of record) and compares it with what happened, by age. Bias = projection minus actual, so a positive number
means the site was too optimistic. It also reports games played in the rest of the season as a share of the games available,
since value counts games too.
"""
from pathlib import Path
import math, sys
from collections import defaultdict
import psycopg
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
with psycopg.connect(config.DATABASE_URL) as conn:
    games = defaultdict(lambda: defaultdict(list))
    for pid, season, pts in conn.execute("SELECT player_id, season_id, points FROM skater_game_hist ORDER BY player_id, season_id, game_date, game_id"):
        games[season][pid].append(pts)
    births = {pid: b for pid, b in conn.execute("SELECT player_id, birth_date FROM player_league_fetched WHERE birth_date IS NOT NULL")}
seasons = sorted(games)
def age_at(pid, season):
    b = births.get(pid)
    return None if b is None else (season // 10000) - b.year - (1 if (b.month, b.day) > (10, 1) else 0)
AGES = [("under 25", 0, 25), ("25-28", 25, 29), ("29-31", 29, 32), ("32-34", 32, 35), ("35+", 35, 99)]
K = 40
for early_n in (25,):
    bias = defaultdict(list); rate = defaultdict(list); share = defaultdict(list); prior_rate = defaultdict(list)
    for si in range(2, len(seasons)):
        s = seasons[si]; p1 = games[seasons[si - 1]]; p2 = games[seasons[si - 2]]
        team_games = max(len(v) for v in games[s].values())
        for pid, pts in games[s].items():
            if len(pts) < early_n + 5 or pid not in p1 or pid not in p2 or len(p1[pid]) < 40 or len(p2[pid]) < 40: continue
            a = age_at(pid, s)
            if a is None: continue
            record = (2 * sum(p1[pid]) / len(p1[pid]) + sum(p2[pid]) / len(p2[pid])) / 3
            pred = (sum(pts[:early_n]) + K * record) / (early_n + K)
            rest = pts[early_n:]
            name = next(n for n, lo, hi in AGES if lo <= a < hi)
            bias[name].append(pred - sum(rest) / len(rest)); share[name].append(len(rest) / (team_games - early_n)); prior_rate[name].append(record)
    print(f"=== projection made after {early_n} games: bias in points per game (positive = too optimistic)")
    for name, lo, hi in AGES:
        b = bias[name]
        if not b: continue
        sd = math.sqrt(sum((x - sum(b) / len(b)) ** 2 for x in b) / len(b))
        print(f"{name:9s} n={len(b):4d}  record {sum(prior_rate[name])/len(b):.2f}  bias {sum(b)/len(b):+.3f} (+/-{sd/math.sqrt(len(b)):.3f})  rest-of-season games played {100*sum(share[name])/len(b):.0f}%")
