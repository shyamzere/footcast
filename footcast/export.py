"""Fit everything on today's data and write the one file the website reads."""
import io
import json
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import lineups, odds, props
from .data import OLB, TEAM_STATS, current_season, get, load, team_stats
from .evaluate import calls, report, save
from .learn import BASE, COMPS, EXTRA, RHO, VIEWS, Learner, build, history_rows, rates_row
from .model import fit, matrix, summary
from .names import club, display

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "data" / "ledger.json"
PRICES = ROOT / "data" / "prices.json"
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
        elo, fh, fa, rh, ra, corners = H.features(day or today, h, a)
        if day is None or (day - today).days > 10:
            rh = ra = 7
        out.append([*r, elo, fh, fa, rh, ra, corners, comp])
        keep.append((comp, h, a))
    return keep, pd.DataFrame(out, columns=[*BASE, *EXTRA, "comp"])


def pack(lh, la, p):
    """What the site needs for one match: expected goals, then the chances of a home win and a draw."""
    return [round(float(lh), 3), round(float(la), 3), round(float(p[0]), 4), round(float(p[1]), 4)]


def wdl(lh, la):
    s = summary(matrix(lh, la, RHO))
    return s["home"], s["draw"], s["away"]


def level(lh, la, p):
    """Shift goals between the sides until a plain goals model gives the blended balance of wins (for simulations)."""
    lo, hi = -1.5, 1.5
    want = p[0] - p[2]
    for _ in range(30):
        t = (lo + hi) / 2
        h, _, a = wdl(lh * np.exp(t), la * np.exp(-t))
        lo, hi = (t, hi) if h - a < want else (lo, t)
    return float(lh * np.exp(t)), float(la * np.exp(-t))


def club_facts(m, fits, H, clubs, now, today):
    """The plain facts behind a prediction: strengths, rankings and form for each club."""
    out = {}
    for comp, teams in clubs.items():
        att, dfn = ({t: (fits["gs"].__dict__[k][fits["gs"].idx[t]] + fits["qs"].__dict__[k][fits["qs"].idx[t]]) / 2 for t in teams} for k in ("att", "dfn"))
        ra, rd = (sorted(teams, key=lambda t: -v[t]) for v in (att, dfn))
        re = sorted(teams, key=lambda t: -H.elo.get(t, 1450))
        out[comp] = {t: [ra.index(t) + 1, rd.index(t) + 1, re.index(t) + 1, round(H.elo.get(t, 1450)), round(H.form.get(t, 0), 2)] for t in teams}
    return out


def results(m, clubs, now):
    """Compact list of past meetings and recent matches: [days since 2018, home index, away index, goals, goals]."""
    out = {}
    for comp, teams in clubs.items():
        ix = {t: i for i, t in enumerate(teams)}
        q = m[(m.comp == comp) & (m.season >= now - 4) & m.home.isin(teams) & m.away.isin(teams)]
        out[comp] = [[(r.date - pd.Timestamp("2018-01-01")).days, ix[r.home], ix[r.away], r.hg, r.ag] for r in q.itertuples()]
    return out


def form_list(m, clubs, now):
    out = {}
    for t in sorted(set(sum(clubs.values(), []))):
        q = m[(m.season == now) & ((m.home == t) | (m.away == t))].tail(6)
        out[t] = [[str(r.date.date()), r.comp, int(r.home == t), display(r.away if r.home == t else r.home), *((r.hg, r.ag) if r.home == t else (r.ag, r.hg))]
                  for r in q.itertuples()]
    return out


