"""Real leagues for the page in the browser, so that nobody has to bring a file.

    python -m tools.leagues --into FOLDER

It writes one CSV for each league below, with this season and the two before it where there are any, in
the form that StatsEye reads. ``leagues.json`` tells of them all, and ``games.json`` holds the identity,
the start and the scores on the way of each late game, for ``tools.record``. They are as new as the
moment they were fetched. A league whose source has fallen behind is left out until it catches up.

Only sources whose licence lets anybody pass the scores on are here. The NHL's is not among them, and the
NBA season of 2026-27 is reserved by ``research/decisions.md``.
"""

import argparse
import csv
import io
import json
import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import NamedTuple
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

from research.freeze.matchday import GERMANY, NFL, _get, season_of
from statseye.gui.read import read
from statseye.gui.within import learned

from . import europe

FIELDS = "date", "season", "home", "away", "home_score", "away_score", "neutral"
LEARNED = "who", "rest", "cup"
"""The work that every visitor would otherwise wait for: the strengths, the rest of the season and a cup."""
SEASONS = 3
LONG = dict.fromkeys(("bl1", "bl2", "bl3", "pl", "ere"), 7)
"""Seasons of the soccer leagues whose sources go back so far. What is learned from seven is nearer than from three, as
``research/history`` found. The cups are learned from three of these leagues too, as that is how they were tested."""
RECENT = 60
"""Days of finished games that ``games.json`` tells of, so that a lock can go so long without a score."""
OPEN = {"source": "OpenLigaDB", "license": "ODbL 1.0"}
ENGLISH = {"source": "openfootball", "license": "CC0"}
SOCCER, HOCKEY = {"sport": "Soccer", "points": "3-1-0"}, {"sport": "Ice hockey", "points": "3-2-1-0"}
LEAGUES = {
    "bl1": {"title": "Bundesliga", **OPEN, **SOCCER},
    "pl": {"title": "Premier League", **OPEN, **SOCCER},
    "es1": {"title": "La Liga", **ENGLISH, **SOCCER},
    "it1": {"title": "Serie A", **ENGLISH, **SOCCER},
    "fr1": {"title": "Ligue 1", **ENGLISH, **SOCCER},
    "ucl": {"title": "Champions League", **OPEN, **SOCCER, "table": False, "phase": True},
    "uel": {"title": "Europa League", **OPEN, **SOCCER, "table": False, "phase": True},
    "dfb": {"title": "DFB-Pokal", **OPEN, **SOCCER, "table": False, "once": True},
    "ere": {"title": "Eredivisie", **OPEN, **SOCCER},
    "pt1": {"title": "Primeira Liga", **ENGLISH, **SOCCER},
    "ffb1": {"title": "Frauen-Bundesliga", **OPEN, **SOCCER},
    "bl2": {"title": "2. Bundesliga", **OPEN, **SOCCER},
    "en2": {"title": "Championship", **ENGLISH, **SOCCER},
    "bl3": {"title": "3. Liga", **OPEN, **SOCCER},
    "rln": {"title": "Regionalliga Nord", **OPEN, **SOCCER},
    "rlno": {"title": "Regionalliga Nordost", **OPEN, **SOCCER},
    "ol1": {"title": "Oberliga Niederrhein", **OPEN, **SOCCER},
    "world": {"title": "National teams", "source": "martj42/international_results", "license": "CC0",
              **SOCCER, "table": False},
    "nfl": {"title": "NFL", "source": "nflverse", "license": "CC BY 4.0", "sport": "American football",
            "points": "2-1-0", "regular": 17},
    "del": {"title": "DEL", **OPEN, **HOCKEY, "regular": 52, "note":
            "Scores and chances are for 60 minutes. A win after that gives two points and a loss one. To come, each side is as likely to win it."},
}  # fmt: skip
"""``table`` is false where no season with one table is being played. ``regular`` is how many games each side
has in the table, where the source has the play-offs in the same season. ``once`` is for a cup of single games, and
``phase`` for one with a league phase of 36 sides before its ties."""
ASKED = {
    **{k: {y: k for y in range(2020, 2027)} for k in ("bl1", "bl2", "bl3")}, "dfb": {y: "dfb" for y in (2024, 2025, 2026)},
    "del": {2025: "del", 2026: "del"},
    "ffb1": {2024: "fbl1", 2025: "fbl1", 2026: "ffb1"},
    "ucl": {2024: "ucl24", 2025: "ucl", 2026: "ucl"}, "uel": {2024: "uel24", 2026: "uel2026"},
    "pl": {2026: "pl"}, "ere": {2026: "ere"}, "rln": {2026: "rln"}, "rlno": {2026: "rlno"},
    "ol1": {2026: "OL1"},
}  # fmt: skip
"""What OpenLigaDB calls each season. Its users enter them by hand, so there is no rule to it. Where a
year is missing here, the name of the last one is tried if it is a later one. The DEL of 2024 is left out on
purpose, as its scores have overtime in them and those of the other years do not."""
FOOTBALL = "https://raw.githubusercontent.com/openfootball/football.json/master/{}/{}.json"
CODES = {"pl": "en.1", "ere": "nl.1", "es1": "es.1", "it1": "it.1", "fr1": "fr.1", "pt1": "pt.1", "en2": "en.2"}
WORLD = "https://raw.githubusercontent.com/martj42/international_results/master/results.csv"
CLUBS = dict(
    part.split("=")
    for part in (
        "AC Mailand=AC Milan|AEK Athen=AEK Athens|Ajax Amsterdam=Ajax|AFC Ajax=Ajax|AFC Bournemouth=Bournemouth|"
        "AS Rom=Roma|Atalanta Bergamo=Atalanta|Atletico Madrid=Atlético Madrid|BSC Young Boys=Young Boys|"
        "Benfica Lissabon=Benfica|SL Benfica=Benfica|Besiktas Istanbul=Beşiktaş|Celtic Glasgow=Celtic|"
        "Como 1907=Como|Crystal Palace FC=Crystal Palace|Dynamo Kiew=Dynamo Kyiv|Chelsea FC=Chelsea|"
        "FC Arsenal=Arsenal|FC Barcelona=Barcelona|FC Bologna=Bologna|FC Brügge=Club Brugge|FC Girona=Girona|"
        "FC Kopenhagen=Copenhagen|FC Liverpool=Liverpool|FC Porto=Porto|FC Red Bull Salzburg=RB Salzburg|"
        "FC Twente Enschede=Twente|FC Villareal=Villarreal|Villarreal CF=Villarreal|FCSB Bukarest=FCSB|"
        "FK Bodö/Glimt=Bodø/Glimt|Fenerbahçe SK=Fenerbahçe|Ferencváros Budapest=Ferencváros|"
        "Feyenoord Rotterdam=Feyenoord|Galatasaray Istanbul=Galatasaray|Glasgow Rangers=Rangers|"
        "Hapoel Beer Scheva=Hapoel Be'er Sheva|Inter Mailand=Inter Milan|Jagiellonia Bialystok=Jagiellonia|"
        "Juventus Turin=Juventus|Lazio Rom=Lazio|Lille OSC=Lille|OSC Lille=Lille|Manchester United FC=Manchester United|"
        "Newcastle United FC=Newcastle United|OFI Kreta=OFI Crete|OGC Nizza=Nice|Olympiakos Piräus=Olympiacos|"
        "Olympique Lyon=Lyon|Olympique Marseille=Marseille|Omonia Nikosia=Omonia|PAOK Saloniki=PAOK|"
        "Paris Saint-Germain=Paris Saint-Germain|Paris St. Germain=Paris Saint-Germain|RC Lens=Lens|"
        "RSC Anderlecht=Anderlecht|Rigas Futbola Skola=RFS|Roter Stern Belgrad=Red Star Belgrade|"
        "SK Puntigamer Sturm Graz=Sturm Graz|SSC Napoli=Napoli|SSC Neapel=Napoli|Schachtjor Donezk=Shakhtar Donetsk|"
        "Slavia Prag=Slavia Prague|Sparta Prag=Sparta Prague|Sporting Braga=Braga|Stade Brest=Brest|"
        "Stade Rennes=Rennes|Sunderland AFC=Sunderland|Tottenham Hotspur FC=Tottenham Hotspur|"
        "Viktoria Pilsen=Viktoria Plzeň|Everton FC=Everton|Fulham FC=Fulham|Brentford F.C.=Brentford"
    ).split("|")
)
"""One name for each club of other countries, which OpenLigaDB has under several and in German."""
CUPS = "ucl", "uel"
ATHLETIC = 1135, "Athletic Bilbao"
"""The number that Athletic Club had at OpenLigaDB until the season of 2025. It has been Ajax since."""
WRONG = {
    ("2020-11-28", "Jahn Regensburg", "Würzburger Kickers"): ((2, 0), (2, 1)),
    ("2025-02-22", "Hannover 96", "SC Paderborn 07"): ((0, 0), (1, 1)),
    ("2025-05-18", "Eintracht Braunschweig", "1. FC Nürnberg"): ((0, 4), (1, 4)),
    ("2024-10-02", "Sturm Graz", "Club Brugge"): ((2, 1), (0, 1)),
    ("2025-03-04", "Real Madrid", "Atlético Madrid"): ((1, 0), (2, 1)),
    ("2026-01-20", "FK Kairat", "Club Brugge"): ((0, 0), (1, 4)),
    ("2026-01-21", "Chelsea", "Paphos FC"): ((0, 0), (1, 0)),
    ("2026-01-21", "Marseille", "Liverpool"): ((0, 0), (0, 3)),
    # These went on after 90 minutes, and the source has the last score of all.
    ("2025-02-20", "Bodø/Glimt", "Twente"): ((5, 2), (3, 2)),
    ("2025-02-20", "Ajax", "Union Saint-Gilloise"): ((1, 2), (0, 2)),
    ("2025-03-11", "Liverpool", "Paris Saint-Germain"): ((1, 5), (0, 1)),
    ("2025-03-12", "Atlético Madrid", "Real Madrid"): ((3, 4), (1, 0)),
    ("2025-03-13", "Rangers", "Fenerbahçe"): ((3, 4), (0, 2)),
    ("2025-04-17", "Lazio", "Bodø/Glimt"): ((5, 4), (2, 0)),
    ("2025-04-17", "Manchester United", "Lyon"): ((5, 4), (2, 2)),
}
"""Scores that OpenLigaDB had wrong on 2 January 2027, and those after 90 minutes by openfootball
(CC0), with which all others since 2020 agree that it has of these cups, the first two
divisions, the Premier League and the Eredivisie. One that is put right at the source is left alone."""
POKAL = "bl1", "bl2", "bl3"
"""The leagues that the German Cup is told from, see ``research/pokal``."""
ABROAD = "pl", *CUPS
TEAMS = dict(
    part.split(" ", 1)
    for part in (
        "ARI Arizona Cardinals|ATL Atlanta Falcons|BAL Baltimore Ravens|BUF Buffalo Bills|"
        "CAR Carolina Panthers|CHI Chicago Bears|CIN Cincinnati Bengals|CLE Cleveland Browns|"
        "DAL Dallas Cowboys|DEN Denver Broncos|DET Detroit Lions|GB Green Bay Packers|"
        "HOU Houston Texans|IND Indianapolis Colts|JAX Jacksonville Jaguars|KC Kansas City Chiefs|"
        "LA Los Angeles Rams|LAC Los Angeles Chargers|LV Las Vegas Raiders|MIA Miami Dolphins|"
        "MIN Minnesota Vikings|NE New England Patriots|NO New Orleans Saints|NYG New York Giants|"
        "NYJ New York Jets|PHI Philadelphia Eagles|PIT Pittsburgh Steelers|SEA Seattle Seahawks|"
        "SF San Francisco 49ers|TB Tampa Bay Buccaneers|TEN Tennessee Titans|WAS Washington Commanders|"
        "OAK Las Vegas Raiders|SD Los Angeles Chargers|STL Los Angeles Rams"  # Where they played before.
    ).split("|")
)




