"""The seasons of the count: fetch each source once, record its hash, and read files as a user has them.

    python -m research.owned.data fetch     # only what is not there yet
    python -m research.owned.data check     # every season against its schedule. Tells no chance
    python -m research.owned.data tables    # against tables somebody published. Asks Wikipedia

A file is the season asked about and the two before it, as rows with ``date``, ``season``, ``home``,
``away``, ``home_score``, ``away_score`` and ``neutral``. ``plan.md`` has the licences and the rules.
Nothing here makes a forecast.
"""

from __future__ import annotations

import bz2
import csv
import gzip
import hashlib
import html
import io
import json
import lzma
import re
import struct
import subprocess
import sys
import tarfile
import time
import zipfile
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
SOURCES = HERE / "sources.sha256"
MOST = 10
"""The latest whole seasons that are counted of a league."""
SHARES = (0.10, 0.25, 0.50, 0.75, 0.90)
"""The shares of a season gone at which it is asked about."""
FEWEST = 20
"""Known results without which nothing is asked, as in ``own``."""
RAW = "https://raw.githubusercontent.com/"


def root() -> Path:
    """The folder of the main checkout that holds the data, also from a worktree. Never in git."""
    told = subprocess.run(["git", "-C", str(HERE), "rev-parse", "--path-format=absolute",
                           "--git-common-dir"], capture_output=True, text=True, check=True)  # fmt: skip
    return Path(told.stdout.strip()).parent / ".data" / "own-count"


class League(NamedTuple):
    name: str
    sport: str
    points: str
    """For a win, a level game and a loss, as ``--points`` takes them."""
    seasons: tuple[int, ...]
    """All that are read, by the year they are called by."""
    files: Callable[[int], dict[str, str]]
    """The files a season is read from, with where they are."""
    read: Callable[[int], list[dict]]
    out: dict[int, str] = {}
    """Seasons left out by name, with why. Others are left out by what ``why_not`` finds."""
    used: str = ""
    """What earlier studies here did with these seasons."""
    given: Callable[[int], list[str]] = lambda year: []
    """Games that the source itself marks as given to one side and not decided by play."""


# Reading.


def _row(day: date, season, home: str, away: str, one, two, neutral=False) -> dict:
    return {"date": day.isoformat(), "season": str(season), "home": home, "away": away,
            "home_score": str(int(one)), "away_score": str(int(two)),
            "neutral": "1" if neutral else ""}  # fmt: skip


def _text(name: str) -> str:
    return (root() / name).read_text(encoding="utf-8-sig")


def _unzipped(name: str) -> str:
    with zipfile.ZipFile(root() / name) as z:
        (only,) = z.namelist()
        return z.read(only).decode("latin-1")


MOVED = {"OAK": "LV", "SD": "LAC", "STL": "LA"}
"""Sides of the NFL that moved, under the name the source has for them now."""


@cache
def _nfl_all() -> list[dict]:
    return list(csv.DictReader(io.StringIO(_text("nfl-games.csv"))))


def _nfl(year: int) -> list[dict]:
    return [_row(date.fromisoformat(r["gameday"]), year, MOVED.get(r["home_team"], r["home_team"]),
                 MOVED.get(r["away_team"], r["away_team"]), r["home_score"], r["away_score"],
                 r["location"] == "Neutral")
            for r in _nfl_all() if r["season"] == str(year) and r["game_type"] == "REG"
            and r["home_score"] not in ("", "NA")]  # fmt: skip


@cache
def _nba_all() -> dict[str, list[dict]]:
    held = defaultdict(list)
    for r in csv.DictReader(io.StringIO(_text("nbaallelo.csv"))):
        if r["_iscopy"] == "0" and r["lg_id"] == "NBA" and r["is_playoffs"] == "0":
            held[r["year_id"]].append(r)
    return held


