"""The learning layer.

Four goals models (goals or chance quality, long or short memory) each give a view of a match. This module adds
Elo, recent form and rest, and trains a model on past predictions to turn all of that into expected goals.
Five models share the job. One predicts each side's goals, which gives every scoreline. The other four predict win,
draw or loss directly: boosted trees, random trees, a plain regression and a small neural network. Their result chances
are averaged, and the scorelines are rescaled to match, so every number on the site agrees with every other.
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression, PoissonRegressor
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .model import Config, chance_quality, fit, matrix, summary

VIEWS = {
    "gs": Config(half_life=500, ridge=4, goals=1.0),
    "gf": Config(half_life=120, ridge=8, goals=1.0),
    "qs": Config(half_life=400, ridge=4, goals=0.0),
    "qf": Config(half_life=90, ridge=8, goals=0.0),
}
COMPS = ["cl", "de.1", "en.1", "es.1", "fr.1", "it.1"]


class History:
    """Elo, form, corner control and rest, updated match by match so nothing leaks from the future."""

    def __init__(self):
        self.elo, self.form, self.last, self.corners = {}, {}, {}, {}

    def features(self, day, h, a):
        e = lambda t: self.elo.get(t, 1450.0)
        f = lambda t: self.form.get(t, 0.0)
        r = lambda t: min((day - self.last[t]).days, 14) if t in self.last else 14
        return (e(h) - e(a)) / 400, f(h), f(a), r(h), r(a), self.corners.get(h, 0.0) - self.corners.get(a, 0.0)

    def update(self, day, h, a, hg, ag, qh, qa, corners=None):
        eh, ea = self.elo.get(h, 1450.0), self.elo.get(a, 1450.0)
        exp = 1 / (1 + 10 ** (-(eh + 65 - ea) / 400))
        res = 1.0 if hg > ag else 0.5 if hg == ag else 0.0
        step = 20 * (1 + abs(hg - ag)) ** 0.5 * (res - exp)
        self.elo[h], self.elo[a] = eh + step, ea - step
        # form: running average of chance-quality margin compared with what Elo expected
        sur = (qh - qa) - 3 * (exp - 0.5)
        self.form[h] = 0.8 * self.form.get(h, 0.0) + 0.2 * sur
        self.form[a] = 0.8 * self.form.get(a, 0.0) - 0.2 * sur
        # who wins the corner count, adjusted for the opponent: a sign of territory that goals and shots miss
        if corners is not None:
            miss = corners - 1.0 - (self.corners.get(h, 0.0) - self.corners.get(a, 0.0))
            self.corners[h] = self.corners.get(h, 0.0) + 0.05 * miss
            self.corners[a] = self.corners.get(a, 0.0) - 0.05 * miss
        self.last[h] = self.last[a] = day


RHO = -0.055  # chosen on 2022-23 and 2023-24
EXTRA = ["elo", "form_h", "form_a", "rest_h", "rest_a", "corners"]
BASE = [f"{v}_{s}" for v in VIEWS for s in ("h", "a")]


def rates_row(fits, comp, h, a, neutral=False):
    out = []
    for v in VIEWS:
        r = fits[v].rates(comp, h, a, neutral)
        if r is None:
            return None
        out += [np.log(r[0]), np.log(r[1])]
    return out


def history_rows(m):
    # shot values are learned on the oldest seasons only, so later tests stay honest
    # form is about the last few weeks, when the open xG isn't out yet, so it goes without
    fresh = m.assign(hxg=m.hxg.mask(m.late), axg=m.axg.mask(m.late)) if "late" in m else m
    qh, qa = chance_quality(fresh, learn_before="2020-08-01")
    qh, qa = qh.fillna(m.hg.astype(float)), qa.fillna(m.ag.astype(float))
    H, out = History(), {}
    for r, x, z in zip(m.itertuples(), qh, qa):
        out[r.Index] = H.features(r.date, r.home, r.away)
        H.update(r.date, r.home, r.away, r.hg, r.ag, x, z, r.hc - r.ac if r.hc == r.hc and r.ac == r.ac else None)
    return pd.DataFrame.from_dict(out, orient="index", columns=EXTRA), H


def build(m, start, end=None):
    """One row per match since `start`, with every view's prediction made before that week began."""
    end = pd.Timestamp(end) if end is not None else m.date.max() + pd.Timedelta(days=1)
    t = m[(m.date >= pd.Timestamp(start)) & (m.date < end) & m.comp.isin(COMPS)]
    warm, rows, ix = {}, [], []
    for wk, g in t.groupby(pd.Grouper(key="date", freq="W-MON", label="left", closed="left")):
        if not len(g):
            continue
        warm = {v: fit(m, wk, c, warm.get(v)) for v, c in VIEWS.items()}
        for r in g.itertuples():
            row = rates_row(warm, r.comp, r.home, r.away)
            if row:
                rows.append(row)
                ix.append(r.Index)
    X = pd.DataFrame(rows, index=ix, columns=BASE)
    return X.join(history_rows(m)[0]).join(m[["date", "season", "comp", "home", "away", "hg", "ag"]])


