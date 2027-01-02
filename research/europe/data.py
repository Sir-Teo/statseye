"""European cups and the leagues their clubs play in, from openfootball (CC0).

python -m research.europe.data fetch    # into .data/europe, once
python -m research.europe.data show     # what is there, and how many clubs are found in their league
"""

import argparse
import json
import re
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DATA = Path(".data/europe")
RAW = "https://raw.githubusercontent.com/openfootball/"
YEARS = range(2012, 2026)
LEAGUES = {"en.1": "ENG", "es.1": "ESP", "it.1": "ITA", "fr.1": "FRA", "de.1": "GER", "nl.1": "NED", "pt.1": "POR",
           "be.1": "BEL", "tr.1": "TUR", "at.1": "AUT", "sco.1": "SCO", "gr.1": "GRE"}  # fmt: skip
CUPS = {"cl": "Champions League", "el": "Europa League", "conf": "Conference League"}
LAND = {"MCO": "FRA"}
"""Where a club plays in the league of another country."""
MONTHS = {m: n for n, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def season(year):
    return f"{year}-{(year + 1) % 100:02}"


def fetch():
    DATA.mkdir(parents=True, exist_ok=True)
    wanted = {
        f"{c}-{y}.txt": f"{RAW}champions-league/master/{season(y)}/{c}.txt"
        for c in CUPS
        for y in YEARS
    }
    wanted |= {
        f"{k}-{y}.json": f"{RAW}football.json/master/{season(y)}/{k}.json"
        for k in LEAGUES
        for y in YEARS
    }

    def one(item):
        name, url = item
        if not (DATA / name).exists():
            try:
                with urlopen(Request(url, headers={"User-Agent": "statseye"}), timeout=60) as f:
                    (DATA / name).write_bytes(f.read())
            except HTTPError as why:
                if why.code != 404:
                    raise

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one, wanted.items()))


DAY = re.compile(r"^\s*(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[ ,]+(\w{3})[ /](\d+)(?: (\d{4}))?\s*$")
GAME = re.compile(
    r"^\s+(?:\d\d:\d\d\s+)?(\S.*?) \((\w{3})\)\s+v\s+(\S.*?) \((\w{3})\)\s+(\d+-\d+.*)$"
)


def ninety(text):
    """The score after 90 minutes: where there was more, it stands in the brackets before that at half-time."""
    first = re.match(r"(\d+)-(\d+)", text)
    told = re.search(r"a\.e\.t\. \((\d+)-(\d+)", text) or re.search(
        r"pen\. (?:\d+-\d+ a\.e\.t\. )?\((\d+)-(\d+)", text
    )
    if "pen." in text or "a.e.t" in text:
        return (int(told[1]), int(told[2])) if told else None
    return int(first[1]), int(first[2])


def cup(code, year):
    path, out, day = DATA / f"{code}-{year}.txt", [], None
    if not path.exists():
        return []
    for line in path.read_text("utf-8").splitlines():
        if m := DAY.match(line):
            month = MONTHS[m[1]]
            day = f"{date(year + (month < 7), month, int(m[2]))}"
        elif (m := GAME.match(line)) and day and (score := ninety(m[5])):
            out.append(dict(date=day, season=str(year), competition="Europe", home=m[1], away=m[3],
                            home_league=LAND.get(m[2], m[2]), away_league=LAND.get(m[4], m[4]), home_score=str(score[0]), away_score=str(score[1]),
                            neutral="", cup=code))  # fmt: skip
    return out


def league(code, year):
    path = DATA / f"{code}-{year}.json"
    if not path.exists():
        return []
    out, land = [], LEAGUES[code]
    for m in json.loads(path.read_text("utf-8"))["matches"]:
        score = m.get("score") or {}
        end = score.get("ft") if isinstance(score, dict) else score
        if end:
            out.append(dict(date=m["date"], season=str(year), competition=land, home=m["team1"], away=m["team2"],
                            home_league=land, away_league=land, home_score=str(end[0]), away_score=str(end[1]), neutral=""))  # fmt: skip
    return out


PLAIN = set("fc afc cf sc ac as ss ssc rc ogc cd ud sv tsg vfb vfl bv bsc sk fk kv krc rsc kaa club clube de do sport "
            "royale calcio futebol 1899 1909 1913 04 05 09 96 99 us ca rcd rb "
            "pae gsc as jk lask losc".split())  # fmt: skip