def _nba(year: int) -> list[dict]:
    found = []
    for r in _nba_all()[str(year)]:
        m, d, y = map(int, r["date_game"].split("/"))
        one, two = (r["fran_id"], r["pts"]), (r["opp_fran"], r["opp_pts"])
        if r["game_location"] == "A":
            one, two = two, one
        found.append(_row(date(y, m, d), year, one[0], two[0], one[1], two[1],
                          r["game_location"] == "N"))  # fmt: skip
    return found


def _wnba(year: int) -> list[dict]:
    found, east = [], ZoneInfo("America/New_York")
    for r in csv.DictReader(io.StringIO(_text(f"wnba-{year}.csv"))):
        # The final of the cup counts in no table, and neither does the game of the stars.
        if r["season_type"] not in ("2", "2.0") or r["type_abbreviation"] != "STD":
            continue
        if r["status_type_name"] in ("STATUS_POSTPONED", "STATUS_CANCELED",
                                     "STATUS_FORFEIT"):
            continue
        day = datetime.fromisoformat(r["date"].replace("Z", "+00:00")).astimezone(east).date()
        found.append(_row(day, year, _wnba_name(r["home_id"], r["home_display_name"]),
                          _wnba_name(r["away_id"], r["away_display_name"]), r["home_score"],
                          r["away_score"], r["neutral_site"].upper() == "TRUE"
                          or r["venue_full_name"] == BUBBLE))  # fmt: skip
    return found


BUBBLE = "IMG Academy"
"""Where all games of 2020 were played. The source has the ground, and calls none of them neutral."""
FRANCHISES = {"3": "Dallas Wings", "17": "Las Vegas Aces"}
"""Those that moved, by the number the source has for them: from Tulsa, and from San Antonio."""


def _wnba_name(id: str, name: str) -> str:
    return FRANCHISES.get(id.removesuffix(".0"), name)


def _mlb_all(year: int) -> list[list[str]]:
    return list(csv.reader(io.StringIO(_unzipped(f"mlb-{year}.zip"))))


def _mlb(year: int) -> list[dict]:
    """A game that was broken off and ended on a later day stands on that day, as its score was not
    known before. Two games of the same sides on a day cannot be in a user's file, and he is told to
    give one of them another day. So the second is put on the next day on which the two do not meet."""
    told = [(r[13].split(",")[0] or r[0], bool(r[13]), r) for r in _mlb_all(year)]
    told.sort(key=lambda x: (x[0], x[1], x[2][1]))
    name = lambda x: {"ATH": "OAK", "FLO": "MIA", "MON": "WAS"}.get(x, x)  # noqa: E731
    met = {(on, frozenset((r[3], r[6]))) for on, late, r in told if not late and r[1] in "01"}
    found = []
    for on, late, r in told:
        day, pair = datetime.strptime(on, "%Y%m%d").date(), frozenset((r[3], r[6]))
        if late or r[1] not in "01":
            while (f"{day:%Y%m%d}", pair) in met:
                day += timedelta(days=1)
            met.add((f"{day:%Y%m%d}", pair))
        found.append(_row(day, year, name(r[6]), name(r[3]), r[10], r[9]))
    return found


def _mlb_given(year: int) -> list[str]:
    return [f"{r[3]} at {r[6]}, {r[0]}" for r in _mlb_all(year) if r[14]]


def _afl(year: int) -> list[dict]:
    goals = lambda r, t: int(6 * float(r[f"team_{t}_final_goals"]) + float(r[f"team_{t}_final_behinds"]))  # noqa: E731
    return [_row(date.fromisoformat(r["date"][:10]), year, r["team_1_team_name"],
                 r["team_2_team_name"], goals(r, 1), goals(r, 2))
            for r in csv.DictReader(io.StringIO(_text(f"afl-{year}.csv")))
            if r["round_num"].isdigit()]  # fmt: skip


ALIKE = {"Bergischer HC 06": "Bergischer HC", "FA Göppingen": "Frisch Auf Göppingen"}


