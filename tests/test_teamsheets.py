import json

import pytest

from tests.test_site import node, run

HOME = ["Guglielmo Vicario", "Pedro Porro", "Micky van de Ven", "Kevin Danso", "Destiny Udogie", "Archie Gray", "James Maddison", "Mohammed Kudus", "Mathys Tel", "Dominic Solanke", "Xavi Simons"]
AWAY = ["Bart Verbruggen", "Joel Veltman", "Pascal Gross", "Jan Paul van Hecke", "Maxim De Cuyper", "Carlos Baleba", "Yasin Ayari", "Diego Gomez", "Jack Hinshelwood", "Kaoru Mitoma", "Georginio Rutter"]
js = lambda x: json.dumps(x, ensure_ascii=False)


def sheet(home=HOME, away=AWAY, flag=True):
    side = lambda w, l: dict(homeAway=w, roster=[dict(starter=flag, athlete=dict(displayName=n)) for n in l] + [dict(starter=False, athlete=dict(displayName="Richarlison"))])
    return dict(rosters=[side("home", home), side("away", away)])


@node
def test_reads_confirmed_elevens_only():
    assert run(f"M.elevens({js(sheet())})") == dict(home=HOME, away=AWAY)
    assert run(f"M.elevens({js(sheet(flag=False))})") is None
    assert run(f"M.elevens({js(sheet(home=HOME[:10]))})") is None
    assert run("[M.elevens(null), M.elevens({}), M.elevens({rosters:[{}]})]") == [None] * 3


@node
def test_finds_who_is_missing():
    reg = [[n, 2.0, 0.0] for n in ["Verbruggen", "Veltman", "Groß", "Van Hecke", "De Cuyper", "Baleba", "Ayari", "Gomez", "Hinshelwood", "Welbeck"]]
    r = run(f"M.missing({js(reg)}, {js(AWAY)})")
    assert r["out"] == ["Welbeck"] and r["known"] == 9 and r["share"] == pytest.approx(0.1)
    assert run(f"M.missing({js(reg)}, {js(['Someone Else'] * 11)}).known") == 0


@node
def test_shared_surnames_are_told_apart():
    for short, full, them, yes in (("Bruno G.", "Bruno Guimarães Rodriguez Moura", "Bruno Guimarães", True), ("Gabriel", "Gabriel dos Santos Magalhães", "Gabriel Jesus", False), ("J.Murphy", "Jacob Murphy", "Alex Murphy", False),
                                   ("Rodri", "Rodrigo Hernandez Cascante", "Rodri", True), ("Tanaka", "Tanaka Ao", "Ao Tanaka", True), ("King", "Josh King", "Joshua King", True), ("O'Reilly", "Nico O'Reilly", "Nico O'Reilly", True), ("Ødegaard", "Martin Ødegaard", "Martin Odegaard", True)):
        assert run(f"M.starts({js(short)}, {js(full)}, [M.words({js(them)})])") is yes, short