class Game(NamedTuple):
    id: str
    """What the source calls it, which stays when it is moved."""
    start: str
    """In UTC, as 2027-01-08T19:30:00Z, or nothing where only the day is known."""
    date: str
    season: int
    home: str
    away: str
    home_score: int | str
    away_score: int | str
    neutral: int = 0
    stages: tuple[tuple[int, int], ...] = ()
    """The score at half-time, or after each period but the last."""
    after: str = ""
    """Who won after a level game, home or away, where that gives points."""


def nfl_games(text: str, since: int) -> list[Game]:
    """Each game from the season ``since`` on, with the teams' full names."""
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        if int(r["season"]) < since:
            continue
        start = ""
        if at := r.get("gametime"):
            there = datetime.fromisoformat(f"{r['gameday']}T{at}").replace(tzinfo=ZoneInfo("America/New_York"))
            start = f"{there.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}"
        out.append(Game(r["game_id"], start, r["gameday"], int(r["season"]), TEAMS[r["home_team"]],
                        TEAMS[r["away_team"]], r["home_score"], r["away_score"],
                        int(r["location"] == "Neutral")))  # fmt: skip
    return sorted(out, key=lambda g: g[2:6])


def open_games(seasons: dict[int, list[dict]], once: bool = False) -> list[Game]:
    """The games of OpenLigaDB, scored after normal time. A side has the name of its newest season. Where
    the scores entered for a game contradict each other it has none.

    ``once`` is for a cup in which each tie is a single game. Extra time then means that it was level, and where
    the source has the final score in the place of that after 90 minutes, this is put right."""
    names = {m[t]["teamId"]: m[t]["teamName"].strip()
             for y in sorted(seasons) for m in seasons[y] for t in ("team1", "team2") if m[t]["teamName"]}  # fmt: skip
    out = []
    for year, matches in seasons.items():
        for m in matches:
            if not m["matchDateTime"] or not {m["team1"]["teamId"], m["team2"]["teamId"]} <= names.keys():
                continue
            told = [(r["resultTypeKind"], r["resultOrderID"], r["pointsTeam1"], r["pointsTeam2"])
                    for r in m["matchResults"] if r["pointsTeam1"] is not None and r["pointsTeam2"] is not None]  # fmt: skip
            ends = {t[2:] for t in told if t[0] == "After90Minutes"}
            end = ends.pop() if m["matchIsFinished"] and len(ends) == 1 else ("", "")
            if once and end != ("", "") and {t[0] for t in told} & {"AfterExtraTime", "AfterPenalties"}:
                # The side that lost in extra time had at most as many as it ended with.
                least = min(x for t in told if t[0] in ("After90Minutes", "AfterExtraTime") for x in t[2:])
                end = end if end[0] == end[1] else (least, least)
            stages = tuple(dict.fromkeys(t[1:] for t in sorted(told) if t[0] == "HalfTime"))
            stages = tuple((a, b) for _, a, b in stages)
            if end == ("", "") or len({t[1] for t in told if t[0] == "HalfTime"}) != len(stages):
                stages = ()
            if any(x > y for one, two in zip(stages, (*stages[1:], end), strict=False) if two != ("", "")
                   for x, y in zip(one, two, strict=True)):  # fmt: skip
                stages = ()  # Nobody loses a goal, so one of these was entered wrong.
            home, away = (names[m[t]["teamId"]] for t in ("team1", "team2"))
            later = [x > y for kind, _, x, y in told if kind in ("AfterExtraTime", "AfterPenalties") and x != y]
            after = ("home" if later[0] else "away") if len(set(later)) == 1 and end != ("", "") and end[0] == end[1] else ""
            if home != away:
                out.append(Game(str(m["matchID"]), m.get("matchDateTimeUTC") or "", m["matchDateTime"][:10],
                                year, home, away, *end, 0, stages, after))  # fmt: skip
    return sorted(out, key=lambda g: g[2:6])