def long(X):
    """Two rows per match, one for each side's goals, described from that side's point of view."""
    def side(us, them, sign, is_home):
        d = pd.DataFrame(index=X.index)
        for v in VIEWS:
            d[f"{v}_us"], d[f"{v}_them"] = X[f"{v}_{us}"], X[f"{v}_{them}"]
        d["elo"], d["corners"] = sign * X.elo, sign * X.corners
        d["form_us"], d["form_them"] = X[f"form_{us}"], X[f"form_{them}"]
        d["rest"] = (X[f"rest_{us}"] - X[f"rest_{them}"]).clip(-5, 5)
        d["home"] = is_home
        d["cl"] = (X.comp == "cl").astype(float)
        return d
    return pd.concat([side("h", "a", 1, 1.0), side("a", "h", -1, 0.0)])


def result_features(X):
    return np.c_[X[BASE], X[["elo", "form_h", "form_a", "corners"]], X.rest_h - X.rest_a, X.comp == "cl"]


class Learner:
    def __init__(self, kind="glm+gbm", alpha=0.01, half_life=1800):
        self.kind, self.alpha, self.half_life = kind, alpha, half_life

    def fit(self, X):
        L = long(X)
        y = np.r_[X.hg, X.ag].astype(float)
        w = 0.5 ** ((X.date.max() - X.date).dt.days.to_numpy() / self.half_life)
        w = np.r_[w, w]
        self.parts = []
        if "glm" in self.kind:
            g = make_pipeline(StandardScaler(), PoissonRegressor(alpha=self.alpha, max_iter=2000))
            self.parts.append(g.fit(L, y, poissonregressor__sample_weight=w))
        if "gbm" in self.kind:
            g = HistGradientBoostingRegressor(loss="poisson", learning_rate=0.03, max_iter=150, max_leaf_nodes=6,
                                              min_samples_leaf=150, l2_regularization=20, random_state=0)
            self.parts.append(g.fit(L, y, sample_weight=w))
        F = result_features(X)
        res = np.where(X.hg > X.ag, 0, np.where(X.hg == X.ag, 1, 2))
        ok = ~np.isnan(F.astype(float)).any(1)
        F, res = F[ok].astype(float), res[ok]
        self.direct = [
            HistGradientBoostingClassifier(learning_rate=0.03, max_iter=120, max_leaf_nodes=6, min_samples_leaf=200, l2_regularization=30, random_state=0),
            ExtraTreesClassifier(400, min_samples_leaf=60, max_features=0.5, random_state=0, n_jobs=-1),
            make_pipeline(StandardScaler(), LogisticRegression(C=0.02, max_iter=2000)),
            *[make_pipeline(StandardScaler(), MLPClassifier((24,), alpha=3, learning_rate_init=0.002, max_iter=60, early_stopping=True, random_state=k)) for k in range(4)],
        ]
        for d in self.direct:
            d.fit(F, res)
        return self

    def result(self, X):
        """Win, draw and loss chances from the four direct models. The neural network is the average of four runs."""
        P = [d.predict_proba(result_features(X).astype(float)) for d in self.direct]
        return np.mean([P[0], P[1], P[2], np.mean(P[3:], axis=0)], axis=0)

    def predict(self, X):
        """Expected goals for each side, and the blended chances of home win, draw and away win."""
        lh, la = self.rates(X)
        goals = np.array([[s["home"], s["draw"], s["away"]] for s in (summary(matrix(a, b, RHO)) for a, b in zip(lh, la))])
        return lh, la, (goals + 4 * self.result(X)) / 5

    def rates(self, X):
        L = long(X)
        p = np.exp(np.mean([np.log(np.clip(g.predict(L), 0.05, 8)) for g in self.parts], axis=0))
        return p[:len(X)], p[len(X):]
