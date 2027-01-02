"""UFC fights: who wins, how, and whether it goes the distance.

Every fighter's record is rebuilt fight by fight from the official statistics, so a prediction only ever uses what was
known before that fight. Each fight is described by the gap between the two fighters, and every model is asked twice,
once from each corner, so it can't care who is listed first.
"""
import io
import re
import unicodedata

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .data import get

SRC = "Greco1899/scrape_ufc_stats/main/ufc_{}.csv"
START = "2010-01-01"  # learn from here; earlier fights only build up the records
METHODS = ["ko", "sub", "dec"]


def key(name):
    """One spelling per name, whatever the accents, hyphens or suffixes."""
    s = unicodedata.normalize("NFKD", str(name).replace("ł", "l").replace("Ł", "L").replace("ø", "o")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]+", " ", s.replace("'", "").replace(".", "")).strip()


def table(name, live=True):
    d = pd.read_csv(io.StringIO(get(SRC.format(name), live)), dtype=str, keep_default_na=False)
    d.columns = [c.strip() for c in d.columns]
    return d.apply(lambda c: c.str.strip())


def of(s):
    """'7 of 13' -> (7, 13)"""
    m = re.match(r"(\d+) of (\d+)", s)
    return (int(m[1]), int(m[2])) if m else (0, 0)


def clock(s):
    m = re.match(r"(\d+):(\d\d)$", s)
    return int(m[1]) * 60 + int(m[2]) if m else 0


def inches(s):
    m = re.match(r"(\d+)'\s*(\d+)?", s)
    return int(m[1]) * 12 + int(m[2] or 0) if m else np.nan


def load():
    """(fights in date order, {fighter: height, reach, stance, born, weight})"""
    ev = table("event_details").drop_duplicates("EVENT").set_index("EVENT").DATE
    st = table("fight_stats")
    agg = {}
    for r in st.itertuples(index=False):
        a = agg.setdefault((r.EVENT, r.BOUT, key(r.FIGHTER)), np.zeros(9))
        sig, td = of(r[5]), of(r.TD)
        num = lambda x: float(x) if re.match(r"^\d+(\.\d+)?$", x) else 0.0
        a += [num(r.KD), sig[0], sig[1], td[0], td[1], num(r[11]), clock(r.CTRL), of(r.HEAD)[0], of(r.GROUND)[0]]
    who, twins = {}, set()
    for r in table("fighter_tott").itertuples(index=False):
        k, w = key(r.FIGHTER), float(re.match(r"\d+", r.WEIGHT)[0]) if re.match(r"\d+", r.WEIGHT) else np.nan
        reach = float(r.REACH.strip('"')) if re.match(r'^\d+(\.\d+)?"$', r.REACH) else np.nan
        row = dict(name=r.FIGHTER, height=inches(r.HEIGHT), reach=reach, stance=r.STANCE, born=pd.to_datetime(r.DOB, format="%b %d, %Y", errors="coerce"), weight=w)
        if k in who:
            twins.add(k)
            who[f"{k} {int(w) if w == w else 0}"] = row
        else:
            who[k] = row
    lbs = {"straw": 115, "fly": 125, "bantam": 135, "feather": 145, "light heavy": 205, "light": 155, "welter": 170, "middle": 185, "heavy": 265}
    F = []
    for r in table("fight_results").itertuples(index=False):
        a, b = (x.strip() for x in r.BOUT.split(" vs. ", 1))
        cls = r.WEIGHTCLASS.lower()
        size = next((v for k, v in sorted(lbs.items(), key=lambda z: -len(z[0])) if k + "weight" in cls.replace(" ", "") or k + "weight" in cls), np.nan)
        ks = []
        for n in (a, b):
            k = key(n)
            if k in twins and size == size:  # two fighters, one name: take the one who fights at this weight
                k = min([x for x in who if x == k or re.match(re.escape(k) + r" \d+$", x)], key=lambda x: abs((who[x]["weight"] if who[x]["weight"] == who[x]["weight"] else 999) - size))
            ks.append(k)
        fm = r[7]  # TIME FORMAT
        rounds = [int(x) for x in re.findall(r"\d+", fm[fm.find("("):])] if "(" in fm else []
        rnd = int(r.ROUND) if r.ROUND.isdigit() else 1
        m = r.METHOD.lower()
        F.append(dict(date=ev.get(r.EVENT), event=r.EVENT, a=ks[0], b=ks[1], size=size, women="women" in cls, title="title" in cls, five=len(rounds) == 5,
                      modern=rounds in ([5] * 3, [5] * 5), won={"W/L": 1, "L/W": 0}.get(r.OUTCOME, np.nan),
                      how="ko" if "ko" in m else "sub" if "sub" in m else "dec" if "decision" in m else None,
                      secs=sum(rounds[:rnd - 1]) * 60 + clock(r.TIME), sa=agg.get((r.EVENT, r.BOUT, key(a))), sb=agg.get((r.EVENT, r.BOUT, key(b)))))
    F = pd.DataFrame(F)
    F["date"] = pd.to_datetime(F.date, format="%B %d, %Y", errors="coerce")
    return F.dropna(subset=["date"]).iloc[::-1].sort_values("date", kind="stable").reset_index(drop=True), who