def football_games(told: dict, year: int) -> list[Game]:
    """The games of one season of football.json."""
    out = []
    for m in told["matches"]:
        score = m.get("score") or {}
        score = score if isinstance(score, dict) else {"ft": score}
        end, half = score.get("ft") or ("", ""), score.get("ht")
        out.append(Game(f"{year} {m['team1']} {m['team2']}", "", m["date"], year, m["team1"], m["team2"],
                        *end, 0, (tuple(half),) if half and end != ("", "") else ()))  # fmt: skip
    return out


def world_games(text: str, since: date) -> list[Game]:
    return [
        Game(f"{r['date']} {r['home_team']} {r['away_team']}", "", r["date"], int(r["date"][:4]), r["home_team"],
             r["away_team"], int(r["home_score"]), int(r["away_score"]), int(r["neutral"] == "TRUE"))
        for r in csv.DictReader(io.StringIO(text))
        if r["date"] >= f"{since}" and r["home_score"].isdigit() and r["away_score"].isdigit()
    ]  # fmt: skip


def _words(name: str) -> frozenset[str]:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return frozenset(re.findall(r"[a-z]+", plain.replace(".", ""))) - set("fc afc sc sv cf bv cv rotterdam sbv rkc ca".split())


def same(older: Iterable[str], newer: Iterable[str]) -> dict[str, str]:
    """Which older name is which newer one, where one holds all words of the other and no second does."""
    out, newer = {}, list(newer)
    for name in older:
        fits = [n for n in newer if _words(n) and _words(name) and
                (_words(n) <= _words(name) or _words(name) <= _words(n))]  # fmt: skip
        if len(fits) == 1:
            out[name] = fits[0]
    twice = {n for n, k in Counter(out.values()).items() if k > 1}
    return {a: b for a, b in out.items() if b not in twice}