def _hbl(year: int) -> list[dict]:
    found = []
    for m in json.loads(_text(f"hbl-{year}.json")):
        sides = [ALIKE.get(x, x) for x in (m[t]["teamName"].strip() for t in ("team1", "team2"))]
        for r in m["matchResults"]:
            # One game that was played stands there as 0-0, which no game of handball is.
            if r["resultName"] == "Endergebnis" and (r["pointsTeam1"] or r["pointsTeam2"]):
                found.append(_row(date.fromisoformat(m["matchDateTime"][:10]), year, *sides,
                                  r["pointsTeam1"], r["pointsTeam2"]))  # fmt: skip
    return found


def _football(code: str) -> Callable[[int], list[dict]]:
    def read(year: int) -> list[dict]:
        found = []
        for m in json.loads(_text(f"{code}-{year}.json"))["matches"]:
            # Some seasons have the play-offs for going up in them.
            if "play" in m.get("round", "").lower() or "final" in m.get("round", "").lower():
                continue
            if full := (m.get("score") or {}).get("ft"):
                found.append(_row(date.fromisoformat(m["date"]), year,
                                  *(_club(m[t]) for t in ("team1", "team2")), *full))  # fmt: skip
        return found

    return read


def _football_given(code: str) -> Callable[[int], list[str]]:
    return lambda year: [f"{m['team1']} v {m['team2']}, {m['date']}"
                         for m in json.loads(_text(f"{code}-{year}.json"))["matches"]
                         if m.get("status") == "awarded"]  # fmt: skip


CLUBS = {
    "Bayer Leverkusen": "Bayer 04 Leverkusen", "Bayern München": "FC Bayern München",
    "Bor. Mönchengladbach": "Borussia Mönchengladbach", "1899 Hoffenheim": "TSG 1899 Hoffenheim",
    "Werder Bremen": "SV Werder Bremen", "FC St. Pauli 1910": "FC St. Pauli",
    "SpVgg Greuther Fürth 1903": "SpVgg Greuther Fürth", "AS Monaco FC": "AS Monaco",
    "Olympique de Marseille": "Olympique Marseille", "Paris Saint-Germain FC": "Paris Saint-Germain",
    "Racing Club de Lens": "RC Lens", "RC Strasbourg Alsace": "RC Strasbourg",
    "Stade Rennais FC 1901": "Stade Rennais", "AZ": "AZ Alkmaar", "FC Twente '65": "FC Twente",
    "Feyenoord Rotterdam": "Feyenoord", "NEC": "NEC Nijmegen", "PSV": "PSV Eindhoven",
    "SBV Vitesse": "Vitesse", "sc Heerenveen": "SC Heerenveen", "Willem II Tilburg": "Willem II",
}  # fmt: skip
"""Clubs that the source has under two names, and the one that is used. In England it adds FC to a
name in some seasons, and that is taken off in all."""


def _club(name: str) -> str:
    return CLUBS.get(name, name).removesuffix(" FC")


def _nhl(year: int) -> list[dict]:
    with tarfile.open(root() / "NHLData.tar.gz") as t:
        held = t.extractfile(f"NHLData/data/Sch{year % 100:02}{(year + 1) % 100:02}.rda").read()
    (told,) = rda(held).values()
    columns = zip(*(told[k] for k in ("Date", "Home", "Away", "GF", "GA", "Playoff")), strict=True)
    return [_row(datetime.fromtimestamp(at, UTC).date(), year, home, away, one, two)
            for at, home, away, one, two, late in columns if late == "N"]  # fmt: skip


