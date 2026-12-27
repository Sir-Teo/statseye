"""Historical sources for the entrant replay, with the earlier project's pins."""

import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree
from zipfile import ZipFile

from research.league_blend.data import _football, blocks, histories, season
from research.owned import data
from research.trust.football import sheet
from research.universal.data import SOCCER

ROOT = Path(__file__).resolve().parents[1]
# Match division codes to the original data registry. There the season
# label indicates its start year. Football-Data is labeled by end year.
ALIASES = {"D1": "de.1", "E0": "en.1", "F1": "fr.1", "N1": "nl.1", "E2": "en.3", "E3": "en.4"}


class History(NamedTuple):
    source: str
    league: str
    sport: str
    rows: list[dict]
    years: set[int]


def _verify(path, sha):
    if data._sha(path) != sha:
        raise ValueError(f"Checksum mismatch in {path.name}")


def original(nba, nfl):
    for key, sport, years in histories("continuous"):
        rows = [r for y in years for r in season(key, y, nba, nfl)]
        yield History("original", "nba" if key == "nba_recent" else key, sport, rows, set(years))


def america(nfl):
    for name in ("nbaallelo.csv", "NHLData.tar.gz"):
        _verify(data.root() / name, data.recorded()[name])
    basketball = defaultdict(list)
    ids = set()
    with (data.root() / "nbaallelo.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["_iscopy"] != "0" or r["is_playoffs"] != "0" or int(r["year_id"]) >= 1990:
                continue
            if r["game_id"] in ids or r["game_location"] not in ("H", "A", "N"):
                raise ValueError("Repeated game or invalid venue")
            ids.add(r["game_id"])
            a, b = (r["fran_id"], r["pts"]), (r["opp_fran"], r["opp_pts"])
            if r["game_location"] == "A":
                a, b = b, a
            day = datetime.strptime(r["date_game"], "%m/%d/%Y").date()
            basketball[r["lg_id"].lower()].append(
                data._row(day, r["year_id"], a[0], b[0], a[1], b[1], r["game_location"] == "N")
            )
    for k, years in [("nba", range(1947, 1990)), ("aba", range(1968, 1977))]:
        yield History("america", k, "basketball", basketball[k], set(years))
    for years in blocks([*range(1917, 1970), *range(1999, 2004), *range(2005, 2016)], 0):
        rows = [r for y in years for r in data._nhl(y)]
        yield History("america", "nhl", "ice-hockey", rows, set(years))
    yield History("america", "nfl", "american-football", _football(nfl, 2026), {2026})


def _match(r, k, y, book):
    if r.get("FTR") not in ("A", "D", "H"):
        return
    a, b = int(r["FTHG"]), int(r["FTAG"])
    h, v = r["HomeTeam"].strip(), r["AwayTeam"].strip()
    day = (
        (datetime(1899, 12, 30) + timedelta(days=int(float(r["Date"]))))
        if book
        else datetime.strptime(r["Date"], "%d/%m/%Y")
    ).date()
    if (
        r["Div"] != k
        or not h
        or not v
        or h == v
        or "�" in h + v
        or min(a, b) < 0
        or day.year not in (y - 1, y)
        or r["FTR"] != ("H" if a > b else "A" if a < b else "D")
    ):
        raise ValueError(f"Check historical soccer scores for {k} {y}")
    return data._row(day, y, h, v, a, b)


def _other_divisions(file, y):
    with ZipFile(file) as book:
        shared = [
            "".join(e.itertext()) for e in ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
        ]
        links = {
            e.get("Id"): e.get("Target")
            for e in ElementTree.fromstring(book.read("xl/_rels/workbook.xml.rels"))
        }
        tabs = ElementTree.fromstring(book.read("xl/workbook.xml")).findall(".//{*}sheet")
        if len(tabs) != 22 or not set(SOCCER) <= {t.get("name") for t in tabs}:
            raise ValueError(f"Check divisions in {file.name}")
        for tab in tabs:
            k = tab.get("name")
            if k in SOCCER:
                continue
            key = next(v for tag, v in tab.items() if tag.endswith("}id"))
            for r in sheet(book, links[key], shared):
                if out := _match(r, k, y, True):
                    yield k, out


def soccer(root):
    """Twenty-two European divisions. Use the CSV for all five overlapping divisions."""
    divisions = defaultdict(list)
    for line in (ROOT / "soccer.sha256").read_text().splitlines():
        h, name = line.split()
        path = root / "universal" / name
        _verify(path, h)
        k, span = path.stem.split("-")
        year = 2000 + int(span[-2:])
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as f:
            for row in csv.DictReader(f):
                if game := _match(row, k, year, False):
                    divisions[k].append(game)
    archive = json.loads((ROOT / "trust/football.json").read_text())
    for year in range(2022, 2027):
        path = root / f"trust/football/{year}.xlsx"
        _verify(path, archive[str(year)])
        for k, game in _other_divisions(path, year):
            divisions[k].append(game)
    if len(divisions) != 22 or sum(map(len, divisions.values())) != 42330:
        raise ValueError("Expected 42,330 eligible games in 22 divisions")
    for k, rows in sorted(divisions.items()):
        dates = {(r["date"], r["home"], r["away"]) for r in rows}
        if len(dates) != len(rows):
            raise ValueError(f"Repeated fixture in {k}")
        used = set(data.LEAGUES[ALIASES[k]].seasons) if k in ALIASES else set()
        years = {int(r["season"]) for r in rows if int(r["season"]) - 1 not in used}
        yield History("soccer", ALIASES.get(k, k), "soccer", rows, years)
