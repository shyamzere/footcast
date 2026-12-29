"""Fit everything on today's data and write the one file the website reads."""
import json
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import odds, scorers
from .data import current_season, load
from .evaluate import report, save
from .learn import BASE, COMPS, RHO, VIEWS, Learner, build, history_rows, rates_row
from .model import fit, matrix, summary
from .names import display

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "data" / "ledger.json"
SITE = ROOT / "site" / "data.json"
SHOW = {"en.1": "Premier League", "es.1": "La Liga", "cl": "Champions League"}
SIMS = 20000


def features(fits, H, today, rows):
    """rows: (comp, home, away, day or None). With no day, both sides count as equally rested."""
    out, keep = [], []
    for comp, h, a, day in rows:
        r = rates_row(fits, comp, h, a)
        if r is None:
            continue
        elo, fh, fa, rh, ra = H.features(day or today, h, a)
        if day is None or (day - today).days > 10:
            rh = ra = 7
        out.append([*r, elo, fh, fa, rh, ra, comp])
        keep.append((comp, h, a))
    return keep, pd.DataFrame(out, columns=[*BASE, "elo", "form_h", "form_a", "rest_h", "rest_a", "comp"])


def simulate(played, rates, teams, spots, rng):
    """Play out the rest of the season many times. Ties go to goal difference, then goals scored."""
    ix = {t: i for i, t in enumerate(teams)}
    T = len(teams)
    pts, gd, gf = np.zeros(T), np.zeros(T), np.zeros(T)
    now = {t: dict(p=0, pts=0, gd=0) for t in teams}

    def add(P, D, F, h, a, x, y):
        P[..., h] += np.where(x > y, 3, np.where(x == y, 1, 0))
        P[..., a] += np.where(y > x, 3, np.where(x == y, 1, 0))
        D[..., h] += x - y
        D[..., a] += y - x
        F[..., h] += x
        F[..., a] += y

    for r in played.itertuples():
        add(pts, gd, gf, ix[r.home], ix[r.away], r.hg, r.ag)
        now[r.home]["p"] += 1
        now[r.away]["p"] += 1
    base = pts.copy()
    for t, i in ix.items():
        now[t]["pts"], now[t]["gd"] = int(pts[i]), int(gd[i])
    P, D, F = (np.tile(v, (SIMS, 1)) for v in (pts, gd, gf))
    # a club can be better or worse than we think, all season long, so strengths wobble between simulations
    form = rng.normal(0, 0.09, (SIMS, T))
    for (h, a), (lh, la) in rates.items():
        i, j = ix[h], ix[a]
        tilt = form[:, i] - form[:, j]
        add(P, D, F, i, j, rng.poisson(lh * np.exp(tilt)), rng.poisson(la * np.exp(-tilt)))
    order = np.argsort(-(P * 1e6 + D * 1e3 + F + rng.random(P.shape) * 0.5), axis=1)
    rank = np.empty_like(order)
    np.put_along_axis(rank, order, np.arange(T)[None, :].repeat(SIMS, 0), 1)
    top, down = spots
    table = [dict(team=t, played=now[t]["p"], pts=now[t]["pts"], gd=now[t]["gd"], proj=round(float(P[:, i].mean()), 1),
                  title=round(float((rank[:, i] == 0).mean()), 4), top=round(float((rank[:, i] < top).mean()), 4),
                  down=round(float((rank[:, i] >= T - down).mean()), 4)) for t, i in ix.items()]
    return sorted(table, key=lambda r: (-r["proj"], r["team"]))


def not_started(kickoff, now):
    """True if we are sure the match has not kicked off. With no time given, only future days count."""
    if "T" in kickoff:
        return datetime.fromisoformat(kickoff).replace(tzinfo=timezone.utc) > now
    return kickoff[:10] > now.date().isoformat()


def ledger_update(led, fixtures, m, now, season):
    """Keep every prediction made before kick-off, then mark it once the result is in."""
    for f in fixtures:
        k = f"{season}|{f['comp']}|{f['home']}|{f['away']}"
        days = (date.fromisoformat(f["kickoff"][:10]) - now.date()).days
        if days <= 7 and not_started(f["kickoff"], now) and "score" not in led.get(k, {}):
            led[k] = {"date": f["kickoff"][:10], "made": now.strftime("%Y-%m-%dT%H:%MZ"), "lh": f["lh"], "la": f["la"]}
    for r in m[m.season == season].itertuples():
        k = f"{season}|{r.comp}|{r.home}|{r.away}"
        if k in led and "score" not in led[k]:
            led[k]["score"], led[k]["date"] = [int(r.hg), int(r.ag)], str(r.date.date())
    return led