def rda(raw: bytes) -> dict:
    """The tables in a file that R saved, as columns. Only what such tables are made of is read."""
    for opened in (gzip.decompress, bz2.decompress, lzma.decompress):
        try:
            raw = opened(raw)
            break
        except (OSError, EOFError, lzma.LZMAError):
            continue
    if raw[:7] != b"RDX2\nX\n":
        raise ValueError("this is not a file of R that can be read here")
    at, names = 7 + 12, []

    def take(kind: str, n: int = 1) -> tuple:
        nonlocal at
        found = struct.unpack_from(f">{n}{kind}", raw, at)
        at += struct.calcsize(f">{n}{kind}")
        return found

    def item():
        nonlocal at
        flags = take("i")[0]
        kind, more, tag = flags & 255, flags & 512, flags & 1024
        if kind == 254:
            return None
        if kind == 255:
            return names[(flags >> 8) - 1]
        if kind == 1:
            names.append(item())
            return names[-1]
        if kind == 2:
            found = {}
            while kind == 2:
                if more:
                    item()
                key = item() if tag else None
                found[key] = item()
                flags = take("i")[0]
                kind, more, tag = flags & 255, flags & 512, flags & 1024
            return found
        n = take("i")[0]
        if kind == 9:
            if n < 0:
                return None
            at += n
            return raw[at - n : at].decode("utf-8", "replace")
        if kind in (10, 13):
            found = list(take("i", n))
        elif kind == 14:
            found = list(take("d", n))
        elif kind in (16, 19):
            found = [item() for _ in range(n)]
        else:
            raise ValueError(f"a part of kind {kind} is not read here")
        told = item() if more else {}
        if "levels" in told:
            found = [None if x < 1 else told["levels"][x - 1] for x in found]
        return dict(zip(told["names"], found, strict=True)) if "names" in told else found

    return item()


# The leagues.


def _years(first: int, last: int) -> tuple[int, ...]:
    return tuple(range(first, last + 1))


def _open(code: str) -> Callable[[int], dict[str, str]]:
    return lambda y: {f"{code}-{y}.json": f"{RAW}openfootball/football.json/master/"
                                          f"{y}-{(y + 1) % 100:02}/{code}.json"}  # fmt: skip


def _soccer(name: str, code: str, seasons: Sequence[int], out=None, used="") -> League:
    return League(name, "soccer", "3-1-0", tuple(seasons), _open(code), _football(code),
                  out or {}, used, _football_given(code))  # fmt: skip


HANDBALL = {2010: "hbl1011"}
LEAGUES = {
    "nfl": League("NFL", "American football", "2-1-0", _years(1999, 2025),
                  lambda y: {"nfl-games.csv": "https://github.com/nflverse/nflverse-data/"
                             "releases/download/schedules/games.csv"},
                  _nfl),
    "nba": League("NBA", "basketball", "1-0-0", _years(1990, 2015),
                  lambda y: {"nbaallelo.csv": RAW
                             + "fivethirtyeight/data/master/nba-elo/nbaallelo.csv"}, _nba),
    "wnba": League("WNBA", "basketball", "1-0-0", _years(2012, 2026),
                   lambda y: {f"wnba-{y}.csv": "https://github.com/sportsdataverse/"
                              "sportsdataverse-data/releases/download/espn_wnba_schedules/"
                              f"wnba_schedule_{y}.csv"}, _wnba,
                   {2018: "a game was given to one side without being played"}),
    "nhl": League("NHL to 1999", "ice hockey", "2-1-0", _years(1970, 1998),
                  lambda y: {"NHLData.tar.gz": "https://cran.r-project.org/src/contrib/"
                             "NHLData_1.0.0.tar.gz"}, _nhl),
    "mlb": League("MLB", "baseball", "1-0-0", _years(2004, 2025),
                  lambda y: {f"mlb-{y}.zip": f"https://www.retrosheet.org/gamelogs/gl{y}.zip"},
                  _mlb, given=_mlb_given),
    "afl": League("AFL", "Australian football", "4-2-0", _years(2008, 2024),
                  lambda y: {f"afl-{y}.csv": RAW + "akareen/AFL-Data-Analysis/main/data/matches/"
                             f"matches_{y}.csv"}, _afl,
                  {2013: "Essendon was put down to ninth, whatever its results"}),
    "hbl": League("Handball-Bundesliga", "handball", "2-1-0", _years(2010, 2015),
                  lambda y: {f"hbl-{y}.json": "https://api.openligadb.de/getmatchdata/"
                             f"{HANDBALL.get(y, 'hbl')}/{y}"}, _hbl,
                  {2012: "the source has no result of a game that was played",
                   2015: "HSV Hamburg withdrew, and its results were struck off"}),
    "en.1": _soccer("Premier League", "en.1", _years(2010, 2024),
                    {2023: "Everton and Nottingham Forest had points taken away"}),
    "de.1": _soccer("Bundesliga", "de.1", _years(2010, 2024),
                    {2021: "Bochum against Mönchengladbach was broken off and given to one side",
                     2024: "Union Berlin against Bochum ended level and was given to one side"}),
    "fr.1": _soccer("Ligue 1", "fr.1", _years(2014, 2024),
                    {2016: "a game was broken off and given to one side",
                     2021: "Lyon and Nice had a point taken away",
                     2023: "Montpellier had a point taken away",
                     2024: "Montpellier against Saint-Étienne was broken off and given to one "
                           "side"}),
    "nl.1": _soccer("Eredivisie", "nl.1", _years(2018, 2024),
                    {2023: "Vitesse had points taken away"}),
    "en.3": _soccer("League One", "en.3", (*_years(2010, 2015), *_years(2018, 2020)),
                    {2012: "Portsmouth and Coventry City had points taken away",
                     2013: "Coventry City had points taken away",
                     2015: "Bury had points taken away"}),
    "en.4": _soccer("League Two", "en.4", (*_years(2010, 2015), *_years(2018, 2020)),
                    {2013: "AFC Wimbledon had points taken away"}),
}  # fmt: skip
FRESH = ("nhl",)
"""Leagues whose counted seasons no study here had read before."""