def joined(older: list[Game], newer: list[Game]) -> list[Game]:
    """Two sources of one league under the names of the newer. The older may spell a club in another way each season, so
    they are gone through one by one, from the last. A club that is not in the newer has its last name in the older."""
    out, had = [], {n for g in newer for n in g[4:6]}
    for year in sorted({g.season for g in older}, reverse=True):
        some = [g for g in older if g.season == year]
        here = {n for g in some for n in g[4:6]}
        names = same(here - had, had - here)
        out = [g._replace(home=names.get(g.home, g.home), away=names.get(g.away, g.away)) for g in some] + out
        had |= {names.get(n, n) for n in here}
    return out + newer


def tidy(games: list[Game], today: date) -> tuple[list[Game], int] | None:
    """The games without those that should be over and have no score, and how many these are. Nothing where
    they are so many that the source has stopped."""
    now = max((g.season for g in games), default=0)
    games = [g for g in games if g.home_score != "" or g.season >= now - 1]  # Nobody waits for what never was.
    over = [g for g in games if g.home_score == "" and g.date < f"{today}"]
    season = [g for g in games if g.home_score != "" and g.season == max(x.season for x in games)]
    if len(over) > max(3, len(season) / 8):
        return None
    once = {(g.date, g.home, g.away): g for g in games if g not in set(over)}
    return sorted(once.values(), key=lambda g: g[2:6]), len(over)


