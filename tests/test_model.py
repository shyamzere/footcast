from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from footcast.data import current_season, parse_cl
from footcast.evaluate import WDL  # noqa: F401  (import check)
from footcast.export import ledger_update, not_started, simulate
from footcast.model import Config, fit, matrix, summary
from footcast.names import club
from footcast.odds import parse
from footcast.scorers import shares


@pytest.mark.parametrize("lh,la", [(0.2, 0.2), (1.5, 1.1), (4.5, 0.3), (3.8, 3.9)])
def test_scoreline_chances_are_valid(lh, la):
    M = matrix(lh, la, -0.055)
    assert M.min() >= 0 and M.sum() == pytest.approx(1)
    s = summary(M)
    assert s["home"] + s["draw"] + s["away"] == pytest.approx(1)


def test_low_score_correction_adds_draws():
    assert summary(matrix(1.3, 1.1, -0.1))["draw"] > summary(matrix(1.3, 1.1, 0))["draw"]


def fake_league(seed=0):
    rng = np.random.default_rng(seed)
    teams = [f"t{i}" for i in range(12)]
    skill = dict(zip(teams, np.linspace(0.5, -0.5, 12)))
    rows = []
    for rnd in range(4):
        for i, h in enumerate(teams):
            for a in teams:
                if h != a:
                    rows.append((pd.Timestamp("2025-01-01") + pd.Timedelta(days=rnd * 60 + i), "en.1", 2025, h, a,
                                 rng.poisson(np.exp(0.4 + skill[h] - skill[a])), rng.poisson(np.exp(0.1 + skill[a] - skill[h]))))
    m = pd.DataFrame(rows, columns=["date", "comp", "season", "home", "away", "hg", "ag"])
    for c in ("hs", "as_", "hst", "ast", "hxg", "axg"):
        m[c] = np.nan
    return m, skill


def test_model_recovers_known_strengths():
    m, skill = fake_league()
    f = fit(m, "2025-10-01", Config(goals=1.0, ridge=1))
    got = [f.att[f.idx[t]] + f.dfn[f.idx[t]] for t in skill]
    assert np.corrcoef(got, list(skill.values()))[0, 1] > 0.95


def test_model_never_sees_the_future():
    m, _ = fake_league()
    early = fit(m, "2025-04-01", Config())
    m.loc[m.date >= "2025-04-01", ["hg", "ag"]] = 9
    assert np.allclose(early.att, fit(m, "2025-04-01", Config()).att)


def test_extra_time_goals_are_ignored():
    text = """
  Sat May 30
    18:00  Paris Saint-Germain FC (FRA) v Arsenal FC (ENG)         4-3 pen. 1-1 a.e.t. (1-1, 0-1)
           Juventus FC (ITA)       v Galatasaray SK (TUR)     3-2 a.e.t. (3-0, 1-0)
           PAE Olympiakos SFP (GRE) v Paphos FC (CYP)          0-0
"""
    got = list(parse_cl(text, 2025))
    assert [g[3:] for g in got] == [(1, 1), (3, 0), (0, 0)]
    assert got[0][0] == "2026-05-30"


def test_names_agree_across_sources():
    assert club("Ath Madrid") == club("Club Atlético de Madrid (ESP)") == club("Atlético Madrid")
    assert club("Man United") == club("Manchester United FC") == club("Man Utd")
    assert club("AEK Athen (GRE)") == club("aek-athens")
    assert club("Paris FC") != club("Paris SG")


def test_season_rolls_over_in_july():
    assert current_season(pd.Timestamp("2026-12-29")) == 2026 and current_season(pd.Timestamp("2027-05-01")) == 2026


def test_ledger_only_accepts_predictions_before_kickoff():
    now = datetime(2026, 12, 29, 20, 0, tzinfo=timezone.utc)
    assert not not_started("2026-12-29T19:30", now) and not_started("2026-12-29T20:15", now)
    assert not not_started("2026-12-29", now) and not_started("2026-12-30", now)
    f = [dict(comp="en.1", home="a", away="b", kickoff="2026-12-29T19:30", lh=1, la=1),
         dict(comp="en.1", home="c", away="d", kickoff="2026-12-30T19:30", lh=2, la=1)]
    none = pd.DataFrame(columns=["season", "comp", "home", "away", "hg", "ag", "date"])
    led = ledger_update({}, f, none, now, 2026)
    assert list(led) == ["2026|en.1|c|d"]
    done = pd.DataFrame([(2026, "en.1", "c", "d", 2, 0, pd.Timestamp("2026-12-30"))], columns=none.columns)
    led = ledger_update(led, [dict(f[1], lh=9)], done, now, 2026)
    assert led["2026|en.1|c|d"]["score"] == [2, 0]
    again = ledger_update(led, [dict(f[1], lh=5)], done, now, 2026)
    assert again["2026|en.1|c|d"]["lh"] != 5  # settled predictions never change


def test_simulated_table_adds_up():
    teams = ["a", "b", "c", "d"]
    played = pd.DataFrame([("a", "b", 2, 0)], columns=["home", "away", "hg", "ag"])
    rates = {(h, a): (1.4, 1.1) for h in teams for a in teams if h != a and (h, a) != ("a", "b")}
    t = simulate(played, rates, teams, (2, 1), np.random.default_rng(0))
    assert sum(r["title"] for r in t) == pytest.approx(1, abs=1e-3)
    assert sum(r["top"] for r in t) == pytest.approx(2, abs=1e-3)


def test_goal_shares_sum_to_one_less_own_goals():
    p = pd.DataFrame(dict(team=["x"] * 3, pos=["FWD", "MID", "GK"], minutes=[900, 900, 900], xg=[5, 2, 0],
                          goals=[6, 1, 0], recent=[90, 80, 90], avail=[1, 1, 1]))
    s = shares(p)
    assert s.share.sum() == pytest.approx(0.97) and s.share.iloc[0] > s.share.iloc[1] and s.share.iloc[2] == 0


def test_bookmaker_odds_become_probabilities():
    csv = "\ufeffDiv,Date,HomeTeam,AwayTeam,FTHG,FTAG,AvgCH,AvgCD,AvgCA\nE0,15/08/2025,Man United,Wolves,1,0,1.5,4.2,6.5\nE0,x,Leeds,Hull,,,,,\n"
    o = parse(csv, "en.1", 2025)
    assert len(o) == 1
    p = o[("en.1", 2025, "manchester united", "wolverhampton wanderers")]
    assert p.sum() == pytest.approx(1) and p[0] > 0.6
