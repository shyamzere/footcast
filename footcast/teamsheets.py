"""Pick up confirmed Premier League line-ups in the last hour or so before kick-off, and update those predictions.

Runs every few minutes on GitHub (see .github/workflows/lineups.yml). It reads ESPN's public match feed, which is not
an official, documented service: if it changes or goes away, this quietly does nothing and the normal prediction stays.
"""
import json
import re
import sys
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone

from .export import LEDGER, SITE
from .lineups import TYPICAL, tilt
from .names import club

FEED = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/"
OUT = SITE.with_name("lineups.json")
WINDOW = timedelta(minutes=100)
ENOUGH = 7  # regulars we must recognise before trusting a sheet


def fetch(path):
    with urllib.request.urlopen(urllib.request.Request(FEED + path, headers={"User-Agent": "footcast"}), timeout=30) as r:
        return json.loads(r.read(20_000_000))


def words(name):
    return [w for w in re.split(r"[^a-z]+", fold(name)) if w]


def fold(name):
    name = name.replace("ø", "o").replace("Ø", "O").replace("ß", "ss").replace("ı", "i")
    return unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()


def starts(short, full, eleven):
    """Is this regular in the eleven? `eleven` is a list of word lists, one per starter."""
    mine, whole = words(short), words(full or short)
    long = {w for w in whole if len(w) > 2}
    for them in eleven:
        if len(long & set(them)) >= 2:
            return True
        if len(them) == 1:  # known by one name, like Rodri
            if them[0] in mine or them[0] in long:
                return True
        elif them[-1] in (mine[-1], whole[-1]) and them[0][0] == (whole[0] if len(whole) > 1 else mine[0])[0]:
            return True  # Josh King and Joshua King
        elif (not full or len(whole) == 1) and mine[-1] in (them[-1], them[0]):
            return True  # his full name isn't known, so the surname has to do
    return False


def missing(regulars, full, names):
    """(share of the side's usual value not starting, who, how many regulars were recognised)"""
    eleven = [w for w in (words(n) for n in names) if w]
    inside = {r[0]: starts(r[0], r[3] if len(r) > 3 else full.get(r[0]), eleven) for r in regulars}
    total = sum(r[1] for r in regulars) or 1
    out = [r for r in regulars if not inside[r[0]]]
    return sum(r[1] for r in out) / total, [r[0] for r in out], sum(inside.values())


def elevens(summary):
    """{'home': [names], 'away': [names]} once both full elevens are named, else None."""
    out = {}
    for side in summary.get("rosters") or []:
        names = [(p.get("athlete") or {}).get("displayName") or "" for p in side.get("roster") or [] if p.get("starter") is True]
        if len(names) == 11 and side.get("homeAway") in ("home", "away"):
            out[side["homeAway"]] = names
    return out if len(out) == 2 else None


def apply(site, home, away, sheet):
    f = next((x for x in site["fixtures"] if (x["comp"], x["home"], x["away"]) == ("en.1", home, away)), None)
    if f is None:
        return None
    full = lambda t: {p[0]: p[-1] for p in site["people"]["players"].get(t, [])}
    regulars = site["news"]["clubs"]
    h, a = (missing(regulars.get(t, []), full(t), sheet[s]) for t, s in ((home, "home"), (away, "away")))
    if min(h[2], a[2]) < ENOUGH:
        print(f"Only recognised {h[2]} and {a[2]} regulars in {home} v {away}, leaving it alone", file=sys.stderr)
        return None
    p = tilt((f["p"][2], f["p"][3], 1 - f["p"][2] - f["p"][3]), (a[0] - TYPICAL) - (h[0] - TYPICAL))
    return dict(home=home, away=away, kickoff=f["kickoff"], p=[*f["p"][:2], round(float(p[0]), 4), round(float(p[1]), 4)], out={home: h[1], away: a[1]}, eleven=sheet)


def main(now=None, get=fetch):
    """Returns True if there is something new to publish."""
    now = now or datetime.now(timezone.utc)
    site = json.loads(SITE.read_text("utf-8"))
    old = json.loads(OUT.read_text("utf-8")) if OUT.exists() else {"matches": []}
    kick = lambda m: datetime.fromisoformat(m["kickoff"]).replace(tzinfo=timezone.utc)
    keep = [m for m in old["matches"] if kick(m) > now - timedelta(hours=3)]
    known = {(m["home"], m["away"]) for m in keep}
    due = [f for f in site["fixtures"] if f["comp"] == "en.1" and "T" in f["kickoff"] and now < kick(f) <= now + WINDOW and (f["home"], f["away"]) not in known]
    fresh = []
    if due:
        days = sorted({kick(f).strftime("%Y%m%d") for f in due})
        events = [e for d in days for e in get(f"scoreboard?dates={d}").get("events", [])]
        for e in events:
            try:
                sides = {c["homeAway"]: club(c["team"]["displayName"]) for c in e["competitions"][0]["competitors"]}
                if (sides["home"], sides["away"]) not in {(f["home"], f["away"]) for f in due}:
                    continue
                sheet = elevens(get(f"summary?event={int(e['id'])}"))
                got = sheet and apply(site, sides["home"], sides["away"], sheet)
            except (KeyError, IndexError, TypeError, ValueError) as err:
                print(f"Skipped one match: {err!r}", file=sys.stderr)
                continue
            if got:
                fresh.append(got | {"seen": now.strftime("%Y-%m-%dT%H:%MZ")})
    if not fresh:
        return False
    OUT.write_text(json.dumps({"matches": keep + fresh}, ensure_ascii=False, separators=(",", ":")), "utf-8")
    led = json.loads(LEDGER.read_text("utf-8")) if LEDGER.exists() else {}
    year = int(site["season"][:4])
    for m in fresh:
        k = f"{year}|en.1|{m['home']}|{m['away']}"
        if k in led and "score" not in led[k]:
            led[k]["with_lineups"] = m["p"]
    LEDGER.write_text(json.dumps(led, indent=0, sort_keys=True, ensure_ascii=False), "utf-8")
    print("Line-ups added:", ", ".join(f"{m['home']} v {m['away']}" for m in fresh))
    return True


if __name__ == "__main__":
    try:
        new = main()
    except OSError as err:
        print(f"Line-ups not available: {err}", file=sys.stderr)
        new = False
    print("new" if new else "nothing new")
