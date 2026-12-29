import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from footcast.model import adjust, matrix, summary
from footcast.props import mix, nb_tail

SITE = Path(__file__).resolve().parent.parent / "site"
node = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


def run(js):
    code = f"const M=require({json.dumps(str(SITE / 'math.js'))});console.log(JSON.stringify({js}))"
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


@node
def test_browser_scorelines_match_python():
    for x in ([1.2, 1.5, 0.3, 0.28], [0.3, 3.9, 0.03, 0.09], [3.451, 0.634, 0.88, 0.09]):
        g, M = run(f"M.facts(M.matrix({x},-0.055))"), adjust(matrix(x[0], x[1], -0.055), (x[2], x[3], 1 - x[2] - x[3]))
        s = summary(M)
        for a, b in (("home", "home"), ("draw", "draw"), ("o25", "over25"), ("btts", "btts")):
            assert g[a] == pytest.approx(s[b])


@node
def test_browser_counts_match_python():
    assert run("M.mix([90,45,0],45,x=>M.nbTail(2.1*x/90,2,15))") == pytest.approx(mix([90, 45, 0], lambda x: nb_tail(2.1 * x / 90, 2, 15)))


def test_site_cannot_run_injected_code():
    html = (SITE / "index.html").read_text("utf-8")
    for f in SITE.glob("*.js"):
        for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            assert bad not in f.read_text("utf-8")
    assert "default-src 'none'" in html and "unsafe" not in html
    assert not re.search(r"<script(?![^>]*src=)", html) and not re.search(r"\son\w+=", html)


def test_published_data_is_complete():
    d = json.loads((SITE / "data.json").read_text("utf-8"))
    for c in ("en.1", "es.1", "cl"):
        n = len(d["clubs"][c])
        assert n >= 20 and len(d["pairs"][c]) == n
        assert all((d["pairs"][c][i][j] is None) == (i == j) for i in range(n) for j in range(n))
        for row in d["pairs"][c]:
            for p in filter(None, row):
                assert 0.05 < p[0] < 8 and 0.05 < p[1] < 8 and p[2] > 0 and p[3] > 0 and p[2] + p[3] < 1
        assert set(d["facts"][c]) == set(d["clubs"][c])
    assert set(sum(d["clubs"].values(), [])) <= set(d["names"]) and set(d["people"]["players"]) <= set(d["clubs"]["en.1"])


def test_question_answers_are_still_honest():
    """Fails the deploy if this season's answers drift well away from what really happens."""
    a = json.loads((SITE / "data.json").read_text("utf-8"))["asked"]
    for c in a["calibration"]:
        if c["n"] >= 500:
            assert abs(c["said"] - c["happened"]) < 0.1


def test_team_news_uses_the_measured_weight():
    from footcast import lineups
    n = json.loads((SITE / "data.json").read_text("utf-8"))["news"]
    assert (n["weight"], n["usual"], n["typical"]) == (lineups.WEIGHT, lineups.USUAL_MISS, lineups.TYPICAL)