def record(rows):
    """Hit rate and log loss over (lh, la, hg, ag)."""
    if not rows:
        return None
    ll, hit = [], 0
    for lh, la, x, y in rows:
        s = summary(matrix(lh, la, RHO))
        p = [s["home"], s["draw"], s["away"]]
        k = 0 if x > y else 1 if x == y else 2
        ll.append(-np.log(p[k]))
        hit += int(np.argmax(p) == k)
    return dict(n=len(rows), hit=hit, logloss=round(float(np.mean(ll)), 4))


def main():
    clock = datetime.now(timezone.utc)
    today = clock.date()
    T = pd.Timestamp(today)
    m, f = load(today)
    now = current_season(today)
    X = build(m, "2020-08-01")
    res, V = report(X)
    res = odds.add(res, V)
    save(res)

    learner = Learner().fit(X)
    fits = {v: fit(m, T + pd.Timedelta(days=1), c) for v, c in VIEWS.items()}
    H = history_rows(m)[1]

    # upcoming matches
    rows = [(r.comp, r.home, r.away, pd.Timestamp(r.kickoff[:10])) for r in f.itertuples()]
    keep, D = features(fits, H, T, rows)
    lh, la = learner.rates(D)
    rate = {k: (float(x), float(y)) for k, x, y in zip(keep, lh, la)}
    fixtures = [dict(comp=r.comp, home=r.home, away=r.away, kickoff=r.kickoff, lh=round(rate[(r.comp, r.home, r.away)][0], 3),
                     la=round(rate[(r.comp, r.home, r.away)][1], 3))
                for r in f.itertuples() if (r.comp, r.home, r.away) in rate]

    # every possible pairing, so the site can predict any match without a server
    pairs, clubs = {}, {}
    cl = m[(m.comp == "cl") & (m.season >= now - 1)]
    recent = set(m.home[(m.season == now) & m.comp.isin(COMPS)]) | set(cl.home[cl.season == now]) | set(cl.away[cl.season == now])
    for comp in SHOW:
        if comp == "cl":
            up = f[f.comp == "cl"]
            t = sorted((set(cl.home) | set(cl.away) | set(up.home) | set(up.away)) & recent & set(fits["gs"].idx), key=display)
        else:
            q = m[(m.season == now) & (m.comp == comp)]
            t = sorted(set(q.home) | set(q.away), key=display)
        k, D = features(fits, H, T, [(comp, h, a, None) for h in t for a in t if h != a])
        x, y = learner.rates(D)
        n = {c: i for i, c in enumerate(t)}
        grid = [[None] * len(t) for _ in t]
        for (_, h, a), p, q_ in zip(k, x, y):
            grid[n[h]][n[a]] = [round(float(p), 3), round(float(q_), 3)]
        pairs[comp], clubs[comp] = grid, t

    rng = np.random.default_rng(7)
    tables = {}
    for comp, spots in (("en.1", (4, 3)), ("es.1", (4, 3))):
        q = m[(m.season == now) & (m.comp == comp)]
        r = {(h, a): v for (c, h, a), v in rate.items() if c == comp}
        if len(q) + len(r) == 380:
            tables[comp] = simulate(q, r, clubs[comp], spots, rng)

    sc = scorers.current(now)
    players = {}
    if sc is not None:
        for t, g in sc.groupby("team"):
            g = g[g.share > 0.02].sort_values("share", ascending=False).head(6)
            players[t] = [[r.name_, round(float(r.share), 4)] for r in g.rename(columns={"name": "name_"}).itertuples()]

    led = json.loads(LEDGER.read_text("utf-8")) if LEDGER.exists() else {}
    led = ledger_update(led, fixtures, m, clock, now)
    LEDGER.write_text(json.dumps(led, indent=0, sort_keys=True, ensure_ascii=False), "utf-8")
    done = [v for v in led.values() if "score" in v]
    last = V[V.season == now].sort_values("date").tail(12)[::-1]
    out = dict(
        updated=clock.strftime("%Y-%m-%dT%H:%MZ"), rho=RHO, season=f"{now}-{str(now + 1)[2:]}",
        data_to={c: str(m.date[(m.comp == c) & (m.season == now)].max().date()) for c in SHOW}, comps=SHOW,
        names={c: display(c) for c in sorted(set(sum(clubs.values(), [])))}, clubs=clubs, pairs=pairs, fixtures=fixtures,
        tables=tables, scorers=players, evaluation=res,
        recent=[dict(date=str(r.date.date()), comp=r.comp, home=r.home, away=r.away, lh=round(r.lh, 3), la=round(r.la, 3),
                     score=[int(r.hg), int(r.ag)]) for r in last.itertuples()],
        live=record([(v["lh"], v["la"], *v["score"]) for v in done]), matches=int(len(m)))
    SITE.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    print(f"{len(fixtures)} fixtures, {len(m)} matches, {SITE.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
