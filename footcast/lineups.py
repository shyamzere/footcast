"""Missing players and the win chance.

A side's regulars are worth (share of its last eight league games started) x (fantasy price above the minimum).
When part of that value is missing, the win chance tilts by WEIGHT x the difference between the two sides.
WEIGHT was measured by research/lineups.py on 1,333 Premier League matches, using starting line-ups only: counting
substitutes leaks the result, because losing sides send on attackers.
"""
import io

import numpy as np
import pandas as pd

from .data import OLB, get
from .names import club

WEIGHT = 0.7
USUAL_MISS = 0.15  # even a fully fit regular is left out this often
TYPICAL = 0.27  # share of a side's usual value that does not start, in an average match
GAMES = 8


def value(price):
    return max(price - 3.9, 0.1)


def tilt(p, gap):
    """p is (home, draw, away); gap is the away side's missing share minus the home side's."""
    q = np.array([p[0] * np.exp(WEIGHT * gap), p[1], p[2] * np.exp(-WEIGHT * gap)])
    return q / q.sum()


def regulars(now, teams):
    """For each club: [name, worth, chance he is out, full name], most important first."""
    s = f"{now}-{now + 1}"
    st, pl, tm = (get(f"{OLB}{s}/{f}.csv", True) for f in ("playerstats", "players", "teams"))
    if not (st and pl and tm):
        return {}
    st = pd.read_csv(io.StringIO(st), low_memory=False).sort_values("gw").drop_duplicates(["id", "gw"], keep="last")
    st = st[st.groupby("gw").minutes.transform("sum") > 0]
    last = st.gw.max()
    new, old = st[st.gw == last].set_index("id"), st[st.gw == last - GAMES].set_index("id")
    p = pd.read_csv(io.StringIO(pl)).drop_duplicates("player_id").set_index("player_id")
    t = pd.read_csv(io.StringIO(tm))
    code = dict(zip(t.code, t["name"].map(club)))
    games = min(GAMES, last)
    out = {}
    for i, r in new.iterrows():
        if i not in p.index or r.status == "u":
            continue
        team = code.get(p.team_code[i])
        share = (r.starts - (old.starts.get(i, 0) if len(old) else 0)) / games
        if team not in teams or share <= 0:
            continue
        c = pd.to_numeric(r.chance_of_playing_next_round, errors="coerce")
        miss = 1 - c / 100 if c == c else (0.0 if r.status == "a" else 1.0)
        out.setdefault(team, []).append([r.web_name, round(float(min(share, 1) * value(r.now_cost)), 3), round(float(miss), 2), f"{p.first_name[i]} {p.second_name[i]}"])
    return {k: sorted(v, key=lambda x: -x[1]) for k, v in out.items()}
