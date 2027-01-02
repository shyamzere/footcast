"""The UFC page: coming cards, predictions for every fight, and how often they have been right.

python -m footcast.fights   writes site/ufc.json. Fight cards come from ESPN's public feed, which only GitHub can reach;
if it doesn't answer, the last known cards are used.
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import ufc
from .feed import fetch as _fetch


def fetch(path):
    return _fetch(path, "https://site.api.espn.com/apis/site/v2/sports/")


ROOT = Path(__file__).resolve().parent.parent
OUT, CARDS, LEDGER = ROOT / "site" / "ufc.json", ROOT / "data" / "ufc_cards.json", ROOT / "data" / "ufc_ledger.json"
MMA = "mma/ufc/scoreboard"
EXAM = 2025  # fights from here on played no part in choosing the model
AHEAD = timedelta(days=45)
SIZES = {"strawweight": 115, "flyweight": 125, "bantamweight": 135, "featherweight": 145, "lightweight": 155, "welterweight": 170, "middleweight": 185, "light heavyweight": 205, "heavyweight": 265}


def text(s, n=70):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def read_event(e):
    """One event from the feed, or None if it isn't a card we can use."""
    bouts = []
    for c in e.get("competitions") or []:
        kind = text((c.get("type") or {}).get("abbreviation"))
        two = sorted(c.get("competitors") or [], key=lambda z: z.get("order") or 9)
        names = [text((z.get("athlete") or {}).get("displayName")) for z in two]
        if len(names) != 2 or not all(names) or any(re.fullmatch(r"(tba|tbd|opponent)\b.*", n, re.I) for n in names):
            continue
        if "CANCEL" in str(((c.get("status") or {}).get("type") or {}).get("name")).upper():
            continue
        women = bool(re.match(r"W(omen'?s)?\s", kind))
        size = SIZES.get(re.sub(r"^W(omen'?s)?\s+", "", kind).lower().strip())
        bouts.append(dict(id=str(int(c["id"])), a=names[0], b=names[1], size=size, women=women, kind=("Women's " if women else "") + re.sub(r"^W(omen'?s)?\s+", "", kind),
                          rounds=5 if ((c.get("format") or {}).get("regulation") or {}).get("periods") == 5 else 3))
    if not bouts:
        return None
    v = ((e.get("venues") or [{}])[0].get("address") or {})
    return dict(id=str(int(e["id"])), name=text(e.get("name"), 90), start=text(e.get("date"), 17)[:16], place=", ".join(x for x in (text(v.get("city")), text(v.get("country"))) if x), bouts=bouts)


def cards(now, get=fetch):
    """Every card in the next few weeks, newest information first, main event at the top."""
    known = {e["id"]: e for e in json.loads(CARDS.read_text("utf-8"))} if CARDS.exists() else {}
    try:
        cal = get(MMA)["leagues"][0]["calendar"]
        days = {(datetime.fromisoformat(c["startDate"].replace("Z", "+00:00")) - timedelta(hours=8)).date() for c in cal}
        for d in sorted(x for x in days if now.date() - timedelta(days=2) <= x <= (now + AHEAD).date()):
            for e in get(f"{MMA}?dates={d:%Y%m%d}").get("events") or []:
                try:
                    card = read_event(e)
                except (KeyError, TypeError, ValueError, AttributeError) as err:
                    print(f"Skipped a UFC card: {err!r}", file=sys.stderr)
                    continue
                if card:
                    known[card["id"]] = card
    except (OSError, KeyError, IndexError, TypeError, ValueError) as err:
        print(f"UFC cards not refreshed: {err!r}", file=sys.stderr)
    keep = sorted((e for e in known.values() if e["start"] >= f"{now - timedelta(days=3):%Y-%m-%dT%H:%M}"), key=lambda e: e["start"])
    CARDS.write_text(json.dumps(keep, ensure_ascii=False, indent=1), "utf-8")
    return keep


class Names:
    """Finds a fighter from the feed in the fight records, allowing for small differences in spelling and name order."""

    def __init__(self, who, known):
        self.who, self.known = who, set(known)
        self.sets, self.last = {}, {}
        for k in self.known:
            self.sets.setdefault(frozenset(k.split()), []).append(k)
            self.last.setdefault(k.split()[-1] if k else "", []).append(k)

    def find(self, name, size):
        k = ufc.key(name)
        twins = [x for x in self.known if x == k or re.fullmatch(re.escape(k) + r" \d+", x)]
        if len(twins) > 1 and size:
            return min(twins, key=lambda x: abs((self.who.get(x, {}).get("weight") or 999) - size))
        if twins:
            return twins[0]
        same = self.sets.get(frozenset(k.split()), [])
        near = [x for x in self.last.get(k.split()[-1] if k else "", []) if x[:3] == k[:3] and abs((self.who.get(x, {}).get("weight") or 999) - (size or 999)) <= 25]
        return same[0] if len(same) == 1 else near[0] if len(near) == 1 else None


def exam(X):
    """Each year predicted by a model that only saw the years before it."""
    out = []
    for y in range(EXAM, X.date.max().year + 1):
        V = X[(X.date.dt.year == y) & X.won.notna()].copy()
        if not len(V):
            continue
        M = ufc.Model().fit(X[X.date < f"{y}-01-01"])
        V["p"] = M.chance(V)
        E = M.ending(V)
        V[["ko", "sub", "dec"]] = E[:, :3] + E[:, 3:]
        out.append(V)
    return pd.concat(out)