SAME = {"PSV": "PSV Eindhoven", "NEC": "NEC Nijmegen", "Vitesse": "SBV Vitesse", "PAE Olympiakos SFP": "Olympiakos Piraeus",
        "Atalanta": "Atalanta BC", "AZ Alkmaar": "AZ", "Stade Rennais": "Stade Rennais FC 1901", "RC Lens": "Racing Club de Lens",
        "Feyenoord": "Feyenoord Rotterdam", "FC Twente": "FC Twente '65", "Bor. Mönchengladbach": "Borussia Mönchengladbach",
        "SL Benfica": "Sport Lisboa e Benfica", "Sampdoria": "UC Sampdoria", "RC Celta": "RC Celta de Vigo",
        "Brighton & Hove Albion": "Brighton & Hove Albion FC", "West Ham United": "West Ham United FC",
        "Rayo Vallecano": "Rayo Vallecano de Madrid", "Inter": "FC Internazionale Milano", "Internazionale": "FC Internazionale Milano", "Lazio Roma": "SS Lazio",
        "Bayern München": "FC Bayern München", "Manchester City": "Manchester City FC", "Manchester United": "Manchester United FC",
        "Real Sociedad": "Real Sociedad de Fútbol", "Real Betis": "Real Betis Balompié", "FC Red Bull Salzburg": "FC Salzburg",
        "AC Milan": "AC Milan", "Milan": "AC Milan", "Sporting CP": "Sporting Clube de Portugal"}  # fmt: skip


def words(name):
    flat = (
        unicodedata.normalize("NFKD", name.replace("ø", "o"))
        .encode("ascii", "ignore")
        .decode()
        .lower()
    )
    return frozenset(re.findall(r"[a-z0-9]+", flat.replace(".", "")))


def matched(name, land, known):
    """The name of a club in its league, or its own where none or several could be meant."""
    some = known[land]
    if name in some:
        return name
    full = [n for n in some if words(n) <= words(name) or words(name) <= words(n)]
    core = [n for n in some if words(n) - PLAIN and words(n) - PLAIN == words(name) - PLAIN]
    for fits in (core, full):
        if len(fits) == 1:
            return fits[0]
    return name


def unified():
    """All seasons, with one name for each club. Gives the cup games and the league games by year."""
    raw = {y: rows(y) for y in YEARS}
    known = defaultdict(set)
    for cups, homes in raw.values():
        for g in cups + homes:
            for side in ("home", "away"):
                g[side] = SAME.get(g[side], g[side])
    for (
        _,
        homes,
    ) in raw.values():  # A league itself has written some clubs in two ways over the years.
        for g in homes:
            for side in ("home", "away"):
                known[g["home_league"]].add(g[side])
    one = {}
    for land, names in known.items():
        for n in sorted(names, key=lambda n: (-len(words(n)), n)):
            like = [
                m
                for m in one.values()
                if m[1] == land and words(m[0]) - PLAIN and words(m[0]) - PLAIN == words(n) - PLAIN
            ]
            one[n, land] = like[0] if len({x[0] for x in like}) == 1 else (n, land)
    for cups, homes in raw.values():
        for g in homes:
            for side in ("home", "away"):
                g[side] = one[g[side], g["home_league"]][0]
        for g in cups:
            for side in ("home", "away"):
                land = g[side + "_league"]
                name = matched(g[side], land, known)
                g[side] = one.get((name, land), (name, land))[0]
                if (name, land) not in one:  # It is known only from the cups.
                    known[land].add(name)
                    one[name, land] = name, land
    return raw


def rows(year):
    """Everything of one season: the cup games and the league games."""
    return [g for c in CUPS for g in cup(c, year)], [g for k in LEAGUES for g in league(k, year)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", choices=("fetch", "show"))
    if parser.parse_args().what == "fetch":
        return fetch()
    for y, (cups, homes) in unified().items():
        here, lands = (
            {(g["home"], g["home_league"]) for g in homes},
            {g["home_league"] for g in homes},
        )
        sides = {(g["home"], g["home_league"]) for g in cups}
        lost = sorted(s for s in sides if s[1] in lands and s not in here)
        print(
            y,
            dict(Counter(g["cup"] for g in cups)),
            len(homes),
            "league games;",
            len(sides),
            "clubs,",
            len(sides & here),
            "in a league;",
            "lost",
            lost[:9],
        )


if __name__ == "__main__":
    main()