FACTS = ["elo", "age", "reach", "height", "fights", "wins", "streak", "ko_loss", "layoff", "land", "absorb", "acc", "td", "td_def", "sub", "ctrl", "kd", "koed", "finish", "opp", "form", "southpaw"]


class Records:
    """What is known about every fighter so far."""

    def __init__(self, who):
        self.who, self.f = who, {}

    def one(self, k):
        return self.f.setdefault(k, dict(elo=1500.0, n=0, w=0, streak=0, last=None, ko=0, koed=0, fin=0, mins=0.0, opp=0.0, form=0.0,
                                         mine=np.zeros(9), his=np.zeros(9), lastko=None))

    def describe(self, k, day):
        r, p = self.one(k), self.who.get(k, {})
        born, mins = p.get("born"), r["mins"]
        rate = lambda x, prior, w=15.0: (x + prior * w) / (mins + w)  # pulled to the average until there is enough fight time
        M, H = r["mine"], r["his"]
        return dict(elo=r["elo"] / 100, age=(day - born).days / 365.25 if born is not None and born == born else np.nan,
                    reach=p.get("reach", np.nan), height=p.get("height", np.nan), fights=min(r["n"], 20), wins=(r["w"] + 1) / (r["n"] + 2), streak=np.clip(r["streak"], -4, 6),
                    ko_loss=float(r["lastko"] is not None and (day - r["lastko"]).days < 400), layoff=min((day - r["last"]).days, 900) / 365 if r["last"] is not None else 0.6,
                    land=rate(M[1], 3.5), absorb=rate(H[1], 3.5), acc=(M[1] + 22) / (M[2] + 50), td=rate(M[3], 0.1) * 15, td_def=1 - (H[3] + 2) / (H[4] + 5.5),
                    sub=rate(M[5], 0.035) * 15, ctrl=rate(M[6] - H[6], 0) / 60, kd=rate(M[0], 0.03) * 15, koed=rate(H[0], 0.03) * 15, finish=(r["fin"] + 1) / (r["n"] + 2),
                    opp=r["opp"] / 100, form=r["form"], southpaw=float(p.get("stance") == "Southpaw"))

    def add(self, f):
        A, B = self.one(f.a), self.one(f.b)
        ea, eb = A["elo"], B["elo"]
        if f.won == f.won:
            exp = 1 / (1 + 10 ** ((eb - ea) / 400))
            for r, won, e, other in ((A, f.won, exp, eb), (B, 1 - f.won, 1 - exp, ea)):
                k = (60 if r["n"] < 4 else 40) * (1.25 if f.how in ("ko", "sub") else 1)
                r["elo"] += k * (won - e)
                r["form"] = 0.7 * r["form"] + 0.3 * (won - e)
                r["w"] += int(won)
                r["streak"] = max(r["streak"], 0) + 1 if won else min(r["streak"], 0) - 1
                r["fin"] += int(won and f.how != "dec")
                if not won and f.how == "ko":
                    r["lastko"] = f.date
        for r, other, mine, his in ((A, eb, f.sa, f.sb), (B, ea, f.sb, f.sa)):
            r["opp"] += (other - 1500 - r["opp"]) / (r["n"] + 1)
            r["n"] += 1
            r["last"] = f.date
            if mine is not None and his is not None:
                # older fights slowly fade
                r["mine"], r["his"], r["mins"] = r["mine"] * 0.9 + mine, r["his"] * 0.9 + his, r["mins"] * 0.9 + f.secs / 60