def written(games: Iterable[Game], after: bool = False) -> str:
    """The games as a file, with who won ``after`` a level game where that is asked for."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow((*FIELDS, "after_level") if after else FIELDS)
    writer.writerows((*g[2:9], g.after) if after else g[2:9] for g in games)
    return out.getvalue()


def righted(g: Game) -> Game:
    """The game with its score as in ``WRONG``, if it is there and the source still has the wrong one."""
    was, now = WRONG.get((g.date, g.home, g.away), (None, None))
    return g._replace(home_score=now[0], away_score=now[1], stages=()) if was == (g.home_score, g.away_score) else g


def recent(games: list[Game]) -> list[Game]:
    """Those of the last ``SEASONS``."""
    now = max((g.season for g in games), default=0)
    return [g for g in games if g.season > now - SEASONS]


def _league(league: str, today: date) -> list[Game]:
    now = season_of(today)
    years = range(now - LONG.get(league, SEASONS) + 1, now + 1)
    if league == "nfl":
        return nfl_games(_get(NFL).decode("utf-8-sig"), years[0])
    if league == "world":
        return world_games(_get(WORLD).decode("utf-8"), today - timedelta(days=365 * SEASONS))
    asked, code = ASKED.get(league, {}), CODES.get(league)
    last = asked.get(max(asked)) if asked else None
    known = {y: asked.get(y, last if y > max(asked) else None) for y in years} if asked else {}
    seasons = {y: json.loads(_get(f"{GERMANY}{name}/{y}")) for y, name in known.items() if name}
    if league in CUPS:
        for m in (m for y, some in seasons.items() if y < 2026 for m in some):
            for side in ("team1", "team2"):
                if m[side]["teamId"] == ATHLETIC[0]:
                    m[side]["teamName"] = ATHLETIC[1]
    newer = open_games(seasons, LEAGUES[league].get("once", False))
    if league in ABROAD:
        newer = [g._replace(home=CLUBS.get(g.home, g.home), away=CLUBS.get(g.away, g.away)) for g in newer]
    newer = [righted(g) for g in newer]
    if league in (*CUPS, "dfb"):  # Only finals are played so late, and always on neutral ground.
        newer = [g._replace(neutral=1) if "05-15" <= g.date[5:] <= "06-30" else g for g in newer]
    if not code:
        return newer
    older = [g for y in years if not known.get(y)
             for g in football_games(json.loads(_get(FOOTBALL.format(f"{y}-{(y + 1) % 100:02}", code))), y)]  # fmt: skip
    return joined(older, newer) if newer else older


def _home(code: str, today: date) -> list[Game]:
    """A league that is only learned from. Its newest season may not be there yet."""
    out, now = [], season_of(today)
    for y in range(now - SEASONS + 1, now + 1):
        try:
            out += football_games(json.loads(_get(FOOTBALL.format(f"{y}-{(y + 1) % 100:02}", code), 1)), y)
        except HTTPError as why:
            if why.code != 404:
                raise
    return out


def fetch(today: date) -> tuple[dict[str, tuple[list[Game], int]], dict[str, list[Game]]]:
    """The games of each league that is up to date, and how many were left out as they have no score. And
    the games of each country's league that the European cups are told from, old or not."""
    with ThreadPoolExecutor(6) as pool:
        raw = dict(zip(LEAGUES, pool.map(lambda k: _league(k, today), LEAGUES), strict=True))
        more = dict(zip(europe.MORE.values(), pool.map(lambda k: _home(k, today), europe.MORE), strict=True))
    got = {k: tidy(v, today) for k, v in raw.items()}
    for league in (k for k, v in got.items() if v is None):
        print(f"{LEAGUES[league]['title']} is left out: its source has fallen behind")
    return {k: v for k, v in got.items() if v}, {land: recent(raw[k]) for k, land in europe.HOME.items()} | more