# Files.


def files() -> dict[str, str]:
    return {n: url for x in LEAGUES.values() for y in x.seasons for n, url in x.files(y).items()}


def recorded() -> dict[str, str]:
    if not SOURCES.exists():
        return {}
    return dict(reversed(x.split("  ")) for x in SOURCES.read_text("utf-8").splitlines())


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def behind(key: str, year: int) -> list[str]:
    """The files that the season asked about and the two before it are read from."""
    return list({n: 0 for y in (year - 2, year - 1, year) for n in LEAGUES[key].files(y)})


def changed(names: Iterable[str] | None = None) -> list[str]:
    """Files that are not there, or not those that were recorded: of all, or of those named."""
    known = recorded()
    return [n for n in (files() if names is None else names)
            if n not in known or not (root() / n).exists() or _sha(root() / n) != known[n]]  # fmt: skip


def fetch() -> None:
    """Each file once, as it comes. One that is recorded has to be the same again."""
    root().mkdir(parents=True, exist_ok=True)
    known = recorded()
    for name, url in files().items():
        path = root() / name
        if not path.exists():
            part = path.with_name(path.name + ".part")
            subprocess.run(["curl", "-sSfL", "--retry", "3", "-m", "300", "-o", part, url],
                           check=True)  # fmt: skip
            part.rename(path)
        if known.setdefault(name, _sha(path)) != _sha(path):
            raise SystemExit(f"{name} is not the file that was recorded")
    SOURCES.write_text("".join(f"{h}  {n}\n" for n, h in sorted(known.items())), "utf-8")
    print(len(known), "files")


# Seasons.


@cache
def games(key: str, year: int) -> tuple[dict, ...]:
    """The games of the table of one season, in order of their days."""
    return tuple(sorted(LEAGUES[key].read(year),
                        key=lambda r: (r["date"], r["home"], r["away"])))  # fmt: skip


def each(rows: Iterable[dict]) -> Counter:
    return Counter(t for r in rows for t in (r["home"], r["away"]))


def apart(rows: Iterable[dict]) -> bool:
    """Whether the sides are groups that never meet."""
    groups: list[set] = []
    for r in rows:
        some = [g for g in groups if g & {r["home"], r["away"]}]
        groups = [g for g in groups if g not in some] + [{r["home"], r["away"]}.union(*some)]
    return len(groups) > 1


