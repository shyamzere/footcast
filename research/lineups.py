"""How much do missing regulars matter? Measures WEIGHT in footcast/lineups.py from starting line-ups since 2022-23."""
import io
from collections import defaultdict, deque

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar

from footcast.backtest import outcome
from footcast.data import current_season, get, label, load
from footcast.learn import Learner, build
from footcast.lineups import GAMES, value
from footcast.names import club

m, _ = load()
X = build(m, "2013-08-01")
gone = {}
for y in range(2022, current_season() + 1):
    text = get(f"vaastav/Fantasy-Premier-League/master/data/{label(y)}/gws/merged_gw.csv", False)
    d = pd.read_csv(io.StringIO(text), on_bad_lines="skip", low_memory=False)
    d["wh"] = d.was_home.astype(str).str.lower() == "true"
    side = d.groupby(["fixture", "wh"]).team.agg(lambda s: s.mode()[0]).unstack()
    d["home"], d["away"] = d.fixture.map(side[True]).map(club), d.fixture.map(side[False]).map(club)
    d["t"] = np.where(d.wh, d.home, d.away)
    for t, g in d.groupby("t"):
        hist, n = defaultdict(lambda: deque(maxlen=GAMES)), 0
        for _, q in g.groupby("kickoff_time"):
            if q.starts.sum() < 11:
                continue
            worth = [(np.mean(hist[e]) if hist[e] else 0) * value(v / 10) for e, v in zip(q.element, q.value)]
            if n >= 3:
                gone[(y, q.home.iloc[0], q.away.iloc[0], t)] = np.dot(worth, q.starts == 0) / max(sum(worth), 0.1)
            for e, s in zip(q.element, q.starts):
                hist[e].append(s)
            n += 1
P, y, z, S = [], [], [], []
for s in range(2022, current_season() + 1):
    V = X[(X.season == s) & (X.comp == "en.1")]
    p, o = Learner().fit(X[X.season < s]).predict(V)[2], outcome(V)
    for i, r in enumerate(V.itertuples()):
        h, a = gone.get((s, r.home, r.away, r.home)), gone.get((s, r.home, r.away, r.away))
        if h is not None and a is not None:
            P.append(p[i]), y.append(o[i]), z.append(a - h), S.append(s)
P, y, z, S = map(np.array, (P, y, z, S))


def gain(w, k):
    q = P[k] * np.exp(np.c_[w * z[k], np.zeros(k.sum()), -w * z[k]])
    i = np.arange(k.sum())
    return np.log(q[i, y[k]] / q.sum(1)) - np.log(P[k][i, y[k]])


def best(k):
    return minimize_scalar(lambda w: -gain(w, k).sum() + 2 * w * w, bounds=(-3, 3), method="bounded").x


print("weight", round(best(S > 0), 2), "matches", len(y))
print("gain when each season is scored with the others' weight:", {int(s): round(float(gain(best(S != s), S == s).mean()), 4) for s in np.unique(S)})
