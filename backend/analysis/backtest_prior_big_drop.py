"""Backtest: when a player starts a season far BELOW their own record, should the record count for less?

Run from backend/: .venv/bin/python -I analysis/backtest_prior_big_drop.py

Same setup as backtest_player_prior_two_seasons.py (predict the rest of a season's points per game from the first N games pulled
toward the last two seasons, 2:1 recency, worth k games of record), but players are split by how their start compares with their
record: ratio = early rate / record rate. For each bucket it prints the error at each k, so you can see whether the best k falls
when the start is far under the record (the case of a veteran whose decline is real, not bad luck).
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
def age_at(pid, season):                              # age on October 1 of the season's first year
    b = births.get(pid)
    return None if b is None else (season // 10000) - b.year - (1 if (b.month, b.day) > (10, 1) else 0)
AGES = [("age under 30", 0, 30), ("age 30-33", 30, 34), ("age 34+", 34, 99)]
def rmse(e): return math.sqrt(sum(x * x for x in e) / len(e))
KS = [5, 10, 15, 20, 30, 40, 60]
BUCKETS = [("under 50% of record", 0, 0.5), ("50-75%", 0.5, 0.75), ("75-125%", 0.75, 1.25), ("over 125%", 1.25, 99)]
for early_n in (15, 25):
    err = defaultdict(lambda: defaultdict(list)); rows = []; aerr = defaultdict(lambda: defaultdict(list))
    for si in range(2, len(seasons)):
        s = seasons[si]; p1 = games[seasons[si - 1]]; p2 = games[seasons[si - 2]]
        for pid, pts in games[s].items():
            if len(pts) < 40 or pid not in p1 or pid not in p2 or len(p1[pid]) < 40 or len(p2[pid]) < 40: continue
            early, rest = pts[:early_n], pts[early_n:]
            target = sum(rest) / len(rest)
            record = (2 * sum(p1[pid]) / len(p1[pid]) + sum(p2[pid]) / len(p2[pid])) / 3
            if record < 0.2: continue                     # a record this low makes the ratio meaningless
            e = sum(early) / early_n
            ratio = e / record
            name = next(n for n, lo, hi in BUCKETS if lo <= ratio < hi)
            for k in KS:
                err[name][k].append((sum(early) + k * record) / (early_n + k) - target)
            rows.append((name, e, record, target))
            a = age_at(pid, s)
            if a is not None:
                an = next(n for n, lo, hi in AGES if lo <= a < hi)
                grp = "drop " if ratio < 0.75 else "other"
                for k in KS:
                    aerr[(grp, an)][k].append((sum(early) + k * record) / (early_n + k) - target)
    print(f"\n=== first {early_n} games")
    for name, lo, hi in BUCKETS:
        if not err[name][KS[0]]: continue
        n = len(err[name][KS[0]])
        errs = {k: rmse(err[name][k]) for k in KS}
        best = min(errs, key=errs.get)
        mean_e = sum(r[1] for r in rows if r[0] == name) / n; mean_r = sum(r[2] for r in rows if r[0] == name) / n; mean_t = sum(r[3] for r in rows if r[0] == name) / n
        print(f"{name:22s} n={n:4d}  early {mean_e:.2f}  record {mean_r:.2f}  rest-of-season {mean_t:.2f}  best k={best}")
        print("   " + "  ".join(f"k={k}: {errs[k]:.4f}" for k in KS))
    print("  -- by age (drop = started under 75% of record)")
    for grp in ("drop ", "other"):
        for an, lo, hi in AGES:
            e = aerr[(grp, an)]
            if not e[KS[0]]: continue
            errs = {k: rmse(e[k]) for k in KS}
            print(f"  {grp} {an:13s} n={len(e[KS[0]]):4d}  best k={min(errs, key=errs.get):2d}   " + "  ".join(f"k={k}: {errs[k]:.4f}" for k in KS))
