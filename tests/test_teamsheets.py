import json
from datetime import datetime, timezone

import pytest

from footcast import teamsheets as ts

HOME = ["Guglielmo Vicario", "Pedro Porro", "Micky van de Ven", "Kevin Danso", "Destiny Udogie", "Archie Gray", "James Maddison", "Mohammed Kudus", "Mathys Tel", "Dominic Solanke", "Xavi Simons"]
AWAY = ["Bart Verbruggen", "Joel Veltman", "Pascal Gross", "Jan Paul van Hecke", "Maxim De Cuyper", "Carlos Baleba", "Yasin Ayari", "Diego Gomez", "Jack Hinshelwood", "Kaoru Mitoma", "Georginio Rutter"]


def site():
    reg = lambda names: [[n, 2.0, 0.0] for n in names]
    h = ["Vicario", "Pedro Porro", "Van de Ven", "Danso", "Udogie", "Gray", "Maddison", "Kudus", "Tel", "Richarlison"]
    a = ["Verbruggen", "Veltman", "Groß", "Van Hecke", "De Cuyper", "Baleba", "Ayari", "Gomez", "Hinshelwood", "Mitoma"]
    return dict(season="2026-27", fixtures=[dict(comp="en.1", home="tottenham hotspur", away="brighton hove albion", kickoff="2026-12-29T19:30", p=[1.2, 1.4, 0.34, 0.29])],
                people=dict(players={}), news=dict(clubs={"tottenham hotspur": reg(h), "brighton hove albion": reg(a)}))


def feed(starters=True):
    side = lambda w, names: dict(homeAway=w, team={}, **({"roster": [dict(starter=True, athlete=dict(displayName=n)) for n in names] + [dict(starter=False, athlete=dict(displayName="Richarlison"))]} if starters else {}))
    def get(path):
        if path.startswith("scoreboard"):
            return dict(events=[dict(id="7", competitions=[dict(competitors=[dict(homeAway="home", team=dict(displayName="Tottenham Hotspur")), dict(homeAway="away", team=dict(displayName="Brighton & Hove Albion"))])]), dict(id="8")])
        return dict(rosters=[side("home", HOME), side("away", AWAY)])
    return get


@pytest.fixture
def paths(tmp_path, monkeypatch):
    (tmp_path / "data.json").write_text(json.dumps(site()))
    (tmp_path / "ledger.json").write_text(json.dumps({"2026|en.1|tottenham hotspur|brighton hove albion": dict(p=[1, 1, 0.3, 0.3])}))
    for k, f in (("SITE", "data.json"), ("LEDGER", "ledger.json"), ("OUT", "lineups.json")):
        monkeypatch.setattr(ts, k, tmp_path / f)
    return tmp_path


SOON, EARLY, LATE = (datetime(2026, 12, 29, h, m, tzinfo=timezone.utc) for h, m in ((18, 35), (12, 0), (19, 45)))


def test_lineups_change_the_prediction_once(paths):
    assert ts.main(SOON, feed()) is True
    m = json.loads((paths / "lineups.json").read_text())["matches"][0]
    assert m["out"] == {"tottenham hotspur": ["Richarlison"], "brighton hove albion": []}
    assert m["p"][2] < 0.34  # the home side is missing more than the away side
    assert "with_lineups" in json.loads((paths / "ledger.json").read_text())["2026|en.1|tottenham hotspur|brighton hove albion"]
    assert ts.main(SOON, feed()) is False


def test_nothing_happens_without_confirmed_lineups(paths):
    assert ts.main(SOON, feed(starters=False)) is False
    assert not (paths / "lineups.json").exists()


@pytest.mark.parametrize("when", [EARLY, LATE])
def test_only_looks_in_the_last_stretch_before_kickoff(paths, when):
    def get(path):
        raise AssertionError("should not have looked")
    assert ts.main(when, get) is False


def test_wrong_names_are_left_alone(paths, monkeypatch):
    monkeypatch.setattr(ts, "elevens", lambda s: dict(home=["Someone Else"] * 11, away=AWAY))
    assert ts.main(SOON, feed()) is False


def test_shared_surnames_are_told_apart():
    e = [ts.words(n) for n in ("Bruno Guimarães", "Gabriel Jesus")]
    assert ts.starts("Bruno G.", "Bruno Guimarães Rodriguez Moura", e)
    assert not ts.starts("Gabriel", "Gabriel dos Santos Magalhães", [ts.words("Gabriel Jesus")])
    assert not ts.starts("J.Murphy", "Jacob Murphy", [ts.words("Alex Murphy")])
    assert ts.starts("Rodri", "Rodrigo Hernandez Cascante", [ts.words("Rodri")])
    assert ts.starts("King", "Josh King", [ts.words("Joshua King")])
    assert ts.starts("O'Reilly", "Nico O'Reilly", [ts.words("Nico O'Reilly")])
