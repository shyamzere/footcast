"""Download and join every data source into one table of matches.

Sources (all public, no keys needed):
  * openfootball            results and fixtures, nine leagues plus the Champions League
  * datasets/football-datasets   shots and shots on target for the big five leagues, updated daily
  * xgmind                  expected goals for the big five and the Champions League, a month behind
  * vaastav + olbauday FPL  Premier League expected goals, player data, this season's Champions League
"""
import csv
import io
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .names import club

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
GH = "https://raw.githubusercontent.com/"
MAX_BYTES = 30_000_000
LEAGUES = ["en.1", "en.2", "es.1", "es.2", "de.1", "it.1", "fr.1", "nl.1", "pt.1"]
SHOTS = {"en.1": "premier-league", "es.1": "la-liga", "de.1": "bundesliga", "it.1": "serie-a", "fr.1": "ligue-1"}
FIRST = 2018
FIRST_SHOTS = 2004  # the big five go back further, which gives the learning layer more to learn from


def current_season(today=None) -> int:
    today = today or date.today()
    return today.year if today.month >= 7 else today.year - 1


def label(y):
    return f"{y}-{str(y + 1)[2:]}"


def get(path: str, live: bool) -> str | None:
    """Fetch a file from GitHub, cached on disk. `live` files are refreshed after six hours."""
    f = RAW / re.sub(r"[^A-Za-z0-9._-]", "_", path)
    if f.exists() and (not live or time.time() - f.stat().st_mtime < 6 * 3600):
        return f.read_text("utf-8") or None
    RAW.mkdir(parents=True, exist_ok=True)
    try:
        for wait in (5, 20, 60, None):
            try:
                with urllib.request.urlopen(GH + urllib.request.quote(path), timeout=60) as r:
                    body = r.read(MAX_BYTES + 1)
                break
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503) or wait is None:
                    raise
                time.sleep(wait)
        if len(body) > MAX_BYTES:
            raise ValueError(f"{path} is larger than expected")
        text = body.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        text = ""
    f.write_text(text, "utf-8")
    return text or None


def _openfootball(rows, fixtures, now):
    for y in range(FIRST, now + 1):
        for lg in LEAGUES:
            text = get(f"openfootball/football.json/master/{label(y)}/{lg}.json", y == now)
            for m in json.loads(text)["matches"] if text else []:
                h, a, sc = club(m["team1"]), club(m["team2"]), m.get("score") or {}
                ft = sc.get("ft") if isinstance(sc, dict) else sc
                if ft:
                    rows.append((m["date"], lg, y, h, a, ft[0], ft[1]))
                if y == now:
                    fixtures.append((m["date"], m.get("time"), lg, h, a))


CL_LINE = re.compile(r"^\s+(?:\d\d:\d\d)?\s*(.+? \([A-Z]{3}\))\s+v\s+(.+? \([A-Z]{3}\))\s+(\d.*)$")


def parse_cl(text: str, y: int):
    """Champions League text files. Extra time is ignored: we want the score after 90 minutes."""
    day = None
    for line in text.splitlines():
        d = re.match(r"^\s+(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) ([A-Z][a-z]{2}) (\d+)", line)
        if d:
            month = datetime.strptime(d[1], "%b").month
            day = date(y if month >= 7 else y + 1, month, int(d[2])).isoformat()
            continue
        m = CL_LINE.match(line)
        if not (m and day):
            continue
        res = m[3]
        if "a.e.t" in res:
            s = re.search(r"\((\d+)-(\d+)", res)
        else:
            s = re.search(r"(\d+)-(\d+)", re.sub(r"\d+-\d+ pen\.", "", res))
        if s:
            yield day, club(m[1]), club(m[2]), int(s[1]), int(s[2])


def _champions(rows, now):
    for y in range(FIRST, now + 1):
        if y < 2020:
            text = get(f"openfootball/football.json/master/{label(y)}/uefa.cl.json", False)
            for m in json.loads(text)["matches"]:
                ft = m["score"].get("ft")
                if ft:
                    rows.append((m["date"], "cl", y, club(m["team1"]), club(m["team2"]), ft[0], ft[1]))
        else:
            text = get(f"openfootball/champions-league/master/{label(y)}/cl.txt", y == now)
            for d, h, a, x, z in parse_cl(text or "", y):
                rows.append((d, "cl", y, h, a, x, z))


