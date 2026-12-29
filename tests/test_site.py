import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from footcast.model import matrix, summary

SITE = Path(__file__).resolve().parent.parent / "site"


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_browser_maths_matches_python():
    pairs = [(1.2, 1.5), (0.3, 3.9), (3.451, 0.634)]
    js = f"const a=require({json.dumps(str(SITE / 'app.js'))});console.log(JSON.stringify({pairs and [list(p) for p in pairs]}.map(([h,w])=>a.facts(a.matrix(h,w,-0.055)))))"
    got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    for (h, a), g in zip(pairs, got):
        s = summary(matrix(h, a, -0.055))
        assert g["home"] == pytest.approx(s["home"]) and g["draw"] == pytest.approx(s["draw"])
        assert g["o25"] == pytest.approx(s["over25"]) and g["btts"] == pytest.approx(s["btts"])


def test_site_cannot_run_injected_code():
    js, html = (SITE / "app.js").read_text("utf-8"), (SITE / "index.html").read_text("utf-8")
    code = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
        assert bad not in code
    assert "default-src 'none'" in html and "unsafe" not in html
    assert not re.search(r"<script(?![^>]*src=)", html) and not re.search(r"\son\w+=", html)


def test_published_data_is_complete():
    d = json.loads((SITE / "data.json").read_text("utf-8"))
    for c in ("en.1", "es.1", "cl"):
        n = len(d["clubs"][c])
        assert n >= 20 and len(d["pairs"][c]) == n
        assert all((d["pairs"][c][i][j] is None) == (i == j) for i in range(n) for j in range(n))
        assert all(0.05 < x < 8 for row in d["pairs"][c] for p in row if p for x in p)
    assert set(sum(d["clubs"].values(), [])) <= set(d["names"])
