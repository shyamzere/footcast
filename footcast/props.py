"""Answers to "how likely is it that...": player and team counts such as goals, tackles, corners and cards.

Player counts: a rate per 90 minutes, steadied towards the average for his position, adjusted for the opponent, and
spread over the minutes he has actually been getting. Team counts: what a side makes times what the opponent allows.
Both use a negative binomial, which is a Poisson with fatter tails.
"""
import io
import re

import numpy as np
import pandas as pd
from scipy.stats import nbinom

from .data import OLB, TEAM_STATS, get
from .names import club

POS = {"Forward": "FWD", "Midfielder": "MID", "Defender": "DEF", "Goalkeeper": "GK"}
# stat: label. Goals and assists are handled separately, as shares of the team's expected goals.
COUNTS = {"shots": "shots", "sot": "shots on target", "tackles": "tackles", "fouls": "fouls", "fouled": "times fouled",
          "ints": "interceptions", "yellow": "yellow card", "saves": "saves"}
COLS = {"goals": "goals", "assists": "assists", "xg": "xg", "xa": "xa", "total_shots": "shots", "shots_on_target": "sot",
        "tackles": "tackles", "fouls_committed": "fouls", "was_fouled": "fouled", "interceptions": "ints", "saves": "saves"}
# Tuned on 2025-26 and checked on 2026-27. For each count: how many 90s of average play the rate is mixed with, the
# spread, how much the opponent matters, and how much the team's expected goals in this match matter.
PARAMS = {
    "shots": (6, 15, 0.5, 0.4),
    "sot": (6, 15, 1, 0),
    "tackles": (3, 15, 1, 0),
    "fouls": (6, 100, 1, 0),
    "fouled": (3, 100, 1, 0),
    "ints": (6, 6, 1, 0),
    "yellow": (12, 100, 1, 0),
    "saves": (25, 100, 0.5, -0.4),
}
# Tuned on 2024-25 and checked since. Matches of average play, half-life in days, spread for one team, spread for the total.
TEAM_PARAMS = {
    "corners": (5, 600, 12, 80),
    "fouls": (5, 150, 150, 200),
    "reds": (50, 150, 5, 5),
    "shots": (5, 150, 20, 80),
    "sot": (5, 300, 40, 200),
    "yellows": (12, 150, 150, 20),
}
SPARE_MINUTES = 45  # one imaginary recent match of 45 minutes, so a player coming back into the side is not written off
TEMPER = 0.9
OWN_GOALS = 0.03
HALF_LIFE = 240
RECENT = 6
LEAGUE_HALF_LIFE = 45


def _season_files(y, now):
    s = f"{y}-{y + 1}"
    live = y == now
    if y == 2024:
        return [("en.1", g, f"{OLB}{s}/playermatchstats/GW{g}/playermatchstats.csv", None) for g in range(1, 39)], \
            f"{OLB}{s}/players/players.csv", f"{OLB}{s}/teams/teams.csv", live
    base = f"{OLB}{s}/By Tournament/"
    files = [("en.1", g, f"{base}Premier League/GW{g}/playermatchstats.csv", f"{base}Premier League/GW{g}/player_gameweek_stats.csv")
             for g in range(1, 39)]
    return files, f"{OLB}{s}/players.csv", f"{OLB}{s}/teams.csv", live


def _cards(y, now):
    """Yellow cards come from the fantasy game's own files, keyed by gameweek and player."""
    if y >= now:
        return None
    text = get(f"vaastav/Fantasy-Premier-League/master/data/{y}-{str(y + 1)[2:]}/gws/merged_gw.csv", False)
    if not text:
        return None
    d = pd.read_csv(io.StringIO(text), on_bad_lines="skip", low_memory=False)
    return d.groupby(["round", "element"]).yellow_cards.sum()