def marks(V):
    hit, sure = (V.p > 0.5) == (V.won == 1), np.maximum(V.p, 1 - V.p)
    z = V[V.how.notna()]
    long = (z.dec > 0.5) == (z.how == "dec")
    told = z[["ko", "sub", "dec"]].to_numpy().argmax(1) == z.how.map(ufc.METHODS.index)
    new = (V.a_fights == 0) | (V.b_fights == 0)
    grid = [dict(over=t, n=int((sure >= t).sum()), hit=float(hit[sure >= t].mean())) for t in (0.5, 0.6, 0.7, 0.75)]
    bins = [(0.5, 0.55), (0.55, 0.6), (0.6, 0.65), (0.65, 0.7), (0.7, 0.75), (0.75, 1.01)]
    cal = [dict(said=float(sure[k].mean()), happened=float(hit[k].mean()), n=int(k.sum())) for a, b in bins if (k := (sure >= a) & (sure < b)).sum() >= 20]
    return dict(n=len(V), hit=float(hit.mean()), logloss=float(-np.log(np.where(V.won == 1, V.p, 1 - V.p)).mean()), since=str(V.date.min().date()), to=str(V.date.max().date()),
                distance=float(long.mean()), method=float(told.mean()), common=float(z.how.value_counts(normalize=True).max()), debut=float(hit[new].mean()), debut_n=int(new.sum()), tiers=grid, calibration=cal)


def settle(ledger, F):
    """Fill in who won, once the fight is in the records."""
    done = {}
    for f in F[F.date >= F.date.max() - pd.Timedelta(days=400)].itertuples():
        done.setdefault(frozenset((f.a, f.b)), []).append(f)
    for r in ledger.values():
        if "won" not in r:
            for f in done.get(frozenset((r["a"], r["b"])), []):
                if abs((f.date - pd.Timestamp(r["date"])).days) <= 2:
                    r["won"] = None if f.won != f.won else int((f.won == 1) == (f.a == r["a"]))
    good = [r for r in ledger.values() if r.get("won") is not None]
    return dict(n=len(good), hit=sum((r["p"] > 0.5) == (r["won"] == 1) for r in good)) if good else None


def main(now=None, get=fetch):
    now = now or datetime.now(timezone.utc)
    F, who = ufc.load()
    X, R = ufc.rows(F, who)
    M = ufc.Model().fit(X)
    N = Names(who, R.f)
    num = lambda d: [None if v != v else round(float(v), 4) for v in (d[k] for k in ufc.FACTS)]
    label = lambda k, n=None: who[k]["name"] if k in who else n
    events, ledger = [], json.loads(LEDGER.read_text("utf-8")) if LEDGER.exists() else {}
    for e in cards(now, get):
        day, rows = pd.Timestamp(e["start"][:10]), []
        for b in e["bouts"]:
            a, z = (N.find(b[s], b["size"]) or ufc.key(b[s]) for s in "ab")
            fa, fb = R.describe(a, day), R.describe(z, day)
            x = pd.DataFrame([{f"a_{k}": v for k, v in fa.items()} | {f"b_{k}": v for k, v in fb.items()} | dict(size=b["size"] or np.nan, women=b["women"], five=b["rounds"] == 5)])
            p, end = float(M.chance(x)[0]), M.ending(x)[0]
            rows.append(dict(id=b["id"], a=b["a"], b=b["b"], kind=b["kind"], size=b["size"], women=b["women"], rounds=b["rounds"], p=round(p, 4), end=[round(float(v), 4) for v in end],
                             fa=num(fa), fb=num(fb), ra=[R.f[a]["w"], R.f[a]["n"]], rb=[R.f[z]["w"], R.f[z]["n"]]))
            if e["start"] > f"{now:%Y-%m-%dT%H:%M}":
                ledger[b["id"]] = dict(date=e["start"][:10], a=a, b=z, p=round(p, 4), made=f"{now:%Y-%m-%dT%H:%MZ}")
        events.append(dict(id=e["id"], name=e["name"], start=e["start"], place=e["place"], bouts=rows[::-1]))  # the feed lists the main event last
    V = exam(X)
    live = settle(ledger, F)
    LEDGER.write_text(json.dumps(ledger, ensure_ascii=False, indent=0, sort_keys=True), "utf-8")
    today = pd.Timestamp(now.date())
    people = {}
    for k, r in R.f.items():
        if r["n"] and r["last"] is not None and (today - r["last"]).days < 1000 and k in who:
            w = who[k]["weight"]
            people[k] = [label(k), num(R.describe(k, today)), None if w != w else int(w), [r["w"], r["n"]]]
    ladies = set(F[F.women].a) | set(F[F.women].b)
    recent = [dict(date=str(r.date.date()), a=label(r.a, r.a), b=label(r.b, r.b), p=round(float(r.p), 4), won=int(r.won), how=r.how) for r in V.iloc[::-1].head(40).itertuples()]
    site = dict(updated=f"{now:%Y-%m-%dT%H:%MZ}", data_to=str(F.date.max().date()), fights=len(F), facts=ufc.FACTS, sums=M.numbers(), events=events, people=people,
                women=sorted(k for k in people if k in ladies), test=marks(V), live=live, recent=recent)
    OUT.write_text(json.dumps(site, ensure_ascii=False, separators=(",", ":"), allow_nan=False), "utf-8")
    print(f"UFC: {len(events)} cards, {sum(len(e['bouts']) for e in events)} fights, {len(people)} fighters, {site['test']['hit']:.1%} right on {site['test']['n']}, {OUT.stat().st_size // 1024} KB")
    return site


if __name__ == "__main__":
    main()
