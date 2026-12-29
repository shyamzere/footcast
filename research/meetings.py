"""Does the last meeting matter? Compares what happened with what the model already expected."""
from collections import defaultdict

import numpy as np

from footcast.backtest import outcome
from footcast.data import load
from footcast.learn import Learner, build

m, _ = load()
X = build(m, "2006-08-01", "2024-07-01")
past, edge = defaultdict(list), {}
for r in m.itertuples():
    k = tuple(sorted((r.home, r.away)))
    seen = [gd if h == r.home else -gd for h, gd in past[k]]
    last5 = seen[-6:]
    edge[r.Index] = dict(last=np.sign(seen[-1]) if seen else 0, heavy=np.sign(seen[-1]) if seen and abs(seen[-1]) >= 3 else 0,
                         bogey=(1 if min(last5) >= 0 else -1 if max(last5) <= 0 else 0) if len(last5) >= 5 else 0)
    past[k].append((r.home, r.hg - r.ag))
won, said = defaultdict(list), defaultdict(list)
for s in range(2016, 2024):
    V = X[X.season == s]
    P, y = Learner().fit(X[X.season < s]).predict(V)[2], outcome(V)
    for i, ix in enumerate(V.index):
        for k, z in edge[ix].items():
            if z:
                won[k].append(y[i] == (0 if z > 0 else 2))
                said[k].append(P[i, 0 if z > 0 else 2])
for k in won:
    n = len(won[k])
    print(f"{k:6} {n:6} matches: won {np.mean(won[k]):.3f}, model already expected {np.mean(said[k]):.3f} (+-{1.96 * np.std(won[k]) / n ** 0.5:.3f})")