def load_players(m, now, seasons=(0, 1)):
    """One row per player per Premier League match: minutes, counts, his team and the opponent."""
    out = []
    pl = m[m.comp == "en.1"]
    dates = {(r.season, r.home, r.away): r.date for r in pl.itertuples()}
    for y in [now - k for k in seasons][::-1]:
        files, pf, tf, live = _season_files(y, now)
        ptext, ttext = get(pf, live), get(tf, live)
        if not (ptext and ttext):
            continue
        P = pd.read_csv(io.StringIO(ptext)).drop_duplicates("player_id").set_index("player_id")
        T = pd.read_csv(io.StringIO(ttext))
        code = dict(zip(T.code, T.name.map(club)))
        cards = _cards(y, now)
        for comp, gw, path, extra in files:
            text = get(path, live)
            if not text or len(text) < 100:
                continue
            d = pd.read_csv(io.StringIO(text), low_memory=False).drop_duplicates(["player_id", "match_id"])
            # 2026-27 files leave zeros blank, and put all tackles under "tackles_won"
            if "tackles" not in d or d.tackles.isna().all():
                d["tackles"] = d.tackles_won
            for c in COLS:
                d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0) if c in d else 0.0
            q = d.match_id.str.extract(r"prem-(.+)-vs-(.+?)(?:-\d{4}-\d\d-\d\d)?$")
            d["home"], d["away"] = q[0].map(club, na_action="ignore"), q[1].map(club, na_action="ignore")
            d = d.dropna(subset=["home"]).rename(columns=COLS | {"minutes_played": "min"})
            d["date"] = [dates.get((y, h, a)) for h, a in zip(d.home, d.away)]
            d["team"] = d.player_id.map(P.team_code).map(code)
            d["code"], d["pos"], d["name"] = (d.player_id.map(P[c]) for c in ("player_code", "position", "web_name"))
            d["pos"] = d.pos.map(POS)
            if cards is not None:
                d["yellow"] = [cards.get((gw, p), 0) for p in d.player_id]
            else:
                e = get(extra, live) if extra else None
                if e and "yellow_cards" in e[:5000]:
                    k = pd.read_csv(io.StringIO(e), low_memory=False).drop_duplicates("id").set_index("id").yellow_cards
                    d["yellow"] = d.player_id.map(k)
                else:
                    d["yellow"] = np.nan
            d["season"] = y
            out.append(d[["date", "season", "code", "name", "pos", "team", "home", "away", "min", "goals", "assists", "xg", "xa", *COUNTS]])
    d = pd.concat(out).dropna(subset=["date", "pos", "code"])
    # a player who has since moved is listed under his new club, so work out the side he was on that day
    d["date"] = pd.to_datetime(d.date)
    num = ["min", "goals", "assists", "xg", "xa", *COUNTS]
    d[num] = d[num].apply(pd.to_numeric, errors="coerce").astype(float)
    side = np.where(d.team == d.home, d.home, np.where(d.team == d.away, d.away, None))
    d["side"] = side
    d["opp"] = np.where(side == d.home, d.away, np.where(side == d.away, d.home, None))
    return d.sort_values("date").reset_index(drop=True)


def nb_tail(mean, k, disp):
    """P(count >= k) for a negative binomial with the given mean and dispersion (variance = mean * (1 + mean / disp))."""
    mean = np.maximum(mean, 1e-9)
    return nbinom.sf(k - 1, disp, disp / (disp + mean))


def opponent_factors(d, asof, k=6.0):
    """How much more or less of each count opponents produce against each club."""
    g = d[(d["min"] > 0) & d.opp.notna()].copy()
    g["w"] = 0.5 ** ((asof - g.date).dt.days / HALF_LIFE)
    out = {}
    for s in COUNTS:
        q = g[g[s].notna() & ((g.pos == "GK") == (s == "saves"))]
        per = q.assign(v=q[s] * q.w).groupby(["opp", "date"]).agg(v=("v", "sum"), w=("w", "first"))
        by = per.groupby("opp").sum()
        avg = by.v.sum() / by.w.sum()
        out[s] = ((by.v + avg * k) / (by.w + k) / avg).to_dict()
    return out


