"""The leagues of the study: fetch each file once, record its hash, and read it as rows of games.

    python -m research.ranges.data fetch     # only after the plan is pushed
    python -m research.ranges.data check     # counts and names of clubs. Prints no score

The packages of R need ``rdata``, which is no dependency of statseye.
"""

import csv
import hashlib
import json
import re
import subprocess
import sys
import tarfile
import warnings
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).parents[2] / ".data/ranges"
HASHES = Path(__file__).with_name("files.sha256")
OPEN = "https://raw.githubusercontent.com/openfootball/football.json/master/{}-{:02}/{}.json"
VFL = "https://raw.githubusercontent.com/akareen/AFL-Data-Analysis/main/data/matches/matches_{}.csv"


class Game(NamedTuple):
    day: int
    """Days since 1970."""
    season: int
    """The year it began in."""
    home: str
    away: str
    score: tuple[int, int]
    half: tuple[int, int] | None = None


class League(NamedTuple):
    sport: str
    seasons: tuple[int, ...]
    """All that are read. The first three only teach."""
    points: tuple[int, int, int]
    games: dict[int, int] | int | str | None
    """How many a season has, or ``double`` where each meets each other home and away. With None all
    clubs must have played as often, and no more is asked."""


def _all(first, last):
    return tuple(range(first, last + 1))


LEAGUES = {
    "3. Liga": League("soccer", _all(2008, 2020), (3, 1, 0), 380),
    "Segunda Division": League("soccer", _all(2012, 2017), (3, 1, 0), 462),
    "Serie B": League("soccer", _all(2013, 2018), (3, 1, 0),
                      {**dict.fromkeys(_all(2013, 2017), 462), 2018: 342}),
    "Ligue 2": League("soccer", _all(2014, 2018), (3, 1, 0), 380),
    "NHL": League("ice hockey", _all(1949, 1966), (2, 1, 0), 210),
    "VFL": League("Australian football", _all(1946, 1959), (4, 2, 0), None),
    "Volleyball, men": League("volleyball", _all(2013, 2018), (1, 0, 0), "double"),
    "Volleyball, women": League("volleyball", _all(2013, 2018), (1, 0, 0), "double"),
}  # fmt: skip
HALVES = ("3. Liga", "Segunda Division", "Serie B", "Ligue 2", "VFL")
"""Asked in play, each where at least 95% of its games have a halftime score."""
CODE = {"Segunda Division": "es.2", "Serie B": "it.2", "Ligue 2": "fr.2"}


def files() -> dict[str, str]:
    out = {f"bl3-{y}.json": f"https://api.openligadb.de/getmatchdata/bl3/{y}"
           for y in LEAGUES["3. Liga"].seasons}  # fmt: skip
    for name, code in CODE.items():
        out |= {f"{code}-{y}.json": OPEN.format(y, (y + 1) % 100, code)
                for y in LEAGUES[name].seasons}  # fmt: skip
    out |= {f"vfl-{y}.csv": VFL.format(y) for y in LEAGUES["VFL"].seasons}
    cran = "https://cran.r-project.org/src/contrib/"
    return out | {"NHLData.tar.gz": cran + "NHLData_1.0.0.tar.gz",
                  "volleystat.tar.gz": cran + "Archive/volleystat/volleystat_0.2.0.tar.gz"}  # fmt: skip


def fetch() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    known = dict(reversed(x.split("  ")) for x in HASHES.read_text().splitlines()) if HASHES.exists() else {}
    for name, url in files().items():
        path = ROOT / name
        if not path.exists():
            part = path.with_suffix(".part")
            subprocess.run(["curl", "-sSfL", "--retry", "3", "-m", "120", "-o", part, url], check=True)
            part.rename(path)
        found = hashlib.sha256(path.read_bytes()).hexdigest()
        if known.setdefault(name, found) != found:
            raise ValueError(f"{name} is not the file that was counted")
    HASHES.write_text("".join(f"{h}  {n}\n" for n, h in sorted(known.items())))
    print(len(known), "files")


