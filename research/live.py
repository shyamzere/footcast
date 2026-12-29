"""Do in-play chances hold up? Half-time is the one moment inside a match where we know the score for thousands of games.

python -m research.live   (settings chosen on 2019-20 to 2023-24, then marked on 2024-25 onward)
"""
import csv
import io
import json
from datetime import date

import numpy as np

from footcast import live as inplay
from footcast.backtest import score
from footcast.data import FIRST_SHOTS, SHOTS, RAW, club, current_season, get, label, load
from footcast.evaluate import exam
from footcast.learn import RHO, build
from footcast.live import SHARE, facts, live


def halves(now):
    """{(comp, season, home, away): (home goals, away goals at half-time)}"""
    out = {}
    for y in range(FIRST_SHOTS, now + 1):
        for lg, slug in SHOTS.items():
            for r in csv.DictReader(io.StringIO(get(f"datasets/football-datasets/main/datasets/{slug}/season-{str(y)[2:]}{str(y + 1)[2:]}.csv", False) or "")):
                if r.get("HTHG") and r.get("HTAG"):
                    out[lg, y, club(r["HomeTeam"]), club(r["AwayTeam"])] = int(float(r["HTHG"])), int(float(r["HTAG"]))
    return out


def table(V, lead=inplay.LEAD, chase=inplay.CHASE):
    inplay.LEAD, inplay.CHASE = lead, chase
    P = np.array([[f["home"], f["draw"], f["away"]] for f in (facts(live([r.lh, r.la, r.ph, r.pd], RHO, (r.h1, r.a1), 45, half_time=True)) for r in V.itertuples())])
    y = np.where(V.hg > V.ag, 0, np.where(V.hg == V.ag, 1, 2))
    return P, y, score(P, y)


def main():
    m, _ = load(date.today())
    H = halves(current_season(date.today()))
    X = build(m, "2006-08-01")
    V = exam(X, 2019)
    k = [H.get((r.comp, r.season, r.home, r.away)) for r in V.itertuples()]
    V = V[[x is not None for x in k]].copy()
    V[["h1", "a1"]] = [x for x in k if x is not None]
    V.to_pickle(RAW / "live_test.pkl")
    old, new = V[V.season < 2024], V[V.season >= 2024]
    first = (old.h1 + old.a1).sum() / (old.hg + old.ag).sum()
    print(f"goals in the first half: {first:.3f} (used: {SHARE})  tuning {len(old)}  exam {len(new)}")
    for lead, chase in ((1, 1), (0.95, 1.05), (0.9, 1.05), (0.85, 1.05), (0.85, 1.09), (0.85, 1.15), (0.8, 1.1)):
        print(lead, chase, round(table(old, lead, chase)[2]["logloss"], 5))
    for name, W in (("before kick-off", None), ("at half-time", new)):
        y = np.where(new.hg > new.ag, 0, np.where(new.hg == new.ag, 1, 2))
        P, s = (new[["ph", "pd", "pa"]].to_numpy(), score(new[["ph", "pd", "pa"]], y)) if W is None else table(W)[::2]
        print(name, json.dumps({a: round(b, 4) for a, b in s.items()}))
    P, y, _ = table(new)
    p, hit = P.ravel(), np.eye(3)[y].ravel()
    b = np.minimum((p * 10).astype(int), 9)
    print("said / happened:", [(round(p[b == i].mean(), 3), round(hit[b == i].mean(), 3), int((b == i).sum())) for i in range(10)])


if __name__ == "__main__":
    main()