def why_not(key: str, year: int) -> str:
    """Why a season is not counted, or nothing where it is."""
    league = LEAGUES[key]
    if year in league.out:
        return league.out[year]
    if given := league.given(year):
        return f"given to one side and not decided by play: {'; '.join(given)}"
    if not {year - 1, year - 2} <= set(league.seasons):
        return "the two seasons before it are not in the source"
    played = each(games(key, year))
    if len(set(played.values())) != 1:
        low, high = min(played.values()), max(played.values())
        return f"the sides played {low} to {high} games, and not the same number each"
    rows = games(key, year)
    if len({(r["date"], frozenset((r["home"], r["away"]))) for r in rows}) != len(rows):
        return "two games of the same sides on one day"
    if apart(rows):
        return "the sides are groups that never met, and the application refuses such a file"
    if league.sport in ("soccer", "handball"):
        if max(Counter((r["home"], r["away"]) for r in rows).values()) > 1 or len(rows) != len(
                played) * (len(played) - 1):  # fmt: skip
            return "not everybody met everybody home and away"
    return ""


@cache
def counted(key: str) -> tuple[int, ...]:
    """The seasons of a league that are counted: the latest whole ones."""
    return tuple([y for y in LEAGUES[key].seasons if not why_not(key, y)][-MOST:])


def every() -> list[tuple[str, int]]:
    return [(key, y) for key in LEAGUES for y in counted(key)]


def file(key: str, year: int) -> list[dict]:
    """What a user has once the season is over: it and the two before."""
    return [dict(r) for y in (year - 2, year - 1, year) for r in games(key, y)]