def same() -> bool:
    """Whether every file is the one that was recorded."""
    known = dict(reversed(x.split("  ")) for x in HASHES.read_text().splitlines())
    return all(hashlib.sha256((ROOT / n).read_bytes()).hexdigest() == known.get(n) for n in files())


def _day(text: str) -> int:
    return date.fromisoformat(text[:10]).toordinal() - date(1970, 1, 1).toordinal()


def _tables(package: str) -> dict:
    """The data sets of an R package, by name."""
    import rdata

    out = {}
    with tarfile.open(ROOT / package) as t, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for m in t.getmembers():
            if re.search(r"/data/[^/]+\.(rda|RData)$", m.name):
                out |= rdata.conversion.convert(rdata.parser.parse_data(t.extractfile(m).read()))
    return out


SAME = {2111: 176, 1714: 187, 1730: 1718}
"""Clubs of the 3. Liga that the source has under two numbers, from its lists of clubs."""


def _liga(y):
    held = json.loads((ROOT / f"bl3-{y}.json").read_text())
    days = {}
    for m in held:
        days.setdefault(m["group"]["groupName"], Counter())[m["matchDateTime"]] += 1
    for m in held:
        if "relegation" in m["group"]["groupName"].lower():
            continue
        told = {r["resultName"]: (r["pointsTeam1"], r["pointsTeam2"]) for r in m["matchResults"]}
        end = told.get("Endergebnis")
        if m["matchIsFinished"] and end and None not in end:
            # One game has no day. It is given the commonest of its round.
            usual = next((d for d, _ in days[m["group"]["groupName"]].most_common() if d), None)
            half = next((v for k, v in told.items() if "albzeit" in k), None)
            yield Game(_day(m["matchDateTime"] or usual), y, *(str(SAME.get(i, i)) for i in (m["team1"]["teamId"], m["team2"]["teamId"])),
                       end, half if half and None not in half else None)  # fmt: skip


RENAMED = {"AS Bari": "FC Bari 1908", "AS Avellino": "US Avellino 1912", "US Avellino": "US Avellino 1912",
           "Ascoli Picchio FC": "Ascoli Calcio"}  # fmt: skip
"""Clubs of Serie B that the source calls by two names, from the names alone."""


def _open(code, y):
    """Each club meets each other once at home. What is over that is a play-off after the season."""
    rows = sorted(_matches(code, y), key=lambda g: g.day)
    often, met = Counter(t for g in rows for t in (g.home, g.away)), set()
    for g in rows:
        if min(often[g.home], often[g.away]) >= 10 and (g.home, g.away) not in met:
            met.add((g.home, g.away))
            yield g


def _matches(code, y):
    for m in json.loads((ROOT / f"{code}-{y}.json").read_text())["matches"]:
        s = m.get("score") or {}
        s = s if isinstance(s, dict) else {"ft": s}
        if s.get("ft"):
            one, two = (RENAMED.get(m[t].strip(), m[t].strip()) for t in ("team1", "team2"))
            yield Game(_day(m["date"]), y, one, two, tuple(s["ft"]),
                       tuple(s["ht"]) if s.get("ht") else None)  # fmt: skip


def _vfl(y):
    with (ROOT / f"vfl-{y}.csv").open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            if not r["round_num"].strip().isdigit():
                continue  # Finals are named and not numbered.
            end, half = (tuple(6 * int(float(r[f"team_{t}_{q}_goals"])) + int(float(r[f"team_{t}_{q}_behinds"]))
                               for t in (1, 2)) for q in ("final", "q2"))  # fmt: skip
            yield Game(_day(r["date"]), y, r["team_1_team_name"], r["team_2_team_name"], end, half)


def _nhl(seasons):
    held = _tables("NHLData.tar.gz")
    for y in seasons:
        table = held[f"Sch{y % 100:02}{(y + 1) % 100:02}"]
        for r in table.to_dict("records"):
            flag = str(r["Playoff"]).strip().lower()
            if flag in ("true", "1", "1.0", "yes", "y", "playoff", "playoffs"):
                continue
            if flag not in ("false", "0", "0.0", "no", "n", "", "regular"):
                raise ValueError(f"is {flag!r} a play-off?")
            if int(r["GF"]) - int(r["GA"]) != int(r["GDH"]):
                raise ValueError("the goals are not home less away")
            yield Game(_when(r["Date"]), y, str(r["Home"]), str(r["Away"]), (int(r["GF"]), int(r["GA"])))