def rates(d, asof, team=None):
    """Per-90 rates and recent minutes for every player, as of a date."""
    h = d[d.date < asof]
    on = h[h["min"] > 0].copy()
    on["w"] = 0.5 ** ((asof - on.date).dt.days / HALF_LIFE)
    on["n90"] = on.w * on["min"] / 90
    last = h.drop_duplicates("code", keep="last").set_index("code")[["name", "pos", "team"]]
    out = last.copy()
    fields = ["xg", "goals", "xa", "assists", *COUNTS]
    tot = {}
    for s in fields:
        ok = on[on[s].notna()]
        v, n = (ok[s] * ok.w).groupby(ok.code).sum(), ok.groupby("code").n90.sum()
        pv, pn = (ok[s] * ok.w).groupby(ok.pos).sum(), ok.groupby("pos").n90.sum()
        prior = out.pos.map(pv / pn).astype(float).fillna(0)
        K = PARAMS[s][0] if s in PARAMS else 6.0
        tot[s] = (v.reindex(out.index).fillna(0) + prior * K) / (n.reindex(out.index).fillna(0) + K)
    for s in fields:
        out[s] = tot[s]
    # minutes in the club's last few league matches, counting the ones he missed as zero
    cur = h[h.season == h.season.max()]
    days = {}
    for t in ("home", "away"):
        for c, g in cur.groupby(t):
            days.setdefault(c, set()).update(g.date)
    pm = cur.set_index(["code", "date"])["min"]
    pm = pm[~pm.index.duplicated()].to_dict()
    out["mins"] = [[float(min(pm.get((c, x), 0), 90)) for x in sorted(days.get(t, ()))[-RECENT:]] for c, t in zip(out.index, out.team)]
    out["recent"] = [np.mean(x) if x else 0.0 for x in out.mins]
    return out


def scoring_shares(r, avail=None):
    """Split each team's expected goals and assists between its players."""
    r = r.copy()
    a = 1.0 if avail is None else avail
    keeper = r.pos == "GK"
    for col, made in (("gshare", 0.75 * r.xg + 0.25 * r.goals), ("ashare", 0.6 * r.xa + 0.4 * r.assists)):
        raw = (made * r.recent / 90 * a).astype(float) ** TEMPER
        raw[keeper & (col == "gshare")] = 0
        r[col] = (raw / raw.groupby(r.team).transform("sum").replace(0, np.nan) * (1 - OWN_GOALS)).fillna(0)
    return r


def team_rates(ts, asof):
    """For each team count: what a club gets and allows at an average ground, and the league's home and away averages."""
    h = ts[ts.date < asof].copy()
    out = {}
    for comp, g in h.groupby("comp"):
        for s in TEAM_STATS:
            k, half_life = TEAM_PARAMS[s][:2]
            g = g.assign(w=0.5 ** ((asof - g.date).dt.days / half_life))
            q = g.dropna(subset=[s + "_h", s + "_a"])
            # refereeing and playing style drift, so the league's average leans on the last couple of months
            lw = 0.5 ** ((asof - q.date).dt.days / LEAGUE_HALF_LIFE)
            ah, aa = (float((q[s + e] * lw).sum() / lw.sum()) for e in ("_h", "_a"))
            rows = pd.concat([pd.DataFrame(dict(us=q.home, them=q.away, v=q[s + "_h"] / ah, w=q.w * ah)),
                              pd.DataFrame(dict(us=q.away, them=q.home, v=q[s + "_a"] / aa, w=q.w * aa))])
            mean = (ah + aa) / 2
            make, let = pd.Series(1.0, rows.us.unique()), pd.Series(1.0, rows.us.unique())
            for _ in range(8):
                e = rows.w * rows.them.map(let)
                make = ((rows.v * rows.w).groupby(rows.us).sum() + k * mean) / (e.groupby(rows.us).sum() + k * mean)
                e = rows.w * rows.us.map(make)
                let = ((rows.v * rows.w).groupby(rows.them).sum() + k * mean) / (e.groupby(rows.them).sum() + k * mean)
            out[(comp, s)] = dict(home=ah, away=aa, make=make.to_dict(), let=let.to_dict())
    return out


def team_mean(R, comp, s, h, a):
    q = R[(comp, s)]
    return (q["home"] * q["make"].get(h, 1) * q["let"].get(a, 1), q["away"] * q["make"].get(a, 1) * q["let"].get(h, 1))


def mix(mins, f):
    """Average a chance over a player's recent minutes, plus one imaginary part-match."""
    x = np.array([*mins, SPARE_MINUTES])
    return float(np.mean(f(x)))


