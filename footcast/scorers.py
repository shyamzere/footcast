"""Premier League goalscorers: split a team's expected goals between its players.

A player's share comes from his xG per 90 (steadied towards his position's average) and the minutes he has been
getting lately.
"""
import io

import numpy as np
import pandas as pd

from .data import OLB, get
from .names import club

PRIOR = {"FWD": 0.38, "MID": 0.15, "DEF": 0.05, "GK": 0.0}
POS = {"Forward": "FWD", "Midfielder": "MID", "Defender": "DEF", "Goalkeeper": "GK"}
PRIOR_90S = 6.0
OWN_GOALS = 0.03
TEMPER = 0.9  # chosen on 2024-25, checked on 2025-26: stops star strikers being overrated


def shares(p: pd.DataFrame) -> pd.DataFrame:
    """p has one row per player: team, pos, minutes, xg, goals, recent (minutes per match lately), avail (0-1)."""
    p = p.copy()
    prior = p.pos.map(PRIOR).fillna(0.1)
    made = 0.75 * p.xg + 0.25 * p.goals
    p["rate"] = (made + prior * PRIOR_90S) / (p.minutes / 90 + PRIOR_90S)
    p.loc[p.pos == "GK", "rate"] = 0
    p["raw"] = p.rate * p.recent.clip(0, 90) / 90 * p.avail
    p["raw"] **= TEMPER
    p["share"] = p.raw / p.groupby("team").raw.transform("sum") * (1 - OWN_GOALS)
    return p


def chance(lam, share):
    return 1 - np.exp(-lam * share)


def current(season: int, last_n=5) -> pd.DataFrame | None:
    s = f"{season}-{season + 1}"
    stats, players, teams = (get(f"{OLB}{s}/{f}.csv", True) for f in ("playerstats", "players", "teams"))
    if not (stats and players and teams):
        return None
    st = pd.read_csv(io.StringIO(stats), low_memory=False)
    pl = pd.read_csv(io.StringIO(players))
    tm = pd.read_csv(io.StringIO(teams))
    code = dict(zip(tm.code, tm.name.map(club)))
    st = st.sort_values("gw").drop_duplicates(["id", "gw"], keep="last")
    st = st[st.groupby("gw").minutes.transform("sum") > 0]
    last = st.gw.max()
    now = st[st.gw == last].set_index("id")
    before = st[st.gw == max(last - last_n, st.gw.min())].set_index("id")
    n = max(min(last_n, last - st.gw.min()), 1)
    p = pl.set_index("player_id").join(now[["minutes", "expected_goals", "goals_scored", "status", "web_name"]],
                                       rsuffix="_s", how="inner")
    chance_col = pd.to_numeric(now.chance_of_playing_next_round, errors="coerce")
    p["avail"] = (chance_col / 100).reindex(p.index)
    p["avail"] = p.avail.fillna(p.status.map({"a": 1.0, "d": 0.5}).fillna(0.0))
    p["recent"] = ((p.minutes - before.minutes.reindex(p.index).fillna(0)) / n).clip(lower=0)
    p["team"], p["pos"] = p.team_code.map(code), p.position.map(POS).fillna(p.position)
    p = p.rename(columns={"expected_goals": "xg", "goals_scored": "goals", "web_name": "name"})
    for c in ("minutes", "xg", "goals"):
        p[c] = pd.to_numeric(p[c], errors="coerce").fillna(0)
    return shares(p.dropna(subset=["team"])[["name", "team", "pos", "minutes", "xg", "goals", "recent", "avail"]])
