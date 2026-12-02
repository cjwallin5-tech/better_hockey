"""Backtest: does a hot or cold recent stretch predict the rest of the season, beyond the site's projection?

Run from backend/: .venv/bin/python -I analysis/backtest_recent_form.py

Base projection: the first N games pulled toward the last two seasons (2:1 recency, worth 40 games), as the site does. Then
form = points per game over the last L games before the checkpoint minus the player's points per game over the whole first N.
The rest of the season's points per game is regressed on that form after removing the base projection (slope b through the origin),
fitted on every season but one and scored on the one left out. b near 0 means recent form adds nothing; b = 0.2 means a player
running 0.5 a game above his own pace is worth 0.1 a game more than the base says. Role changes cannot be tested here (this history
has points only, no ice time).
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
seasons = sorted(games)
K = 40
def rmse(e): return math.sqrt(sum(x * x for x in e) / len(e))
for n_early, last in ((25, 10), (25, 5), (40, 10)):
    rows = []
    for si in range(2, len(seasons)):
        s = seasons[si]; p1 = games[seasons[si - 1]]; p2 = games[seasons[si - 2]]
        for pid, pts in games[s].items():
            if len(pts) < n_early + 10 or pid not in p1 or pid not in p2 or len(p1[pid]) < 40 or len(p2[pid]) < 40: continue
            record = (2 * sum(p1[pid]) / len(p1[pid]) + sum(p2[pid]) / len(p2[pid])) / 3
            early = pts[:n_early]
            base = (sum(early) + K * record) / (n_early + K)
            form = sum(early[-last:]) / last - sum(early) / n_early
            rest = pts[n_early:]
            rows.append((s, form, base, sum(rest) / len(rest)))
    base_e, adj_e, slopes = [], [], []
    for held in sorted({r[0] for r in rows}):
        tr = [r for r in rows if r[0] != held]; te = [r for r in rows if r[0] == held]
        b = sum(f * (y - p) for _, f, p, y in tr) / sum(f * f for _, f, p, y in tr)
        slopes.append(b)
        for _, f, p, y in te:
            base_e.append(p - y); adj_e.append(p + b * f - y)
    allb = sum(f * (y - p) for _, f, p, y in rows) / sum(f * f for _, f, p, y in rows)
    print(f"first {n_early} games, form = last {last}: n={len(rows)}  slope b={allb:+.3f} (by held-out season: {', '.join(f'{b:+.2f}' for b in slopes)})  "
          f"error {rmse(base_e):.4f} -> {rmse(adj_e):.4f} out of sample")