def player_chance(r, stat, n, opp=1.0, lam=1.4, avg=1.4):
    """Chance of n or more, for a player who is available. r is a row from rates()."""
    K, disp, b, g = PARAMS[stat]
    mu = r[stat] * opp ** b * (lam / avg) ** g
    return mix(r["mins"], lambda x: nb_tail(x / 90 * mu, n, disp))


def score_chance(share, recent, mins, lam, n=1):
    """Chance of n or more goals (or assists): his share of the team's expected goals, spread over his minutes."""
    if share <= 0 or recent <= 0:
        return 0.0
    def f(x):
        u = lam * share * x / recent
        return 1 - np.exp(-u) * (1 if n == 1 else 1 + u)
    return mix(mins, f)


ASKED = {"goals": (1,), "assists": (1,), "shots": (1, 2, 3), "sot": (1, 2), "tackles": (1, 2, 3), "fouls": (1, 2),
         "fouled": (1, 2), "ints": (1, 2), "yellow": (1,), "saves": (2, 3, 4)}
TEAM_ASKED = {"corners": (8, 9, 10, 11, 12), "yellows": (3, 4, 5, 6), "sot": (7, 8, 9, 10), "fouls": (20, 22, 24, 26)}


def examine(d, ts, V, season):
    """Ask this season's questions as if before each match, and count how often the answers came true."""
    v = V[(V.comp == "en.1") & (V.season == season)]
    lam = {**{(r.home, r.date): r.lh for r in v.itertuples()}, **{(r.away, r.date): r.la for r in v.itertuples()}}
    avg = np.mean(list(lam.values()))
    per_goal = d.assists.sum() / d.goals.sum()
    q = d[(d.season == season) & d.opp.notna()]
    got = {}
    for wk, g in q.groupby(pd.Grouper(key="date", freq="W-MON", label="left", closed="left")):
        if len(g) == 0 or (q.date < wk).sum() == 0:
            continue
        R, F = scoring_shares(rates(d, wk)), opponent_factors(d, wk)
        rows = R.to_dict("index")
        for r in g.to_dict("records"):
            c, l = rows.get(r["code"]), lam.get((r["side"], r["date"]))
            if not c or not c["mins"] or l is None:
                continue
            for s, ns in ASKED.items():
                if (r["pos"] == "GK") != (s == "saves") or pd.isna(r[s]):
                    continue
                for n in ns:
                    if s in ("goals", "assists"):
                        p = score_chance(c["gshare" if s == "goals" else "ashare"], c["recent"], c["mins"], l * (1 if s == "goals" else per_goal), n)
                    else:
                        p = player_chance(c, s, n, F[s].get(r["opp"], 1.0), l, avg)
                    got.setdefault(s, []).append((p, r[s] >= n))
    for wk, g in ts[ts.season == season].groupby(pd.Grouper(key="date", freq="W-MON", label="left", closed="left")):
        if len(g):
            R = team_rates(ts, wk)
            for r in g.to_dict("records"):
                for s, ns in TEAM_ASKED.items():
                    mean, total = sum(team_mean(R, r["comp"], s, r["home"], r["away"])), r[s + "_h"] + r[s + "_a"]
                    if total == total:
                        got.setdefault("team_" + s, []).extend((float(nb_tail(mean, n, TEAM_PARAMS[s][3])), total >= n) for n in ns)
    out, everything = {}, []
    for s, z in got.items():
        p, h = np.array(z, float).T
        out[s] = dict(n=len(p), said=round(float(p.mean()), 4), happened=round(float(h.mean()), 4))
        everything.append(np.array(z, float))
    p, h = np.vstack(everything).T
    # an answer is "right" if the side it leaned to came true
    sure = np.maximum(p, 1 - p)
    right = np.where(p >= 0.5, h, 1 - h)
    b = np.clip((p * 10).astype(int), 0, 9)
    return dict(by=out, n=len(p), right=round(float(right.mean()), 4), yes75_n=int((p >= 0.75).sum()), yes75=round(float(h[p >= 0.75].mean()), 4),
                sure75_n=int((sure >= 0.75).sum()), sure75=round(float(right[sure >= 0.75].mean()), 4),
                calibration=[dict(said=round(float(p[b == i].mean()), 4), happened=round(float(h[b == i].mean()), 4), n=int((b == i).sum()))
                             for i in range(10) if (b == i).sum() >= 50])