def _shots(now):
    out = []
    for y in range(FIRST_SHOTS, now + 1):
        for lg, slug in SHOTS.items():
            text = get(f"datasets/football-datasets/main/datasets/{slug}/season-{str(y)[2:]}{str(y + 1)[2:]}.csv", y == now)
            if not text:
                continue
            for r in csv.DictReader(io.StringIO(text)):
                if not r.get("FTHG"):
                    continue
                num = [float(r[k]) if r.get(k) else np.nan for k in ("HS", "AS", "HST", "AST", "HC", "AC")]
                out.append((r["Date"], lg, y, club(r["HomeTeam"]), club(r["AwayTeam"]),
                            int(float(r["FTHG"])), int(float(r["FTAG"])), *num))
    return pd.DataFrame(out, columns=["date", "comp", "season", "home", "away", "hg", "ag", "hs", "as_", "hst", "ast", "hc", "ac"])


OLB = "olbauday/FPL-Core-Insights/main/data/"


def _core(now):
    """This season's Premier League and Champions League match files, including real xG and kick-off times."""
    s = f"{now}-{now + 1}"
    text = get(f"{OLB}{s}/teams.csv", True)
    if not text:
        return pd.DataFrame()
    code = {int(r["code"]): club(r["name"]) for r in csv.DictReader(io.StringIO(text))}
    frames = []
    for gw in range(0, 39):
        for comp, folder in (("en.1", "Premier League"), ("cl", "Champions League")):
            for kind in ("matches", "fixtures"):
                t = get(f"{OLB}{s}/By Tournament/{folder}/GW{gw}/{kind}.csv", True)
                if not t:
                    continue
                d = pd.read_csv(io.StringIO(t))
                if not len(d):
                    continue
                for r in d.itertuples():
                    slug = re.search(r"league-(.+)-vs-(.+?)(?:-\d{4}-\d\d-\d\d)?$", str(r.match_id))
                    h = code.get(int(r.home_team)) if pd.notna(r.home_team) else (slug and club(slug[1]))
                    a = code.get(int(r.away_team)) if pd.notna(r.away_team) else (slug and club(slug[2]))
                    if not h or not a or pd.isna(r.kickoff_time):
                        continue
                    done = str(r.finished).lower() == "true" and pd.notna(r.home_score)
                    frames.append(dict(comp=comp, season=now, home=h, away=a, kickoff=str(r.kickoff_time)[:16], done=done,
                                       hg=r.home_score, ag=r.away_score,
                                       hxg=getattr(r, "home_expected_goals_xg", np.nan),
                                       axg=getattr(r, "away_expected_goals_xg", np.nan)))
    d = pd.DataFrame(frames)
    if len(d):
        d = d.sort_values(["done", "hxg"], na_position="first").drop_duplicates(["comp", "home", "away"], keep="last")
    return d


def _fpl_xg(now):
    """Team xG in past Premier League seasons: the sum of every player's xG in that fixture."""
    out = []
    for y in range(2022, now):
        text = get(f"vaastav/Fantasy-Premier-League/master/data/{label(y)}/gws/merged_gw.csv", False)
        if not text:
            continue
        d = pd.read_csv(io.StringIO(text), on_bad_lines="skip", low_memory=False)
        d["was_home"] = d.was_home.astype(str).str.lower() == "true"
        g = d.groupby(["fixture", "was_home"]).agg(team=("team", lambda s: s.mode()[0]), xg=("expected_goals", "sum"))
        g = g.unstack()
        for r in g.itertuples(index=False):
            away, home, ax, hx = r
            if isinstance(home, str) and isinstance(away, str) and (ax or hx):
                out.append(("en.1", y, club(home), club(away), hx, ax))
    return pd.DataFrame(out, columns=["comp", "season", "home", "away", "hxg", "axg"])


OPEN_XG = {("England", "Premier League"): "en.1", ("Spain", "La Liga"): "es.1", ("Germany", "Bundesliga"): "de.1", ("Italy", "Serie A"): "it.1",
           ("France", "Ligue 1"): "fr.1", ("World", "UEFA Champions League"): "cl"}


def _open_xg():
    """Expected goals for the big five leagues and the Champions League since 2022. Free to use (CC BY 4.0), published 30 days late."""
    try:
        text = get("ddzyx/xgmind-football-xg-dataset/main/data/european_football_xg_matches.csv", True)
    except OSError as e:
        print(f"Open expected goals not available: {e}", file=sys.stderr)
        text = None
    out = []
    for r in csv.DictReader(io.StringIO(text or "")):
        c = OPEN_XG.get((r.get("country"), r.get("league")))
        try:
            d, h, a = date.fromisoformat(r["match_date"][:10]), float(r["xg_home"]), float(r["xg_away"])
        except (KeyError, TypeError, ValueError):
            continue
        if c and 0 <= h < 10 and 0 <= a < 10:
            out.append((c, current_season(d), club(r["home_team"]), club(r["away_team"]), h, a))
    return pd.DataFrame(out, columns=["comp", "season", "home", "away", "hxg", "axg"])