def _heard(homes: dict[str, list[Game]], today: date) -> str:
    """What the page says of a cup that was learned with the clubs' leagues."""
    last = {land: max(g.date for g in games if g.home_score != "") for land, games in homes.items()}
    old = sorted(x for x, day in last.items() if day < f"{today - timedelta(days=45)}")
    said = f"These forecasts also learn from the national leagues of {len(homes)} countr{'y' if len(homes) == 1 else 'ies'}."
    if old:
        said += f" For {len(old)} of them no scores of the last weeks are known."
    return said + " Check forecasts uses the games of this competition alone."


def told(files: dict[str, str], lost: dict[str, int] | None = None) -> list[dict]:
    """What the page shows of each league before it is opened."""
    out = []
    for league, text in files.items():
        rows = list(csv.DictReader(io.StringIO(text)))
        over = [r["date"] for r in rows if r["home_score"] != ""]
        now = max(r["season"] for r in rows)
        sides = Counter(s for r in rows if r["season"] == now for s in (r["home"], r["away"]))
        # Once play-offs are in the file their games are no part of a table, and there is none to play out.
        off = max(sides.values()) > LEAGUES[league].get("regular", math.inf)
        ahead = len(over) < len(rows) and LEAGUES[league].get("table", True) and not off
        out.append({"id": league, **LEAGUES[league], "through": max(over), "lost": (lost or {}).get(league, 0),
                    "table": LEAGUES[league].get("table", True) and not off,
                    "learned": [w for w in LEARNED if ahead or w != "rest"]})  # fmt: skip
    return out


