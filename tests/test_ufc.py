import json
import shutil
import subprocess

import numpy as np
import pandas as pd
import pytest

from footcast import fights, ufc
from tests.test_site import SITE, node

DATA = json.loads((SITE / "ufc.json").read_text("utf-8"))


def run(code):
    src = (SITE / "ufc.js").read_text("utf-8") + f"\nconst D=JSON.parse(require('fs').readFileSync({json.dumps(str(SITE / 'ufc.json'))}));console.log(JSON.stringify({code}))"
    return json.loads(subprocess.run(["node", "-e", src], capture_output=True, text=True, check=True).stdout)


@node
def test_browser_fight_sums_match_python():
    got = run("D.events.flatMap(e=>e.bouts).map(b=>UfcSums.fight(D,b.fa,b.fb,b.size,b.women,b.rounds===5))")
    want = [b for e in DATA["events"] for b in e["bouts"]]
    for g, w in zip(got, want):
        assert g["p"] == pytest.approx(w["p"], abs=0.003) and g["end"] == pytest.approx(w["end"], abs=0.004)


@node
def test_swapping_corners_gives_the_opposite_answer():
    a, b = (json.dumps(DATA["people"][k][1]) for k in list(DATA["people"])[:2])
    x, y = run(f"[UfcSums.fight(D,{a},{b},155,false,false),UfcSums.fight(D,{b},{a},155,false,false)]")
    assert x["p"] + y["p"] == pytest.approx(1) and sum(x["end"]) == pytest.approx(1) and x["end"][:3] == pytest.approx(y["end"][3:])


def test_site_file_is_sane():
    assert DATA["test"]["n"] > 1000 and 0.55 < DATA["test"]["hit"] < 0.75  # anything higher means the future leaked in
    for e in DATA["events"]:
        for b in e["bouts"]:
            assert 0 < b["p"] < 1 and sum(b["end"]) == pytest.approx(1, abs=0.01)


def event(**kw):
    c = dict(id="5", type=dict(abbreviation="W Strawweight"), format=dict(regulation=dict(periods=3)), status=dict(type=dict(name="STATUS_SCHEDULED")),
             competitors=[dict(order=2, athlete=dict(displayName="B Two")), dict(order=1, athlete=dict(displayName="A One"))]) | kw
    return dict(id="9", name="UFC 1", date="2027-01-16T22:00Z", venues=[dict(address=dict(city="Dallas", country="USA"))], competitions=[c])


def test_reads_a_fight_card():
    b = fights.read_event(event())["bouts"][0]
    assert (b["a"], b["b"], b["size"], b["women"], b["kind"], b["rounds"]) == ("A One", "B Two", 115, True, "Women's Strawweight", 3)
    assert fights.read_event(event(status=dict(type=dict(name="STATUS_CANCELED")))) is None
    assert fights.read_event(event(competitors=[dict(order=1, athlete=dict(displayName="A One")), dict(order=2, athlete=dict(displayName="TBA"))])) is None


def test_finds_fighters_despite_spelling():
    who = {k: dict(weight=w) for k, w in (("bruno silva", 125), ("bruno silva 185", 185), ("wang cong", 125), ("jiri prochazka", 205), ("alexandre pantoja", 125))}
    N = fights.Names(who, who)
    assert N.find("Bruno Silva", 185) == "bruno silva 185" and N.find("Bruno Silva", 125) == "bruno silva"
    assert N.find("Cong Wang", 125) == "wang cong" and N.find("Jiří Procházka", 205) == "jiri prochazka" and N.find("Alex Pantoja", 125) == "alexandre pantoja"
    assert N.find("New Guy", 155) is None


def test_results_settle_either_way_round():
    F = pd.DataFrame([dict(date=pd.Timestamp("2027-01-17"), a="x", b="y", won=1.0), dict(date=pd.Timestamp("2027-01-17"), a="q", b="z", won=np.nan)])
    L = {"1": dict(date="2027-01-16", a="y", b="x", p=0.3), "2": dict(date="2027-01-16", a="q", b="z", p=0.6), "3": dict(date="2026-06-01", a="x", b="y", p=0.9)}
    assert fights.settle(L, F) == dict(n=1, hit=1)
    assert L["1"]["won"] == 0 and L["2"]["won"] is None and "won" not in L["3"]


def test_a_fight_never_uses_its_own_result():
    """Changing who won the last fight must not change what was predicted for it."""
    s = np.array([1, 30, 60, 1, 4, 0, 60, 20, 5.0])
    F = pd.DataFrame([dict(date=pd.Timestamp("2011-01-01") + pd.Timedelta(days=90 * i), event=str(i), a="x", b="y" if i % 2 else "z", size=155, women=False, title=False, five=False, modern=True, won=float(i % 2), how="dec", secs=900, sa=s, sb=s / 2) for i in range(6)])
    G = F.copy()
    G.loc[5, "won"] = 1 - G.won[5]
    cols = [f"{c}_{k}" for c in "ab" for k in ufc.FACTS]
    a, b = ufc.rows(F, {})[0][cols].iloc[-1].astype(float), ufc.rows(G, {})[0][cols].iloc[-1].astype(float)
    pd.testing.assert_series_equal(a, b)
