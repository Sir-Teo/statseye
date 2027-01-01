"""Small leagues of OpenLigaDB, kept by the people who play or follow them.

    python -m research.small.data fetch    # into .data/small, once
    python -m research.small.data show     # what is used, without a single forecast

Left out are test entries, leagues that an earlier study here has used, cups of a few games, and
leagues entered twice. A league goes to ``develop`` or ``test`` by a hash of its number, so which
half it is in has nothing to do with how it went.
"""

import argparse
import hashlib
import json
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

DATA = Path(".data/small")
API = "https://api.openligadb.de/"
LEAST = 20
"""Finished games that a league needs."""
SPORTS = {"Fußball": "soccer", "Frauenfußball": "soccer", "Eishockey": "ice-hockey",
          "Handball": "handball", "Basketball": "basketball", "Football": "american-football"}  # fmt: skip
"""The sport of Blend for each of theirs, and ``other`` for the rest."""
USED = re.compile(
    r"bundesliga|3\. *(fu(ß|ss)ball-?)? ?liga|hbl|premier league|primera|la ?liga|serie a|serie b|ligue|eredivisie|"
    r"primeira|s[uü]per ?lig|scottish|nfl|test", re.I,
)  # fmt: skip
"""Leagues that the Blend archive or another study holds, by what they are called. It is wide on
purpose: a small league with such a name is lost, and no used one slips in."""


def _get(path):
    for n in range(4):
        try:
            asked = Request(API + path, headers={"User-Agent": "statseye"})
            with urlopen(asked, timeout=60) as f:
                return f.read()
        except OSError:
            if n == 3:
                raise
            time.sleep(2**n)


def fetch():
    (DATA / "raw").mkdir(parents=True, exist_ok=True)
    listed = DATA / "leagues.json"
    if not listed.exists():
        listed.write_bytes(_get("getavailableleagues"))

    def one(league):
        kept = DATA / f"raw/{league['leagueId']}.json"
        if not kept.exists() and league["sport"]["sportName"] != "Test":
            name, year = (quote(str(league[k]), safe="") for k in ("leagueShortcut", "leagueSeason"))
            kept.write_bytes(_get(f"getmatchdata/{name}/{year}"))

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, json.loads(listed.read_text("utf-8"))))


def _score(match):
    """The score after normal time or else the only one that is told. None where that is unclear."""
    by = {r["resultTypeID"]: (r["pointsTeam1"], r["pointsTeam2"]) for r in match["matchResults"]
          if r["resultTypeKind"] != "HalfTime"}  # fmt: skip
    found = by.get(2, next(iter(by.values())) if len(by) == 1 else None)
    return None if found is None or None in found or min(found) < 0 else found


def rows(matches):
    """Finished games in the form that StatsEye reads, each pairing once a day."""
    out = {}
    for m in matches:
        if not m["matchIsFinished"] or not m["matchDateTime"] or (score := _score(m)) is None:
            continue
        home, away = (str(m[t]["teamId"]) for t in ("team1", "team2"))
        day = m["matchDateTime"][:10]
        if home != away and "1950" < day < "2026-12-31":
            out[day, home, away] = dict(date=day, season="1", home=home, away=away,
                                        home_score=str(score[0]), away_score=str(score[1]))  # fmt: skip
    return [out[k] for k in sorted(out)]


def leagues():
    """Each league used: its number, name, sport, half and games."""
    kept, seen = [], Counter()
    for x in sorted(json.loads((DATA / "leagues.json").read_text("utf-8")), key=lambda x: x["leagueId"]):
        path = DATA / f"raw/{x['leagueId']}.json"
        if not path.exists() or x["sport"]["sportName"] == "Test":
            continue
        games = rows(json.loads(path.read_text("utf-8")))
        keys = {(g["date"], g["home"], g["away"]) for g in games}
        again = sum(k in seen for k in keys) > len(keys) / 5
        seen.update(keys)
        # A used league still marks its games as seen, so that a copy under another name goes too.
        name = f"{x['leagueName']} {x['leagueShortcut']}"
        days = len({g["date"] for g in games})
        if USED.search(name) or again or len(games) < LEAST or days < 4:
            continue
        half = int(hashlib.sha256(str(x["leagueId"]).encode()).hexdigest(), 16) % 2
        kept.append(dict(id=x["leagueId"], name=x["leagueName"], season=x["leagueSeason"],
                         sport=SPORTS.get(x["sport"]["sportName"], "other"),
                         half=("develop", "test")[half], games=games))  # fmt: skip
    return kept


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", choices=("fetch", "show"))
    if parser.parse_args().what == "fetch":
        return fetch()
    some = leagues()
    for x in some:
        print(f"{x['half']:8} {x['id']:6} {x['sport']:18} {len(x['games']):4}  {x['name']} {x['season']}")
    print(Counter((x["half"], x["sport"]) for x in some))


if __name__ == "__main__":
    main()