TEAM_STATS = {"corners": ("HC", "AC"), "yellows": ("HY", "AY"), "reds": ("HR", "AR"), "shots": ("HS", "AS"),
              "sot": ("HST", "AST"), "fouls": ("HF", "AF")}


def team_stats(now, seasons=4):
    """Corners, cards, shots and fouls for the Premier League and La Liga, one row per match."""
    out = []
    for y in range(now - seasons, now + 1):
        for lg in ("en.1", "es.1"):
            text = get(f"datasets/football-datasets/main/datasets/{SHOTS[lg]}/season-{str(y)[2:]}{str(y + 1)[2:]}.csv", y == now)
            for r in csv.DictReader(io.StringIO(text or "")):
                if r.get("FTHG"):
                    row = dict(date=r["Date"], comp=lg, season=y, home=club(r["HomeTeam"]), away=club(r["AwayTeam"]))
                    for k, (h, a) in TEAM_STATS.items():
                        row[k + "_h"], row[k + "_a"] = (float(r[c]) if r.get(c) else np.nan for c in (h, a))
                    out.append(row)
    d = pd.DataFrame(out)
    d["date"] = pd.to_datetime(d.date)
    return d.sort_values("date").reset_index(drop=True)


def load(today=None):
    """Return (played matches, upcoming fixtures)."""
    today = today or date.today()
    now = current_season(today)
    rows, fx = [], []
    _openfootball(rows, fx, now)
    _champions(rows, now)
    base = pd.DataFrame(rows, columns=["date", "comp", "season", "home", "away", "hg", "ag"])
    shots, core, fpl = _shots(now), _core(now), _fpl_xg(now)
    key = ["comp", "season", "home", "away"]

    # The shots table is the fresher source for the big five, so it wins where both have a match.
    m = pd.concat([shots, base]).drop_duplicates(key, keep="first")
    xg = fpl
    if len(core):
        done = core[core.done].copy()
        done["date"] = done.kickoff.str[:10]
        # knockout scores may include extra time, so only trust these for league-phase dates
        done = done[(done.comp != "cl") | (done.date < f"{now + 1}-02-01")]
        m = pd.concat([m, done[["date", *key, "hg", "ag"]]]).drop_duplicates(key, keep="first")
        xg = pd.concat([fpl, done[[*key, "hxg", "axg"]]])
    xg = pd.concat([xg[xg.hxg.notna()].assign(late=False), _open_xg().assign(late=True)])  # our first two sources are fresher, so they win
    m = m.merge(xg.drop_duplicates(key), on=key, how="left")
    m["late"] = m.late.eq(True)  # this xG only came out a month after the match, so tests must not see it sooner
    m["date"] = pd.to_datetime(m.date)
    m[["hg", "ag"]] = m[["hg", "ag"]].astype(int)
    m = m[m.date <= pd.Timestamp(today)].sort_values(["date", "comp", "home"]).reset_index(drop=True)

    f = pd.DataFrame(fx, columns=["date", "time", "comp", "home", "away"])
    f = f[f.comp.isin(["en.1", "es.1"])]
    f["kickoff"] = f.date
    f = f[["comp", "home", "away", "kickoff"]]
    if len(core):
        f = pd.concat([core.loc[~core.done, ["comp", "home", "away", "kickoff"]], f])
    f = f.drop_duplicates(["comp", "home", "away"], keep="first")
    played = set(zip(m.comp[m.season == now], m.home[m.season == now], m.away[m.season == now]))
    f = f[[k not in played for k in zip(f.comp, f.home, f.away)]]
    f = f[f.kickoff.str[:10] >= today.isoformat()].sort_values("kickoff").reset_index(drop=True)
    return m, f


if __name__ == "__main__":
    m, f = load()
    now = current_season()
    print(m.groupby(["comp"]).agg(n=("hg", "size"), last=("date", "max"), shots=("hst", "count"), xg=("hxg", "count")))
    print(m[m.season == now].groupby("comp").size().to_dict(), len(f), "fixtures")
    print(f.groupby("comp").head(4).to_string())
    print(sorted(set(m[m.comp == "cl"].home)))
    for c in ("en.1", "es.1"):
        t = m[(m.season == now) & (m.comp == c)]
        print(c, len(set(t.home) | set(t.away)), len(f[f.comp == c]) + len(t), file=sys.stdout)