def player_block(d, teams, T, now):
    """Everything the browser needs to answer player questions."""
    R = props.rates(d, T + pd.Timedelta(days=1))
    st = get(f"{OLB}{now}-{now + 1}/playerstats.csv", True)
    pl = get(f"{OLB}{now}-{now + 1}/players.csv", True)
    tm = get(f"{OLB}{now}-{now + 1}/teams.csv", True)
    if not (st and pl and tm):
        return None
    s = pd.read_csv(io.StringIO(st), low_memory=False).sort_values("gw").drop_duplicates("id", keep="last").set_index("id")
    p = pd.read_csv(io.StringIO(pl)).drop_duplicates("player_id").set_index("player_id")
    code = {int(r.code): club(r.name_) for r in pd.read_csv(io.StringIO(tm)).rename(columns={"name": "name_"}).itertuples()}
    c = pd.DataFrame(dict(code=p.player_code, team=p.team_code.map(code), status=s.status.reindex(p.index), news=s.news.reindex(p.index),
                          chance=pd.to_numeric(s.chance_of_playing_next_round, errors="coerce").reindex(p.index))).drop_duplicates("code").set_index("code")
    R = R[R.index.isin(c.index)].copy()
    R["team"] = c.team.reindex(R.index)
    status = c.status.reindex(R.index)
    avail = (c.chance.reindex(R.index) / 100).where(lambda x: x.notna(), status.map({"a": 1.0, "d": 0.5}).fillna(0.0)).astype(float)
    avail[status.isin(["u", "i", "s", "n"]) & c.chance.reindex(R.index).isna()] = 0.0
    R = props.scoring_shares(R, avail)
    F = props.opponent_factors(d, T + pd.Timedelta(days=1))
    full = {r.player_code: f"{r.first_name} {r.second_name}" for r in p.itertuples()}
    players, out_list = {}, {}
    for code_, r in R[R.team.isin(teams)].iterrows():
        gone, a = status[code_] == "u", float(avail[code_])
        news = c.news.get(code_)
        if a < 1 and not gone and isinstance(news, str) and r.recent + r.goals * 20 > 0:
            out_list.setdefault(r.team, []).append([r["name"], news[:90], round(a, 2), round(float(r.xg + r.xa), 2)])
        if gone or not r.mins or (r.recent < 5 and a > 0) or a == 0:
            continue
        players.setdefault(r.team, []).append([r["name"], r.pos, round(a, 2), [int(x) for x in r.mins], round(float(r.gshare), 4),
                                               round(float(r.ashare), 4), *(round(float(r[k]), 3) for k in props.COUNTS), full.get(code_, r["name"])])
    for t in players:
        players[t].sort(key=lambda x: (-x[4] - x[5], x[0]))
    for t in out_list:
        out_list[t] = sorted(out_list[t], key=lambda x: -x[3])[:8]
    return dict(players=players, out=out_list, allow={k: {t: round(float(v), 3) for t, v in F[k].items() if t in teams} for k in F},
                assists_per_goal=round(float(d.assists.sum() / d.goals.sum()), 3))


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
            led[k] = {"date": f["kickoff"][:10], "made": now.strftime("%Y-%m-%dT%H:%MZ"), "p": f["p"]}
    for r in m[m.season == season].itertuples():
        k = f"{season}|{r.comp}|{r.home}|{r.away}"
        if k in led and "score" not in led[k]:
            led[k]["score"], led[k]["date"] = [int(r.hg), int(r.ag)], str(r.date.date())
    return led


def record(rows):
    """How the live predictions have done: results right, and how often the safest call held."""
    if not rows:
        return None
    P = np.array([[p[2], p[3], 1 - p[2] - p[3]] for p, _, _ in rows])
    y = np.array([0 if x > z else 1 if x == z else 2 for _, x, z in rows])
    return dict(n=len(rows), hit=int((P.argmax(1) == y).sum()), safe=int(calls(P, y)[0].sum()),
                logloss=round(float(-np.log(P[np.arange(len(y)), y]).mean()), 4))


