"""Compare with the bookmakers: the only benchmark that really matters.

Reads closing odds from football-data.co.uk, turns them into probabilities, and scores them on exactly the same
matches as our final exam. That site has to be reachable from wherever this runs (GitHub Actions or your laptop).
"""
import csv
import io
import json
import sys
import urllib.request

import numpy as np

from .backtest import outcome, probs, score
from .evaluate import OUT, WDL
from .learn import RHO
from .names import club

DIV = {"en.1": "E0", "es.1": "SP1"}


def parse(text, comp, season):
    out = {}
    for r in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        for pre in ("AvgC", "Avg", "B365C", "B365"):
            try:
                q = np.array([1 / float(r[pre + k]) for k in "HDA"])
            except (KeyError, ValueError, TypeError, ZeroDivisionError):
                continue
            out[(comp, season, club(r["HomeTeam"]), club(r["AwayTeam"]))] = q / q.sum()
            break
    return out


def fetch(seasons):
    odds = {}
    for y in seasons:
        for comp, div in DIV.items():
            url = f"https://www.football-data.co.uk/mmz4281/{str(y)[2:]}{str(y + 1)[2:]}/{div}.csv"
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "footcast"}), timeout=60) as r:
                odds |= parse(r.read(10_000_000).decode("latin-1"), comp, y)
    return odds


def compare(V, odds):
    keys = list(zip(V.comp, V.season, V.home, V.away))
    have = np.array([k in odds for k in keys])
    W = V[have]
    y = outcome(W)
    book = np.array([odds[k] for k, ok in zip(keys, have) if ok])
    ours = probs(W, RHO)[WDL].to_numpy()
    return {"n": int(have.sum()), "footcast": score(ours, y), "bookmakers": score(book, y),
            "blend": score((ours + book) / 2, y)}


def add(res, V):
    try:
        res["bookmakers"] = compare(V, fetch(sorted(V.season.unique())))
    except Exception as e:  # the site being down should never stop a deploy
        print(f"No bookmaker comparison: {e}", file=sys.stderr)
        old = json.loads(OUT.read_text()) if OUT.exists() else {}
        if "bookmakers" in old:
            res["bookmakers"] = old["bookmakers"]
    return res
