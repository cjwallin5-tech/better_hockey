"""Backtest: does an age correction improve the early-season projection, tested on seasons it was not fitted on?

Run from backend/: .venv/bin/python -I analysis/backtest_age_adjust.py

The projection is the site's (first N games pulled toward the last two seasons, worth 40 games). The correction multiplies it by
1 - rel(age), a piecewise-linear curve through KNOTS (relative bias: positive = the projection was too high at that age). The knots
are fitted on every season except one and scored on the one left out, for each season in turn (leave-one-season-out), so the gain
reported is out of sample.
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
def age_at(pid, s):
    b = births.get(pid)
    return None if b is None else (s // 10000) - b.year - (1 if (b.month, b.day) > (10, 1) else 0)
K = 40
KNOT_AGES = [22, 26, 30, 34]
def rows_for(early_n):
    out = []
    for si in range(2, len(seasons)):
        s = seasons[si]; p1 = games[seasons[si - 1]]; p2 = games[seasons[si - 2]]
        for pid, pts in games[s].items():
            if len(pts) < early_n + 5 or pid not in p1 or pid not in p2 or len(p1[pid]) < 40 or len(p2[pid]) < 40: continue
            a = age_at(pid, s)
            if a is None: continue
            record = (2 * sum(p1[pid]) / len(p1[pid]) + sum(p2[pid]) / len(p2[pid])) / 3
            pred = (sum(pts[:early_n]) + K * record) / (early_n + K)
            out.append((s, a, pred, sum(pts[early_n:]) / (len(pts) - early_n)))
    return out
def interp(knots, a):
    xs = KNOT_AGES
    if a <= xs[0]: return knots[0]
    if a >= xs[-1]: return knots[-1]
    for i in range(len(xs) - 1):
        if xs[i] <= a <= xs[i + 1]:
            t = (a - xs[i]) / (xs[i + 1] - xs[i]); return knots[i] * (1 - t) + knots[i + 1] * t
def fit(rows):
    """Relative bias at each knot: the mean of (pred - actual) / pred over players within 2 years of the knot age."""
    out = []
    for ka in KNOT_AGES:
        near = [(p - y) / p for _, a, p, y in rows if abs(a - ka) <= 2 and p > 0.1]
        out.append(sum(near) / len(near))
    return out
def rmse(e): return math.sqrt(sum(x * x for x in e) / len(e))
for early_n in (10, 25):
    rows = rows_for(early_n)
    base, adj = [], []
    for held in sorted({r[0] for r in rows}):
        train = [r for r in rows if r[0] != held]; test = [r for r in rows if r[0] == held]
        knots = fit(train)
        for _, a, p, y in test:
            base.append(p - y); adj.append(p * (1 - interp(knots, a)) - y)
    print(f"first {early_n} games, n={len(base)}: error now {rmse(base):.4f}, with age correction {rmse(adj):.4f}  (knots fitted on all data: " +
          ", ".join(f"{a}: {k:+.3f}" for a, k in zip(KNOT_AGES, fit(rows))) + ")")
