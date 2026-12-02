"""Backtest: should the record count for less for young players, who are still improving? (also: does a plain shift by age group help?)

Run from backend/: .venv/bin/python -I analysis/backtest_prior_by_age.py

Predicts the rest of a season's points per game from the first N games pulled toward the player's record (last two seasons, 2:1 recency,
whichever of them he has with 40+ games; the site's rule), worth k games' worth. Players are grouped by age at the start of the season,
and for each group the table shows the error at each k. Then k is chosen per group on every season but one and scored on the one left
out, against the fixed k = 40 the site uses, so the gain is out of sample.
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
GROUPS = [("under 23", 0, 23), ("23-25", 23, 26), ("26-29", 26, 30), ("30+", 30, 99)]
KS = [5, 10, 20, 30, 40, 60, 100]
def rmse(e): return math.sqrt(sum(x * x for x in e) / len(e))
for early_n in (10, 25):
    rows = []                                   # (season, group, early_total, record, target)
    for si in range(1, len(seasons)):
        s = seasons[si]
        for pid, pts in games[s].items():
            if len(pts) < early_n + 10: continue
            p1 = games[seasons[si - 1]].get(pid, []); p2 = games[seasons[si - 2]].get(pid, []) if si >= 2 else []
            parts = [(w, sum(p) / len(p)) for w, p in ((2, p1), (1, p2)) if len(p) >= 40]
            a = age_at(pid, s)
            if not parts or a is None: continue
            record = sum(w * r for w, r in parts) / sum(w for w, _ in parts)
            g = next(n for n, lo, hi in GROUPS if lo <= a < hi)
            rows.append((s, g, sum(pts[:early_n]), record, sum(pts[early_n:]) / (len(pts) - early_n)))
    print(f"\n=== first {early_n} games, n={len(rows)}")
    for g, _, _ in GROUPS:
        sub = [r for r in rows if r[1] == g]
        errs = {k: rmse([(e + k * rec) / (early_n + k) - y for _, _, e, rec, y in sub]) for k in KS}
        bias = sum((e + 40 * rec) / (early_n + 40) - y for _, _, e, rec, y in sub) / len(sub)
        print(f"{g:9s} n={len(sub):4d} bias at k=40 {bias:+.3f}  best k={min(errs, key=errs.get):3d}   " + "  ".join(f"k={k}: {errs[k]:.4f}" for k in KS))
    fixed, chosen = [], []
    for held in sorted({r[0] for r in rows}):
        for g, _, _ in GROUPS:
            tr = [r for r in rows if r[0] != held and r[1] == g]; te = [r for r in rows if r[0] == held and r[1] == g]
            if len(tr) < 20 or not te: continue
            kbest = min(KS, key=lambda k: rmse([(e + k * rec) / (early_n + k) - y for _, _, e, rec, y in tr]))
            fixed += [(e + 40 * rec) / (early_n + 40) - y for _, _, e, rec, y in te]
            chosen += [(e + kbest * rec) / (early_n + kbest) - y for _, _, e, rec, y in te]
    print(f"out of sample: k=40 for all {rmse(fixed):.4f}  |  k chosen per age group {rmse(chosen):.4f}")

# A plain shift by age group: subtract the group's mean bias (fitted on the other seasons) from the k = 40 projection.
print("\n=== additive shift by age group (points per game), leave one season out")
for early_n in (10, 25):
    rows = []
    for si in range(1, len(seasons)):
        s = seasons[si]
        for pid, pts in games[s].items():
            if len(pts) < early_n + 10: continue
            p1 = games[seasons[si - 1]].get(pid, []); p2 = games[seasons[si - 2]].get(pid, []) if si >= 2 else []
            parts = [(w, sum(p) / len(p)) for w, p in ((2, p1), (1, p2)) if len(p) >= 40]
            a = age_at(pid, s)
            if not parts or a is None: continue
            record = sum(w * r for w, r in parts) / sum(w for w, _ in parts)
            g = next(n for n, lo, hi in GROUPS if lo <= a < hi)
            rows.append((s, g, (sum(pts[:early_n]) + 40 * record) / (early_n + 40), sum(pts[early_n:]) / (len(pts) - early_n)))
    base, adj, shifts = [], [], {}
    for held in sorted({r[0] for r in rows}):
        tr = [r for r in rows if r[0] != held]; te = [r for r in rows if r[0] == held]
        shift = {g: sum(p - y for _, gg, p, y in tr if gg == g) / max(1, sum(1 for r in tr if r[1] == g)) for g, _, _ in GROUPS}
        for _, g, p, y in te:
            base.append(p - y); adj.append(p - shift[g] - y)
    allshift = {g: sum(p - y for _, gg, p, y in rows if gg == g) / sum(1 for r in rows if r[1] == g) for g, _, _ in GROUPS}
    per_season = [rmse([p - y for s2, _, p, y in rows if s2 == s3]) for s3 in sorted({r[0] for r in rows})]
    print(f"first {early_n} games, n={len(rows)}: error {rmse(base):.4f} -> {rmse(adj):.4f}   shifts fitted on everything: " + ", ".join(f"{g} {v:+.3f}" for g, v in allshift.items()))
    for s3 in sorted({r[0] for r in rows}):
        te = [r for r in rows if r[0] == s3]
        tr = [r for r in rows if r[0] != s3]
        sh = {g: sum(p - y for _, gg, p, y in tr if gg == g) / max(1, sum(1 for r in tr if r[1] == g)) for g, _, _ in GROUPS}
        print(f"   season {s3}: {rmse([p - y for _, _, p, y in te]):.4f} -> {rmse([p - sh[g] - y for _, g, p, y in te]):.4f}")
