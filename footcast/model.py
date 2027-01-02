"""The goals model.

Every club gets an attack and a defence strength. Expected goals in a match are
    exp(competition level + home advantage + attack - opponent defence)
fitted by weighted Poisson likelihood, where recent matches count more. Strengths are pulled towards the
average of the club's division, and Champions League games are what put the divisions on one scale.
A Dixon-Coles correction then adjusts the four lowest scorelines.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import gammaln

LAG = 31  # days before the open expected goals data comes out
N = 11  # scorelines from 0 to 10 goals


@dataclass
class Config:
    half_life: float = 270.0   # days until a match counts half
    ridge: float = 8.0         # pull towards the division average
    goals: float = 0.4         # weight on goals; the rest goes to chance quality
    rho: float = -0.06         # Dixon-Coles low-score correction
    shrink: float = 1.0        # <1 pulls the gap between the sides together
    use_xg: bool = True
    window: int = 1500         # days of history used


@dataclass
class Fit:
    idx: dict
    att: np.ndarray
    dfn: np.ndarray
    mu: dict
    home: dict
    cfg: Config
    theta: np.ndarray = field(repr=False, default=None)

    def rates(self, comp, h, a, neutral=False):
        i, j = self.idx.get(h), self.idx.get(a)
        if i is None or j is None or comp not in self.mu:
            return None
        lh = self.mu[comp] + (self.home[comp] / 2 if neutral else self.home[comp]) + self.att[i] - self.dfn[j]
        la = self.mu[comp] + (self.home[comp] / 2 if neutral else 0) + self.att[j] - self.dfn[i]
        mid, gap = (lh + la) / 2, (lh - la) / 2 * self.cfg.shrink
        return float(np.exp(mid + gap)), float(np.exp(mid - gap))


def chance_quality(m: pd.DataFrame, use_xg=True, learn_before=None):
    """Goals a side would score on average from the chances it had. Real xG if we have it, else from shots."""
    ok = m.hst.notna()
    if learn_before is not None:
        ok &= m.date < pd.Timestamp(learn_before)
    X = np.r_[np.c_[m.hst[ok], m.hs[ok] - m.hst[ok]], np.c_[m.ast[ok], m.as_[ok] - m.ast[ok]]]
    y = np.r_[m.hg[ok], m.ag[ok]]
    X1 = np.c_[X, np.ones(len(X))]
    b = np.linalg.solve(X1.T @ X1, X1.T @ y) if len(y) > 200 else np.array([0.3, 0.02, 0.0])
    f = lambda on, tot: b[0] * on + b[1] * (tot - on) + b[2]
    qh, qa = f(m.hst, m.hs), f(m.ast, m.as_)
    if use_xg:
        qh, qa = m.hxg.fillna(qh), m.axg.fillna(qa)
    return qh.clip(lower=0.05), qa.clip(lower=0.05)


def fit(m: pd.DataFrame, asof, cfg: Config, warm: Fit | None = None) -> Fit:
    asof = pd.Timestamp(asof)
    m = m[(m.date < asof) & (m.date >= asof - pd.Timedelta(days=cfg.window))]
    if "late" in m:
        soon = m.late & (m.date >= asof - pd.Timedelta(days=LAG))
        m = m.assign(hxg=m.hxg.mask(soon), axg=m.axg.mask(soon))
    qh, qa = chance_quality(m, cfg.use_xg)
    g = cfg.goals
    yh = np.where(qh.notna(), g * m.hg + (1 - g) * qh.fillna(0), m.hg).astype(float)
    ya = np.where(qa.notna(), g * m.ag + (1 - g) * qa.fillna(0), m.ag).astype(float)
    w = 0.5 ** ((asof - m.date).dt.days.to_numpy() / cfg.half_life)

    teams = pd.unique(pd.concat([m.home, m.away]))
    idx = {t: i for i, t in enumerate(teams)}
    comps = sorted(m.comp.unique())
    cid = {c: k for k, c in enumerate(comps)}
    # a club's division is the last one it played league football in
    lg = m[m.comp != "cl"]
    last = dict(zip(pd.concat([lg.home, lg.away]).to_numpy(), pd.concat([lg.comp, lg.comp]).to_numpy()))
    both = pd.concat([lg[["date", "home", "comp"]].set_axis(["d", "t", "c"], axis=1),
                      lg[["date", "away", "comp"]].set_axis(["d", "t", "c"], axis=1)]).sort_values("d", kind="stable")
    last = dict(zip(both.t, both.c))
    groups = [*[c for c in comps if c != "cl"], "other"]
    gid = {c: k for k, c in enumerate(groups)}
    G = np.array([gid[last.get(t, "other")] for t in teams])

    T, C, S = len(teams), len(comps), len(groups)
    H, A, K = m.home.map(idx).to_numpy(), m.away.map(idx).to_numpy(), m.comp.map(cid).to_numpy()
    lam = cfg.ridge

    def unpack(p):
        return p[:T], p[T:2 * T], p[2 * T:2 * T + S], p[2 * T + S:2 * T + S + C], p[2 * T + S + C:]

    def loss(p):
        a, d, s, mu, hm = unpack(p)
        att, dfn = a + s[G], d + s[G]
        eh, ea = mu[K] + hm[K] + att[H] - dfn[A], mu[K] + att[A] - dfn[H]
        lh, la = np.exp(eh), np.exp(ea)
        val = np.sum(w * (lh - yh * eh + la - ya * ea)) + lam / 2 * (a @ a + d @ d) + s @ s + 2 * np.sum((hm - 0.22) ** 2)
        rh, ra = w * (lh - yh), w * (la - ya)
        ga = np.bincount(H, rh, T) + np.bincount(A, ra, T)
        gd = -np.bincount(A, rh, T) - np.bincount(H, ra, T)
        gs = np.bincount(G, ga + gd, S)
        return val, np.concatenate([ga + lam * a, gd + lam * d, gs + 2 * s, np.bincount(K, rh + ra, C),
                                    np.bincount(K, rh, C) + 4 * (hm - 0.22)])

    p0 = np.concatenate([np.zeros(2 * T + S), np.full(C, 0.2), np.full(C, 0.22)])
    if warm is not None and warm.theta is not None:
        a, d, s, mu, hm = warm.theta
        for t, i in idx.items():
            if t in warm.idx:
                p0[i], p0[T + i] = a[warm.idx[t]], d[warm.idx[t]]
        if len(s) == S and len(mu) == C:
            p0[2 * T:] = np.concatenate([s, mu, hm])
    r = minimize(loss, p0, jac=True, method="L-BFGS-B", options=dict(maxiter=400, ftol=1e-9))
    a, d, s, mu, hm = unpack(r.x)
    return Fit(idx, a + s[G], d + s[G], dict(zip(comps, mu)), dict(zip(comps, hm)), cfg, (a, d, s, mu, hm))


def matrix(lh, la, rho):
    """Probability of every scoreline: rows are home goals, columns away goals."""
    k = np.arange(N)
    ph, pa = np.exp(k * np.log(lh) - lh - gammaln(k + 1)), np.exp(k * np.log(la) - la - gammaln(k + 1))
    M = np.outer(ph, pa)
    rho = max(rho, -0.9 / max(lh, la, 1), -0.9 / (lh * la) if lh * la > 1 else -0.9)
    M[0, 0] *= 1 - lh * la * rho
    M[0, 1] *= 1 + lh * rho
    M[1, 0] *= 1 + la * rho
    M[1, 1] *= 1 - rho
    return M / M.sum()


def adjust(M, p):
    """Rescale a scoreline table so its win, draw and loss totals equal p, keeping the shape within each."""
    k = np.arange(N)
    side = np.sign(k[:, None] - k[None, :])
    out = M.copy()
    for s, q in zip((1, 0, -1), p):
        out[side == s] *= q / M[side == s].sum()
    return out / out.sum()


def summary(M):
    k = np.arange(N)
    tot = k[:, None] + k[None, :]
    return dict(home=float(np.tril(M, -1).sum()), draw=float(np.trace(M)), away=float(np.triu(M, 1).sum()),
                over25=float(M[tot > 2].sum()), btts=float(M[1:, 1:].sum()))