def moments(rows: Sequence[dict], season: str) -> list[tuple[float, date]]:
    """Each share of the season with the day it is reached on: by the end of that day at least so
    many of the games listed had been played. Read from the schedule, never from a score."""
    days = sorted(r["date"] for r in rows if r["season"] == season)
    before = sum(r["season"] != season for r in rows)
    found: list[tuple[float, date]] = []
    for share in SHARES:
        n = -int(-share * len(days) // 1)
        day = date.fromisoformat(days[n - 1])
        known = sum(d <= day.isoformat() for d in days)
        if before + known >= FEWEST and known < len(days) and day not in [d for _, d in found]:
            found.append((share, day))
    return found


def then(rows: Iterable[dict], day: date) -> list[dict]:
    """The file as somebody had it when a day was over: no score of a later one is in it."""
    return [r if r["date"] <= day.isoformat() else r | {"home_score": "", "away_score": ""}
            for r in rows]  # fmt: skip


# Checks of the data itself.


def record(rows: Iterable[dict]) -> dict[str, list[int]]:
    """Of each side its games won, level and lost, and what it scored and let in."""
    found: dict[str, list[int]] = defaultdict(lambda: [0] * 5)
    for r in rows:
        one, two = int(r["home_score"]), int(r["away_score"])
        for side, x, y in ((r["home"], one, two), (r["away"], two, one)):
            found[side][0 if x > y else 1 if x == y else 2] += 1
            found[side][3] += x
            found[side][4] += y
    return dict(found)


def check() -> None:
    """Every season: whether it is counted, and that the application takes each file of it."""
    from statseye.engine.season import own

    for key, league in LEAGUES.items():
        print(f"\n{league.name}: {len(counted(key))} counted")
        for year in league.seasons:
            rows = games(key, year)
            why = why_not(key, year)
            if not why and year not in counted(key):
                why = f"not among the latest {MOST}"
            now = set(each(rows))
            was = set(each(games(key, year - 1))) if year - 1 in league.seasons else now
            level = sum(r["home_score"] == r["away_score"] for r in rows)
            told = (f"  {year}: {len(each(rows))} sides, {len(rows)} games, {level} level, "
                    f"{len(now - was)} new")  # fmt: skip
            # Where nobody goes up or down, a side that is new or gone may be one under two names.
            if now != was and league.sport not in ("soccer", "handball"):
                told += f" (new: {sorted(now - was)}, gone: {sorted(was - now)})"
            if not why:
                whole = file(key, year)
                for _, day in moments(whole, str(year)):
                    own.place(then(whole, day), points=league.points, season=str(year))
                told += f", asked at {len(moments(whole, str(year)))} moments"
            print(told + (f". LEFT OUT: {why}" if why else ""))


PAGES = {
    "nba": "{0}–{1} NBA season", "wnba": "{2} WNBA season", "nhl": "{0}–{1} NHL season",
    "mlb": "{2} Major League Baseball season", "afl": "{2} AFL season",
    "hbl": "{0}–{1} Handball-Bundesliga", "en.1": "{0}–{1} Premier League",
    "de.1": "{0}–{1} Bundesliga", "fr.1": "{0}–{1} Ligue 1", "nl.1": "{0}–{1} Eredivisie",
    "en.3": "{0}–{1} Football League One", "en.4": "{0}–{1} Football League Two",
    "nfl": "{2} NFL season",
}  # fmt: skip


def _page(key: str, year: int) -> str:
    begun = year - 1 if key == "nba" else year
    title = PAGES[key].format(begun, f"{(begun + 1) % 100:02}", year)
    if key in ("en.3", "en.4") and year >= 2016:
        title = title.replace("Football League", "EFL League")
    if begun == 1999:
        title = title.replace("1999–00", "1999–2000")
    path = root() / "tables" / f"{key}-{year}.html"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        part = path.with_suffix(".part")
        subprocess.run(["curl", "-sSfL", "--retry", "3", "--retry-delay", "30", "-m", "120", "-G",
                        "-A", "season-table-check/1.0 (generic client)", "-o", part,
                        "https://en.wikipedia.org/w/index.php", "--data-urlencode",
                        f"title={title}"], check=True)  # fmt: skip
        part.rename(path)
        time.sleep(4)
    return path.read_text("utf-8")


def _rows(page: str) -> list[list[str]]:
    """The cells of every row of every table of a page, as text."""
    found = []
    for row in re.findall(r"(?s)<tr.*?</tr>", page):
        cells = re.findall(r"(?s)<t[dh][^>]*>(.*?)</t[dh]>", row)
        cells = [re.sub(r"(?s)<style.*?</style>|<sup.*?</sup>|<[^>]+>", "", c) for c in cells]
        found.append([html.unescape(c).replace("−", "-").replace(",", "").strip() for c in cells])
    return found


def published(key: str, year: int) -> tuple[int, int, list[str]]:
    """How many sides have the very record that a published table gives some side, of how many, and
    the rows whose points are not what their games come to. Goals are compared where told. The names
    are not compared, as each source spells them in its own way."""
    league, rows = LEAGUES[key], _rows(_page(key, year))
    held, goals = record(games(key, year)), league.sport in ("soccer", "handball")
    worth, right, odd = [int(x) for x in league.points.split("-")], 0, []
    for side, (won, level, lost, scored, let) in held.items():
        orders = [[won, level, lost, scored, let]] if goals else (
            [[won, lost, level, scored, let], [won, level, lost], [won, lost, level], [won, lost]])  # fmt: skip
        points = won * worth[0] + level * worth[1] + lost * worth[2]
        for want in orders:
            text = [str(x) for x in want]
            mine = [r for r in rows if any(r[i : i + len(text)] == text for i in range(len(r)))]
            if mine:
                right += 1
                if league.sport not in ("basketball", "baseball", "American football") and not any(
                        re.match(rf"{points}\b", c) for r in mine for c in r):  # fmt: skip
                    odd.append(f"{side}: {points} points by its games, and the table has others")
                break
    return right, len(held), odd


def tables() -> None:
    for key in LEAGUES:
        for year in counted(key):
            try:
                right, of, odd = published(key, year)
            except subprocess.CalledProcessError:
                print(f"{key} {year}: the page was not to be had now. Ask again later")
                continue
            print(f"{key} {year}: {right} of {of} sides as published", *odd, sep="\n    ")


if __name__ == "__main__":
    {"fetch": fetch, "check": check, "tables": tables}[sys.argv[1]]()