def rows(F, who, start=START):
    """One row per fight with both fighters as they stood that morning."""
    R, out, ix = Records(who), [], []
    for day, g in F.groupby("date", sort=True):
        if day >= pd.Timestamp(start):
            for f in g.itertuples():
                a, b = R.describe(f.a, day), R.describe(f.b, day)
                out.append({f"{s}_{k}": v for s, d in (("a", a), ("b", b)) for k, v in d.items()})
                ix.append(f.Index)
        for f in g.itertuples():
            R.add(f)
    return pd.DataFrame(out, index=ix).join(F[["date", "event", "a", "b", "size", "women", "title", "five", "modern", "won", "how", "secs"]]), R


EXTRAS = ["debut", "old"]
WIN = FACTS + EXTRAS
OWN = ["kd", "finish", "sub", "td", "ctrl", "land"]  # the winner's tools
HIS = ["koed", "absorb", "td_def", "ctrl", "age", "ko_loss"]  # the loser's weak spots
END = [f"own_{k}" for k in OWN] + [f"his_{k}" for k in HIS] + ["size", "women", "five"]


def gaps(X):
    """The fight as the first fighter sees it: every number is his minus his opponent's. An unknown reach or age means no known gap."""
    d = {k: X[f"a_{k}"].astype(float) - X[f"b_{k}"].astype(float) for k in FACTS}
    old = lambda s: (X[f"{s}_age"].astype(float) - 34).clip(lower=0)
    d["debut"] = (X.a_fights == 0).astype(float) - (X.b_fights == 0).astype(float)
    d["old"] = old("a") - old("b")
    return pd.DataFrame(d)[WIN].fillna(0.0)


def finish(X, s):
    """If fighter s wins, what decides how: his weapons, the other's weak spots, the weight and the number of rounds."""
    t = "b" if s == "a" else "a"
    d = {f"own_{k}": X[f"{s}_{k}"] for k in OWN} | {f"his_{k}": X[f"{t}_{k}"] for k in HIS}
    d |= {"size": X["size"], "women": X.women, "five": X.five}
    return pd.DataFrame(d)[END].astype(float).fillna({"size": 165.0, "his_age": 31.0}).fillna(0.0)


class Model:
    """Two plain regressions. They beat boosted and random trees on 2021 to 2024, and the page can do the same sums."""

    def fit(self, X):
        X = X[X.modern.astype(bool) & X.won.notna()]
        w = 0.5 ** ((X.date.max() - X.date).dt.days.to_numpy() / 2500)
        G = gaps(X)
        # no intercept: swapping the corners must give exactly the opposite answer
        self.spread = np.sqrt((G ** 2).mean()).replace(0, 1)
        self.win = LogisticRegression(C=0.02, max_iter=3000, fit_intercept=False)
        self.win.fit(np.r_[G / self.spread, -G / self.spread], np.r_[X.won, 1 - X.won].astype(int), sample_weight=np.r_[w, w])
        e = X[X.how.notna()]
        S = finish(e, "a").where(e.won == 1, finish(e, "b"))
        self.end = make_pipeline(StandardScaler(), LogisticRegression(C=0.05, max_iter=3000))
        self.end.fit(S, e.how.map(METHODS.index).astype(int), logisticregression__sample_weight=w[X.how.notna().to_numpy()])
        return self

    def chance(self, X):
        """Chance the first fighter wins."""
        return self.win.predict_proba((gaps(X) / self.spread).to_numpy())[:, 1]

    def ending(self, X):
        """Chances of (a by knockout, submission, decision, then the same for b). They add up to 1."""
        p = self.chance(X)[:, None]
        return np.hstack([p * self.end.predict_proba(finish(X, "a")), (1 - p) * self.end.predict_proba(finish(X, "b"))])

    def numbers(self):
        """Everything the page needs to do the same sums."""
        sc, lr = self.end[0], self.end[1]
        co = lr.coef_ / sc.scale_
        r = lambda v: [round(float(x), 6) for x in v]
        return dict(win=dict(zip(WIN, r(self.win.coef_[0] / self.spread.to_numpy()))), end=dict(names=END, weights=[r(c) for c in co], start=r(lr.intercept_ - co @ sc.mean_)))
