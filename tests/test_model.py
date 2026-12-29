from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from footcast.data import current_season, parse_cl
from footcast.export import ledger_update, not_started, simulate
from footcast.evaluate import calls
from footcast.lineups import tilt
from footcast.model import Config, adjust, fit, matrix, summary
from footcast.names import club
from footcast.odds import blend, coming, compare, fair, parse
from footcast.props import mix, nb_tail, scoring_shares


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
    for c in ("hs", "as_", "hst", "ast", "hc", "ac", "hxg", "axg"):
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
    f = [dict(comp="en.1", home="a", away="b", kickoff="2026-12-29T19:30", p=[1, 1, 0.4, 0.3]),
         dict(comp="en.1", home="c", away="d", kickoff="2026-12-30T19:30", p=[2, 1, 0.6, 0.2])]
    none = pd.DataFrame(columns=["season", "comp", "home", "away", "hg", "ag", "date"])
    led = ledger_update({}, f, none, now, 2026)
    assert list(led) == ["2026|en.1|c|d"]
    done = pd.DataFrame([(2026, "en.1", "c", "d", 2, 0, pd.Timestamp("2026-12-30"))], columns=none.columns)
    led = ledger_update(led, [dict(f[1], p=[9, 9, 0.5, 0.2])], done, now, 2026)
    assert led["2026|en.1|c|d"]["score"] == [2, 0]
    again = ledger_update(led, [dict(f[1], p=[5, 5, 0.1, 0.1])], done, now, 2026)
    assert again["2026|en.1|c|d"]["p"][0] != 5  # settled predictions never change


def test_simulated_table_adds_up():
    teams = ["a", "b", "c", "d"]
    played = pd.DataFrame([("a", "b", 2, 0)], columns=["home", "away", "hg", "ag"])
    rates = {(h, a): (1.4, 1.1) for h in teams for a in teams if h != a and (h, a) != ("a", "b")}
    t = simulate(played, rates, teams, (2, 1), np.random.default_rng(0))
    assert sum(r["title"] for r in t) == pytest.approx(1, abs=1e-3)
    assert sum(r["top"] for r in t) == pytest.approx(2, abs=1e-3)


def test_goal_shares_sum_to_one_less_own_goals():
    p = pd.DataFrame(dict(team=["x"] * 4, pos=["FWD", "MID", "GK", "FWD"], xg=[0.5, 0.2, 0, 0.6], goals=[0.6, 0.1, 0, 0.6], xa=[0.1, 0.3, 0, 0.1],
                          assists=[0.1, 0.2, 0, 0.1], recent=[90, 80, 90, 90]))
    s = scoring_shares(p, pd.Series([1.0, 1.0, 1.0, 0.0]))
    assert s.gshare.sum() == pytest.approx(0.97)
    assert s.gshare[0] > s.gshare[1] and s.gshare[2] == 0 and s.gshare[3] == 0  # keepers and injured players get none


def test_scorelines_agree_with_the_final_result_chances():
    M = adjust(matrix(1.7, 1.0, -0.055), (0.5, 0.3, 0.2))
    s = summary(M)
    assert (s["home"], s["draw"], s["away"]) == pytest.approx((0.5, 0.3, 0.2)) and M.min() >= 0


def test_count_chances_fall_as_the_bar_rises():
    p = [float(nb_tail(2.4, n, 15)) for n in range(0, 8)]
    assert p[0] == pytest.approx(1) and p == sorted(p, reverse=True)
    assert mix([90, 90], lambda x: nb_tail(x / 90, 1, 15)) > mix([90, 0], lambda x: nb_tail(x / 90, 1, 15))


def test_safest_call():
    P = np.array([[0.6, 0.25, 0.15], [0.2, 0.3, 0.5]])
    ok, said = calls(P, np.array([1, 0]))
    assert list(ok) == [True, False] and said == pytest.approx([0.85, 0.8])


def test_bookmaker_odds_become_probabilities():
    csv = "\ufeffDiv,Date,HomeTeam,AwayTeam,FTHG,FTAG,AvgCH,AvgCD,AvgCA\nE0,15/08/2025,Man United,Wolves,1,0,1.5,4.2,6.5\nE0,x,Leeds,Hull,,,,,\n"
    o = parse(csv, "en.1", 2025)
    assert len(o) == 1
    p = o[("en.1", 2025, "manchester united", "wolverhampton wanderers")]
    assert p.sum() == pytest.approx(1) and p[0] > 0.6


def test_missing_players_tilt_the_right_way():
    p = (0.5, 0.3, 0.2)
    assert tilt(p, 0) == pytest.approx(p)
    hurt = tilt(p, -0.3)  # the home side is missing more
    assert hurt[0] < 0.5 and hurt[2] > 0.2 and hurt.sum() == pytest.approx(1)


def test_coming_odds_skip_played_matches_and_bad_rows():
    text = ("Div,Date,Time,HomeTeam,AwayTeam,AvgH,AvgD,AvgA\nE0,30/12/2026,19:30,Fulham,Arsenal,6.1,4.5,1.5\nE0,26/12/2026,15:00,Everton,Sunderland,1.85,3.43,4.3\n"
            "E0,30/12/2026,19:30,Hull,Leeds,0,0,0\nD1,30/12/2026,19:30,Mainz,Koln,2,3,4\nE0,bad,19:30,Hull,Leeds,2,3,4\n")
    got = coming(text, pd.Timestamp("2026-12-29").date())
    assert list(got) == [("en.1", "fulham", "arsenal")]
    assert got[("en.1", "fulham", "arsenal")][0].sum() == pytest.approx(1)


def test_blend_sits_between_the_two_opinions():
    p, q = np.array([[0.5, 0.3, 0.2]]), np.array([[0.7, 0.2, 0.1]])
    assert blend(p, q, 0) == pytest.approx(p) and blend(p, q, 1) == pytest.approx(q)
    assert 0.5 < blend(p, q, 0.5)[0, 0] < 0.7
    with pytest.raises(ValueError):
        fair(1.01, 1.01, 1.01)


def test_market_comparison_finds_the_better_source():
    """Made-up seasons where the market knows the truth and we only half know it."""
    rng = np.random.default_rng(1)
    n = 3000
    truth = rng.dirichlet([4, 2.5, 3], n)
    ours = (truth + rng.dirichlet([4, 2.5, 3], n)) / 2
    y = np.array([rng.choice(3, p=t) for t in truth])
    V = pd.DataFrame(dict(comp="en.1", season=np.repeat([2024, 2025, 2026], n // 3), home=[f"h{i}" for i in range(n)], away="a",
                          ph=ours[:, 0], pd=ours[:, 1], pa=ours[:, 2], hg=(y == 0) * 1, ag=(y == 2) * 1))
    o = {("en.1", s, h, "a"): t for s, h, t in zip(V.season, V.home, truth)}
    r = compare(V, o, o)
    assert r["bookmakers"]["logloss"] < r["footcast"]["logloss"] and r["weight"] > 0.8
    assert r["tested"]["blend"]["logloss"] < r["tested"]["footcast"]["logloss"]
