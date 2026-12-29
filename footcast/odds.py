"""The betting market: who is the favourite, how well the bookmakers do, and what their prices add to our own answer.

football-data.co.uk collects average prices from many bookmakers twice: a few days before the match, and at kick-off.
Only the earlier price exists for a coming match, so that is the one blended in and tested. The kick-off price is used
as the benchmark. The site has to be reachable from wherever this runs; without it, nothing here changes a prediction.
"""
import csv
import io
import json
import sys
import urllib.request
from datetime import date, datetime

import numpy as np
from scipy.optimize import minimize_scalar

from .backtest import outcome, score
from .evaluate import OUT
from .names import club

SITE = "https://www.football-data.co.uk/"
DIV = {"en.1": "E0", "es.1": "SP1"}
EARLY, LATE = ("Avg", "B365"), ("AvgC", "B365C")
SEED = OUT.parent / "odds_seed.json"
MIN_MATCHES = 500  # do not blend until the weight has this many matches behind it


def fair(h, d, a):
    """Decimal odds to chances. Dividing by the total takes out the bookmaker's margin."""
    q = np.array([1 / float(h), 1 / float(d), 1 / float(a)])
    if not (0.95 < q.sum() < 1.4) or q.min() <= 0:
        raise ValueError("not a sensible set of odds")
    return q / q.sum()


def read(text):
    return csv.DictReader(io.StringIO(text.lstrip("\ufeffï»¿")))


def price(row, kinds):
    for k in kinds:
        try:
            return fair(*(row[k + x] for x in "HDA"))
        except (KeyError, ValueError, TypeError, ZeroDivisionError):
            continue
    return None


def parse(text, comp, season, kinds=LATE):
    out = {}
    for r in read(text):
        q = price(r, kinds)
        if q is not None and r.get("HomeTeam") and r.get("AwayTeam"):
            out[(comp, season, club(r["HomeTeam"]), club(r["AwayTeam"]))] = q
    return out


def download(path):
    with urllib.request.urlopen(urllib.request.Request(SITE + path, headers={"User-Agent": "footcast"}), timeout=60) as r:
        return r.read(10_000_000).decode("latin-1")


def history(seasons):
    early, late = {}, {}
    for y in seasons:
        for comp, div in DIV.items():
            text = download(f"mmz4281/{str(y)[2:]}{str(y + 1)[2:]}/{div}.csv")
            early |= parse(text, comp, y, EARLY)
            late |= parse(text, comp, y, LATE)
    return early, late


def coming(text, today):
    """Prices for matches not yet played: {(comp, home, away): [chances, date, source]}."""
    names, out = {v: k for k, v in DIV.items()}, {}
    for r in read(text):
        q = price(r, EARLY)
        try:
            day = datetime.strptime(r["Date"], "%d/%m/%Y").date()
        except (KeyError, ValueError, TypeError):
            continue
        if q is not None and r.get("Div") in names and day >= today:
            out[(names[r["Div"]], club(r["HomeTeam"]), club(r["AwayTeam"]))] = [q, day.isoformat(), "football-data.co.uk"]
    return out


def blend(p, q, w):
    """Weighted geometric average of our chances and the market's, which is how independent opinions combine best."""
    z = np.exp((1 - w) * np.log(p) + w * np.log(q))
    return z / z.sum(axis=-1, keepdims=True)


def best_weight(p, q, y):
    i = np.arange(len(y))
    return float(minimize_scalar(lambda w: -np.log(blend(p, q, w)[i, y]).mean(), bounds=(0, 1), method="bounded").x)


def lined_up(V, odds):
    keys = list(zip(V.comp, V.season, V.home, V.away))
    have = np.array([k in odds for k in keys])
    return V[have], np.array([odds[k] for k, ok in zip(keys, have) if ok])


def compare(V, early, late):
    """Score us, the market, and the blend on the same matches. The blend's weight comes from earlier seasons only."""
    W, q = lined_up(V, early)
    p, y, S = W[["ph", "pd", "pa"]].to_numpy(), outcome(W), W.season.to_numpy()
    mixed, use = np.zeros_like(p), np.zeros(len(y), bool)
    for s in np.unique(S):
        past = S < s
        if past.sum() >= MIN_MATCHES:
            mixed[S == s], use[S == s] = blend(p[S == s], q[S == s], best_weight(p[past], q[past], y[past])), True
    out = dict(n=len(y), footcast=score(p, y), bookmakers=score(q, y), weight=round(best_weight(p, q, y), 3))
    if use.any():
        out["tested"] = dict(n=int(use.sum()), blend=score(mixed[use], y[use]), footcast=score(p[use], y[use]), bookmakers=score(q[use], y[use]))
    C, k = lined_up(V, late)
    if len(C):
        out["kickoff"] = score(k, outcome(C)) | dict(n=len(C))
    # does a big move in the price say something the earlier price did not?
    both = [(early[z], late[z], o) for z, o in zip(zip(V.comp, V.season, V.home, V.away), outcome(V)) if z in early and z in late]
    if both:
        e, l, o = (np.array(x) for x in zip(*both))
        move = l - e
        big = np.abs(move).max(1) >= 0.06
        side = move.argmax(1)
        if big.sum() >= 30:
            out["moves"] = dict(n=int(big.sum()), won=float((side == o)[big].mean()), early=float(e[big, side[big]].mean()), late=float(l[big, side[big]].mean()))
    return out


def add(res, V):
    """Put the comparison into the evaluation. Any failure leaves the site working without it."""
    try:
        res["bookmakers"] = compare(V, *history(sorted(V.season.unique())))
    except Exception as e:
        print(f"No bookmaker comparison: {e}", file=sys.stderr)
    return res


def market(today: date):
    """Prices for coming matches. A hand-collected seed fills in until the live file can be read."""
    out = {}
    if SEED.exists():
        for r in json.loads(SEED.read_text("utf-8")):
            if r["date"] >= today.isoformat():
                out[(r["comp"], club(r["home"]), club(r["away"]))] = [fair(*r["odds"]), r["date"], r["source"]]
    try:
        out |= coming(download("fixtures.csv"), today)
    except Exception as e:
        print(f"No live odds: {e}", file=sys.stderr)
    return out