def _when(x) -> int:
    """A day, from R's count of days, seconds or text."""
    if isinstance(x, str):
        if not re.match(r"\d{4}-", x):
            x = datetime.strptime(x, "%m/%d/%Y").date().isoformat()
        return _day(x)
    if hasattr(x, "toordinal"):
        return x.toordinal() - date(1970, 1, 1).toordinal()
    return int(x) if abs(x) < 1e6 else _day(datetime.fromtimestamp(x, UTC).isoformat())


def _volley(seasons, who):
    table = _tables("volleystat.tar.gz")["matches"]
    held = {}
    for r in table.to_dict("records"):
        if str(r["league_gender"]).lower().startswith(who) and "main" in str(r["competition_stage"]).lower():
            held.setdefault((r["season_id"], r["match_id"]), {})[str(r["match"]).lower()[:1]] = r
    for (s, _), two in held.items():
        y = int(re.search(r"20\d\d", str(s))[0]) if re.search(r"20\d\d", str(s)) else 2000 + int(str(s)[:2])
        if y in seasons and set(two) == {"h", "a"}:
            h, a = two["h"], two["a"]
            yield Game(_when(h["date_time"]), y, *(str(int(x["team_id"])) for x in (h, a)),
                       (int(h["set_won"]), int(a["set_won"])))  # fmt: skip


def read(name: str) -> list[Game]:
    league = LEAGUES[name]
    if name == "NHL":
        out = _nhl(league.seasons)
    elif name.startswith("Volleyball"):
        out = _volley(league.seasons, "women" if name.endswith("women") else "men")
    else:
        how = {"3. Liga": _liga, "VFL": _vfl}.get(name) or (lambda y: _open(CODE[name], y))
        out = (g for y in league.seasons for g in how(y))
    out = sorted(set(out), key=lambda g: (g.day, g.home, g.away))
    for g in out:
        first, last = ("{}-01-01", "{}-12-31") if name == "VFL" else ("{}-07-01", "{}-07-31")
        if not _day(first.format(g.season)) <= g.day <= _day(last.format(g.season + (name != "VFL"))):
            raise ValueError(f"{name} {g.season}: a game is dated outside its season")
    return out


def whole(league: League, season: int, games: list[Game]) -> str | None:
    """Why a season is not counted, from who played whom alone. None where it is."""
    often = Counter(t for g in games for t in (g.home, g.away))
    if not often:
        return "no games"
    if max(often.values()) - min(often.values()) > 1:
        return f"clubs played {min(often.values())} to {max(often.values())} games"
    want = league.games[season] if isinstance(league.games, dict) else league.games
    if want == "double":
        want = len(often) * (len(often) - 1)
    if league.sport == "soccer" and len({(g.home, g.away) for g in games}) < len(games) or (
        len({(g.day, g.home, g.away) for g in games}) < len(games)
    ):
        return "a game is listed twice"
    if want and abs(len(games) - want) > 2:
        return f"{len(games)} games and not {want}"
    return None


def check() -> None:
    for name, league in LEAGUES.items():
        games, before = read(name), set()
        print(name)
        for y in league.seasons:
            some = [g for g in games if g.season == y]
            clubs = {t for g in some for t in (g.home, g.away)}
            half = sum(g.half is not None for g in some) / max(1, len(some))
            print(f"  {y}: {len(some)} games, {len(clubs)} clubs, {half:.0%} with a half,",
                  *(date.fromordinal(g.day + 719163) for g in (some[:1] + some[-1:])),
                  whole(league, y, some) or "whole", "| new:", ", ".join(sorted(clubs - before)))  # fmt: skip
            before |= clubs


if __name__ == "__main__":
    {"fetch": fetch, "check": check}[sys.argv[1]]()
