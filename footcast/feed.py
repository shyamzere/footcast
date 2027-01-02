"""Which club is which in the live score feed. Only the feed's own club numbers and names are read, on GitHub, twice a day."""
import json
import sys
import urllib.request
from pathlib import Path

from .names import club

FEED = "https://site.api.espn.com/apis/site/v2/sports/soccer/"
LEAGUES = {"en.1": "eng.1", "es.1": "esp.1", "cl": "uefa.champions"}
KNOWN = Path(__file__).resolve().parent.parent / "data" / "feed.json"
ALSO = {"Deportivo": "deportivo la coruna", "LASK Linz": "lask", "Espanyol": "espanyol barcelona", "Alavés": "deportivo alaves"}


def fetch(path, root=FEED):
    with urllib.request.urlopen(urllib.request.Request(root + path, headers={"User-Agent": "footcast"}), timeout=30) as r:
        return json.loads(r.read(20_000_000))


def clubs(ours, get=fetch):
    """{feed number: our club}. Keeps what it already knew if the feed can't be reached."""
    known = json.loads(KNOWN.read_text("utf-8")) if KNOWN.exists() else {}
    mine = set(sum(ours.values(), []))
    for slug in LEAGUES.values():
        try:
            for t in get(f"{slug}/teams")["sports"][0]["leagues"][0]["teams"]:
                t = t["team"]
                c = ALSO.get(t["displayName"]) or club(t["displayName"])
                if c in mine:
                    known[str(int(t["id"]))] = c
        except (OSError, KeyError, IndexError, TypeError, ValueError) as err:
            print(f"Live feed names not refreshed for {slug}: {err!r}", file=sys.stderr)
    KNOWN.write_text(json.dumps(known, indent=0, sort_keys=True, ensure_ascii=False), "utf-8")
    for comp, l in ours.items():
        lost = sorted(set(l) - set(known.values()))
        if lost:
            print(f"No live scores for {comp}: {', '.join(lost)}", file=sys.stderr)
    return {k: c for k, c in sorted(known.items()) if c in mine}