POKAL_NOTE = (
    "Chances are for 90 minutes. After a draw there is extra time. These forecasts also learn from the first three "
    "divisions. Check forecasts uses the games of this competition alone."
)


def pokal_rows(cup: list[Game], divisions: dict[str, list[Game]]) -> list[dict]:
    """The German Cup with the leagues of its clubs. Those of no league here are below the third division."""
    where = {(g.season, s): k for k, games in divisions.items() for g in games for s in (g.home, g.away)}
    title, out = LEAGUES["dfb"]["title"], []
    for what, games in {title: cup, **divisions}.items():
        for g in games:
            if what == title or g.home_score != "":
                out.append(dict(zip(FIELDS, map(str, g[2:9]), strict=True)) | {"competition": what} | {
                    f"{side}_league": where.get((g.season, name), "below")
                    for side, name in (("home", g.home), ("away", g.away))})  # fmt: skip
    return sorted(out, key=lambda r: (r["date"], r["competition"], r["home"]))


def _learn(league: str, title: str, what: str, text: str, more: list[dict]) -> tuple[str, bytes]:
    if more:
        return f"{league}-{what}.bin", learned(what, more, title)
    return f"{league}-{what}.bin", learned(what, read(text.encode(), title).rows)


def known(files: dict[str, str], more: dict[str, list[dict]] | None = None) -> dict[str, bytes]:
    """What was learned of each league, so that its forecasts are there at once. Those in ``more`` are learned
    from the rows there, which hold other competitions too."""
    work = [(x["id"], x["title"], what, files[x["id"]], (more or {}).get(x["id"], []))
            for x in told(files) for what in x["learned"]]  # fmt: skip
    work.sort(key=lambda w: -len(w[4]))  # The long ones first, so that none is waited for alone.
    with ProcessPoolExecutor(4) as pool:
        return dict(pool.map(_learn, *zip(*work, strict=True)))


def save(folder: Path, got: dict[str, tuple[list[Game], int]], today: date,
         homes: dict[str, list[Game]] | None = None) -> list[dict]:  # fmt: skip
    """Write the files of the leagues, and what was learned of each. Gives what the page shows of them.
    With ``homes`` the European cups are learned from them too."""
    folder.mkdir(parents=True, exist_ok=True)
    files = {k: written(games, LEAGUES[k]["points"].count("-") == 3) for k, (games, _) in got.items()}
    for league, text in files.items():
        (folder / f"{league}.csv").write_text(text, encoding="utf-8", newline="")
    more = {}
    if homes and (cups := {LEAGUES[k]["title"]: got[k][0] for k in CUPS if k in got}):
        more = dict.fromkeys((k for k in CUPS if k in got), europe.rows(cups, homes))
    if "dfb" in got and all(k in got for k in POKAL):
        more["dfb"] = pokal_rows(got["dfb"][0], {k: recent(got[k][0]) for k in POKAL})
    for name, raw in known(files, more).items():
        (folder / name).write_bytes(raw)
    some = told(files, {k: n for k, (_, n) in got.items()})
    if homes:
        some = [x | {"note": _heard(homes, today)} if x["id"] in CUPS else x for x in some]
    if "dfb" in more:
        some = [x | {"note": POKAL_NOTE} if x["id"] == "dfb" else x for x in some]
    since = f"{today - timedelta(days=RECENT)}"
    late = {k: [g for g in games if g.date >= since] for k, (games, _) in got.items()}
    for name, what in (("leagues", some), ("games", late)):
        (folder / f"{name}.json").write_text(json.dumps(what, ensure_ascii=False), encoding="utf-8")
    return some


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--into", type=Path, required=True, metavar="FOLDER")
    today = datetime.now(UTC).date()
    got, homes = fetch(today)
    for league in save(parser.parse_args(argv).into, got, today, homes):
        print(f"{league['title']}, results through {league['through']}"
              + (f", {league['lost']} games without a score left out" if league["lost"] else ""))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
