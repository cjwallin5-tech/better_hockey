"""Backtest: how many of the remaining games will a player play? The site assumes the share he has played so far this season.

Run from backend/: .venv/bin/python -I analysis/backtest_games_share.py

For each regular (40+ games in the previous season) it takes a checkpoint after the 25th game of the busiest player that season, counts
his games before it (early share = games / 25) and after it (rest share = games / games available), and compares ways to predict the rest
share: the early share as it is (what the site does), a constant, or the early share pulled toward a constant (k games' worth). Players
who sat out the latest games before the checkpoint are reported separately, since they may still be hurt.
"""
from pathlib import Path
import math, sys
from collections import defaultdict
import psycopg
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
with psycopg.connect(config.DATABASE_URL) as conn:
    games = defaultdict(lambda: defaultdict(list))
    for pid, season, d in conn.execute("SELECT player_id, season_id, game_date FROM skater_game_hist ORDER BY player_id, season_id, game_date"):
        games[season][pid].append(d)
seasons = sorted(games)
CHECK = 25
def rmse(e): return math.sqrt(sum(x * x for x in e) / len(e))
rows = []
for si in range(1, len(seasons)):
    s, prev = seasons[si], games[seasons[si - 1]]
    busiest = max(games[s].values(), key=len)
    if len(busiest) < CHECK + 20: continue
    cutoff = busiest[CHECK - 1]; total = len(busiest)
    for pid, dates in games[s].items():
        if pid not in prev or len(prev[pid]) < 40: continue
        early = [d for d in dates if d <= cutoff]; rest = [d for d in dates if d > cutoff]
        if not early: continue
        recent_dates = [d for d in busiest[CHECK - 3:CHECK]]            # the last 3 team-ish games before the checkpoint
        out_now = sum(1 for d in recent_dates if d not in set(dates)) >= 2
        rows.append((len(early) / CHECK, len(rest) / (total - CHECK), out_now, len(prev[pid]) / 82))
print(f"n={len(rows)} regulars; mean rest share {sum(r[1] for r in rows)/len(rows):.3f}")
def show(label, sel):
    sub = [r for r in rows if sel(r)]
    if len(sub) < 10: return
    const = sum(r[1] for r in sub) / len(sub)
    out = [f"{label:34s} n={len(sub):3d} early {sum(r[0] for r in sub)/len(sub):.2f} -> rest {const:.2f}   error: as-is {rmse([min(1, r[0]) - r[1] for r in sub]):.3f}"]
    for k in (10, 25, 50, 100):
        out.append(f"k={k}: {rmse([(min(1, r[0]) * CHECK + k * 0.9) / (CHECK + k) - r[1] for r in sub]):.3f}")
    out.append(f"always 0.9: {rmse([0.9 - r[1] for r in sub]):.3f}")
    print("  ".join(out))
show("everyone", lambda r: True)
show("played every early game", lambda r: r[0] >= 0.96)
show("missed some early, healthy now", lambda r: 0.4 <= r[0] < 0.9 and not r[2])
show("missed some early, out now", lambda r: r[0] < 0.9 and r[2])
show("missed a lot early (under 60%)", lambda r: r[0] < 0.6 and not r[2])