def main():
    clock = datetime.now(timezone.utc)
    today = clock.date()
    T = pd.Timestamp(today)
    m, f = load(today)
    now = current_season(today)
    X = build(m, "2006-08-01")
    res, V = report(X)
    res = odds.add(res, V)
    save(res)
    extra = ROOT / "data" / "lineups.json"
    if extra.exists():
        res["lineups"] = json.loads(extra.read_text())

    learner = Learner().fit(X)
    fits = {v: fit(m, T + pd.Timedelta(days=1), c) for v, c in VIEWS.items()}
    H = history_rows(m)[1]

    # upcoming matches
    rows = [(r.comp, r.home, r.away, pd.Timestamp(r.kickoff[:10])) for r in f.itertuples()]
    keep, D = features(fits, H, T, rows)
    lh, la, P = learner.predict(D)
    direct = learner.result(D)
    prices = odds.market(today)
    # the market only changes our answer once the blend has beaten us on seasons it was not tuned on
    book = res.get("bookmakers", {})
    trial = book.get("tested")
    weight = book["weight"] if trial and trial["blend"]["logloss"] < trial["footcast"]["logloss"] else 0.0
    log = json.loads(PRICES.read_text("utf-8")) if PRICES.exists() else {}
    rate, fixtures, kick = {}, [], {(r.comp, r.home, r.away): r.kickoff for r in f.itertuples()}
    for i, k in enumerate(keep):
        q = prices.get(k)
        own = [round(float(P[i][0]), 4), round(float(P[i][1]), 4)]
        if q is not None:
            if weight:
                P[i] = odds.blend(P[i], q[0], weight)
            seen = log.setdefault("|".join(k), dict(date=q[1], first=[round(float(z), 4) for z in q[0]], source=q[2]))
            moved = max(float(z) - y for z, y in zip(q[0], seen["first"])) if seen["source"] == q[2] else 0.0
        rate[k] = level(lh[i], la[i], P[i])
        views = [[round(float(z), 3) for z in v] for v in (wdl(np.exp(D.gs_h[i]), np.exp(D.gs_a[i])), wdl(np.exp(D.qs_h[i]), np.exp(D.qs_a[i])), direct[i])]
        fixtures.append(dict(comp=k[0], home=k[1], away=k[2], kickoff=kick[k], p=pack(lh[i], la[i], P[i]), views=views,
                             rest=[int(D.rest_h[i]), int(D.rest_a[i])] if (pd.Timestamp(kick[k][:10]) - T).days <= 10 else None,
                             **({"market": [round(float(z), 4) for z in q[0]], "source": q[2], "moved": round(moved, 3), "own": own} if q is not None else {})))
    PRICES.write_text(json.dumps({k: v for k, v in log.items() if v["date"] >= today.isoformat()}, indent=0, sort_keys=True, ensure_ascii=False), "utf-8")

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
        x, y, P = learner.predict(D)
        n = {c: i for i, c in enumerate(t)}
        grid = [[None] * len(t) for _ in t]
        for i, (_, h, a) in enumerate(k):
            grid[n[h]][n[a]] = pack(x[i], y[i], P[i])
        pairs[comp], clubs[comp] = grid, t

    rng = np.random.default_rng(7)
    tables = {}
    for comp, spots in (("en.1", (4, 3)), ("es.1", (4, 3))):
        q = m[(m.season == now) & (m.comp == comp)]
        r = {(h, a): v for (c, h, a), v in rate.items() if c == comp}
        if len(q) + len(r) == 380:
            tables[comp] = simulate(q, r, clubs[comp], spots, rng)

    d, ts = props.load_players(m, now), team_stats(now)
    people = player_block(d, set(clubs["en.1"]), T, now)
    asked = props.examine(d, ts, V, now)
    TR = props.team_rates(ts, T + pd.Timedelta(days=1))
    team = {c: {k: dict(home=round(TR[(c, k)]["home"], 3), away=round(TR[(c, k)]["away"], 3),
                        make=[round(float(TR[(c, k)]["make"].get(t, 1)), 3) for t in clubs[c]],
                        let=[round(float(TR[(c, k)]["let"].get(t, 1)), 3) for t in clubs[c]]) for k in TEAM_STATS} for c in ("en.1", "es.1")}
    en = V[V.comp == "en.1"]
    news = dict(weight=lineups.WEIGHT, usual=lineups.USUAL_MISS, typical=lineups.TYPICAL, clubs=lineups.regulars(now, set(clubs["en.1"])))

    led = json.loads(LEDGER.read_text("utf-8")) if LEDGER.exists() else {}
    led = ledger_update(led, fixtures, m, clock, now)
    LEDGER.write_text(json.dumps(led, indent=0, sort_keys=True, ensure_ascii=False), "utf-8")
    done = [v for v in led.values() if "score" in v]
    last = V[V.season == now].sort_values("date").groupby("comp").tail(8)[::-1]
    out = dict(
        updated=clock.strftime("%Y-%m-%dT%H:%MZ"), rho=RHO, season=f"{now}-{str(now + 1)[2:]}",
        data_to={c: str(m.date[(m.comp == c) & (m.season == now)].max().date()) for c in SHOW}, comps=SHOW,
        names={c: display(c) for c in sorted(set(sum(clubs.values(), [])))}, clubs=clubs, pairs=pairs, fixtures=fixtures,
        tables=tables, evaluation=res, asked=asked, people=people, team=team, news=news, market_weight=round(weight, 3),
        params=dict(player={k: v[1:] for k, v in props.PARAMS.items()}, team={k: v[2:] for k, v in props.TEAM_PARAMS.items()},
                    spare=props.SPARE_MINUTES, avg=round(float((en.lh.mean() + en.la.mean()) / 2), 3), order=list(props.COUNTS)),
        facts=club_facts(m, fits, H, clubs, now, today), form=form_list(m, clubs, now), results=results(m, clubs, now),
        recent=[dict(date=str(r.date.date()), comp=r.comp, home=r.home, away=r.away, p=pack(r.lh, r.la, (r.ph, r.pd, r.pa)),
                     score=[int(r.hg), int(r.ag)]) for r in last.itertuples()],
        live=record([(v["p"], *v["score"]) for v in done]), matches=int(len(m)))
    SITE.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    print(f"{len(fixtures)} fixtures, {len(m)} matches, {SITE.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
