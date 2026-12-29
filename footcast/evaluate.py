"""The final exam: seasons from 2024-25 on, which played no part in choosing the model."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .backtest import TARGET, outcome, probs, score
from .learn import RHO, Learner
from .model import adjust, matrix, summary

OUT = Path(__file__).resolve().parent.parent / "data" / "evaluation.json"
WDL = ["home", "draw", "away"]


def exam(X, first=2024):
    """Predict each season with a learner trained only on the seasons before it."""
    out = []
    for s in sorted(X.season[X.season >= first].unique()):
        L = Learner().fit(X[X.season < s])
        V = X[(X.season == s) & X.comp.isin(TARGET)].copy()
        V["lh"], V["la"], P = L.predict(V)
        V[["ph", "pd", "pa"]] = P
        out.append(V)
    return pd.concat(out)


def table(r):
    return adjust(matrix(r.lh, r.la, RHO), (r.ph, r.pd, r.pa))


def final(V):
    return pd.DataFrame([summary(table(r)) for r in V.itertuples()], index=V.index)


def calls(P, y):
    """The safest call: the side less likely to lose, and whether it did avoid defeat."""
    h, d, a = P.T
    fav = np.where(h >= a, 0, 2)
    return y != 2 - fav, np.maximum(h, a) + d


def report(X, first=2024):
    V = exam(X, first)
    P, y = final(V), outcome(V)
    tr = X[(X.season < first) & X.comp.isin(TARGET)]
    base = np.bincount(outcome(tr), minlength=3) / len(tr)
    plain = V.assign(lh=np.exp(V.gs_h), la=np.exp(V.gs_a))
    from sklearn.linear_model import LogisticRegression
    elo = LogisticRegression().fit(tr[["elo"]], outcome(tr)).predict_proba(V[["elo"]])
    res = {"seasons": sorted(int(s) for s in V.season.unique()), "from": str(V.date.min().date()), "to": str(V.date.max().date()),
           "footcast": score(P[WDL], y), "plain": score(probs(plain, RHO)[WDL], y), "elo": score(elo, y),
           "base": score(np.tile(base, (len(y), 1)), y)}
    res["by_comp"] = {}
    for c in TARGET:
        k = (V.comp == c).to_numpy()
        q, z = P[WDL].to_numpy()[k], y[k]
        ok, said = calls(q, z)
        sure = said >= 0.75
        res["by_comp"][c] = score(q, z) | dict(home=float((z == 0).mean()), safe=float(ok.mean()), sure_n=int(sure.sum()), sure=float(ok[sure].mean()),
                                        score_top1=float(np.mean([np.argmax(table(r)) == r.hg * 11 + r.ag for r in V[k].itertuples() if max(r.hg, r.ag) < 11])),
                                        tiers=[dict(over=t, n=int((q.max(1) >= t).sum()), hit=float((q.argmax(1) == z)[q.max(1) >= t].mean())) for t in (0.5, 0.6, 0.7, 0.8)],
                                        draws=int((q.argmax(1) == 1).sum()))
    # paired bootstrap: is the gain over the plain goals model real?
    pick = lambda Q: -np.log(np.asarray(Q[WDL])[np.arange(len(y)), y])
    d = pick(probs(plain, RHO)) - pick(P)
    rng = np.random.default_rng(0)
    bs = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(4000)]
    res["gain_ci"] = [float(np.quantile(bs, q)) for q in (0.025, 0.5, 0.975)]
    # calibration: when we say 60%, does it happen 60% of the time?
    p, hit = P[WDL].to_numpy().ravel(), np.eye(3)[y].ravel()
    bins = np.clip((p * 10).astype(int), 0, 8)
    res["calibration"] = [dict(said=float(p[bins == b].mean()), happened=float(hit[bins == b].mean()), n=int((bins == b).sum()))
                          for b in range(9) if (bins == b).sum() >= 20]
    tot, both = (V.hg + V.ag > 2).to_numpy(), ((V.hg > 0) & (V.ag > 0)).to_numpy()
    res["over25_hit"] = float(((P.over25 > 0.5).to_numpy() == tot).mean())
    res["btts_hit"] = float(((P.btts > 0.5).to_numpy() == both).mean())
    res["over25_base"], res["btts_base"] = float(max(tot.mean(), 1 - tot.mean())), float(max(both.mean(), 1 - both.mean()))
    top1 = top3 = 0
    for r in V.itertuples():
        M, x, z = table(r), r.hg, r.ag
        order = np.argsort(M.ravel())[::-1][:3]
        k = x * M.shape[1] + z if max(x, z) < M.shape[0] else -1
        top1 += k == order[0]
        top3 += k in order
    res["score_top1"], res["score_top3"] = top1 / len(V), top3 / len(V)
    fav = P[WDL].max(axis=1).to_numpy()
    right = P[WDL].to_numpy().argmax(1) == y
    res["confident"] = [dict(over=t, n=int((fav >= t).sum()), hit=float(right[fav >= t].mean())) for t in (0.5, 0.6, 0.7, 0.8)]
    ok, said = calls(P[WDL].to_numpy(), y)
    res["calls"] = dict(n=len(y), hit=float(ok.mean()), said=float(said.mean()),
                        tiers=[dict(over=t, n=int((said >= t).sum()), hit=float(ok[said >= t].mean())) for t in (0.75, 0.8, 0.85, 0.9)])
    return res, V


def save(res):
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1))
