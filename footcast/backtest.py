"""Walk-forward testing: every match is predicted using only what was known before that week."""
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from .model import Config, fit, matrix, summary

TARGET = ["en.1", "es.1", "cl"]


def walk(m, cfg, start, end, comps=TARGET):
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    t = m[(m.date >= start) & (m.date < end) & m.comp.isin(comps)]
    warm, out = None, []
    for wk, g in t.groupby(pd.Grouper(key="date", freq="W-MON", label="left", closed="left")):
        if not len(g):
            continue
        warm = fit(m, wk, cfg, warm)
        for r in g.itertuples():
            lam = warm.rates(r.comp, r.home, r.away)
            if lam:
                out.append((r.Index, r.date, r.comp, r.home, r.away, r.hg, r.ag, *lam))
    return pd.DataFrame(out, columns=["i", "date", "comp", "home", "away", "hg", "ag", "lh", "la"]).set_index("i")


def probs(p, rho):
    return pd.DataFrame([summary(matrix(a, b, rho)) for a, b in zip(p.lh, p.la)], index=p.index)


def outcome(p):
    return np.where(p.hg > p.ag, 0, np.where(p.hg == p.ag, 1, 2))


def score(P, y):
    P = np.clip(np.asarray(P, float), 1e-9, 1)
    P = P / P.sum(1, keepdims=True)
    O = np.eye(3)[y]
    return dict(n=len(y), logloss=float(-np.log(P[np.arange(len(y)), y]).mean()),
                rps=float((np.cumsum(P - O, 1)[:, :2] ** 2).sum(1).mean() / 2), hit=float((P.argmax(1) == y).mean()))


def _run(a):
    m, cfg, s, e = a
    p = walk(m, cfg, s, e)
    y = outcome(p)
    best = min(((score(probs(p, r)[["home", "draw", "away"]], y)["logloss"], r) for r in (-0.12, -0.08, -0.04, 0.0)))
    sc = score(probs(p, best[1])[["home", "draw", "away"]], y)
    return cfg, best[1], sc


def tune(m, grid, s, e):
    with ProcessPoolExecutor(2) as ex:
        for cfg, rho, sc in ex.map(_run, [(m, c, s, e) for c in grid]):
            print(f"hl={cfg.half_life:.0f} ridge={cfg.ridge} goals={cfg.goals} xg={cfg.use_xg} shr={cfg.shrink} rho={rho} "
                  f"ll={sc['logloss']:.4f} rps={sc['rps']:.4f} hit={sc['hit']:.3f} n={sc['n']}", flush=True)
