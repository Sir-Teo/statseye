"""Read the pinned season workbooks as data without launching a spreadsheet program."""

import argparse
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from xml.etree import ElementTree
from zipfile import ZipFile
from zoneinfo import ZoneInfo

import numpy as np

from research.arena.data import checksum, require
from research.universal.data import SOCCER

from .data import HERE, ROOT, save

FOLDER = ROOT / "football"
ZONE = ZoneInfo("Europe/London")
BOOKS = ("Avg", "B365", "BW", "PS", "Max", "AvgC")
FIELDS = (
    "Div",
    "Date",
    "Time",
    "HomeTeam",
    "AwayTeam",
    "FTHG",
    "FTAG",
    "FTR",
    "AHh",
    "AvgAHH",
    "AvgAHA",
    "Avg>2.5",
    "Avg<2.5",
)
KEEP = set(FIELDS) | {b + k for b in BOOKS for k in "ADH"}


def fetch(year, sha, download):
    file = FOLDER / f"{year}.xlsx"
    if download and not file.exists():
        FOLDER.mkdir(parents=True, exist_ok=True)
        url = f"https://www.football-data.co.uk/mmz4281/{year - 2001}{year - 2000}/all-euro-data-{year - 1}-{year}.xlsx"
        with TemporaryDirectory(dir=FOLDER) as tmp:
            name = Path(tmp) / file.name
            with urlopen(url, timeout=45) as r:
                name.write_bytes(r.read(20 << 20))
            require(checksum(name) == sha, "different workbook")
            file.hardlink_to(name)
    require(checksum(file) == sha, "workbook drift")
    return file


def sheet(book, target, shared):
    def value(cell):
        v = cell.findtext("{*}v")
        if not v:
            return None
        return shared[int(v)] if cell.get("t") == "s" else v

    header = {}
    for row in ElementTree.fromstring(book.read("xl/" + target)).find("{*}sheetData"):
        fields = {}
        for cell in row:
            key = cell.get("r").rstrip("0123456789")
            if row.get("r") == "1":
                name = value(cell)
                if name in KEEP:
                    require(name not in header.values(), "duplicate field")
                    header[key] = name
            elif key in header:
                fields[header[key]] = value(cell)
        if row.get("r") == "1":
            require(
                set(FIELDS) <= set(header.values())
                and all("Avg" + k in header.values() for k in "ADH"),
                "missing field",
            )
        elif fields.get("Div"):
            yield fields


def number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return np.nan


def read(year, path, counts):
    with ZipFile(path) as book:
        shared = [
            "".join(x.itertext()) for x in ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
        ]
        tabs = ElementTree.fromstring(book.read("xl/workbook.xml")).findall(".//{*}sheet")
        links = {
            x.get("Id"): x.get("Target")
            for x in ElementTree.fromstring(book.read("xl/_rels/workbook.xml.rels"))
        }
        require(
            len(tabs) == 22 and set(SOCCER) <= {tab.get("name") for tab in tabs}, "wrong workbook"
        )
        for tab in tabs:
            league = tab.get("name")
            source = league in SOCCER
            key = next(v for k, v in tab.items() if k.endswith("}id"))
            for r in sheet(book, links[key], shared):
                require(r["Div"] == league, "wrong division")
                if r.get("FTR") not in ("A", "D", "H"):
                    counts["unfinished"] += 1
                    continue
                counts["finished"] += 1
                goal = number(r.get("FTHG")) - number(r.get("FTAG"))
                require(
                    np.isfinite(goal) and np.sign(goal) + 1 == "ADH".index(r["FTR"]),
                    "invalid outcome",
                )
                day, tm = number(r.get("Date")), number(r.get("Time"))
                require(np.isfinite(day) and 0 <= tm < 1, "bad fixture clock")
                t = (
                    datetime(1899, 12, 30) + timedelta(days=int(day), seconds=round(tm * 86400))
                ).replace(tzinfo=ZONE)
                require(
                    t.year in (year, year - 1)
                    and r.get("HomeTeam")
                    and r.get("AwayTeam")
                    and r["HomeTeam"] != r["AwayTeam"],
                    "invalid fixture",
                )
                odds = {b: [number(r.get(b + k)) for k in "ADH"] for b in BOOKS}
                if not all(1 < x < np.inf for x in odds["Avg"]):
                    counts["missing_market"] += 1
                    continue
                counts["train" if source else "held"] += 1
                yield dict(
                    league=league,
                    year=year,
                    source=source,
                    tip=int(t.timestamp()),
                    home=r["HomeTeam"],
                    away=r["AwayTeam"],
                    y=int(np.sign(goal) + 1),
                    **odds,
                    handicap=number(r.get("AHh")),
                    sides=[number(r.get("AvgAH" + s)) for s in "AH"],
                    goals=[number(r.get(f"Avg{s}2.5")) for s in "><"],
                )


def main(download=False):
    hashes = json.loads((HERE / "football.json").read_text())
    data = []
    audit = {}
    for yr, sha in sorted(hashes.items()):
        year = int(yr)
        counts = Counter()
        data.extend(read(year, fetch(year, sha, download), counts))
        audit[yr] = dict(counts)
        print(yr, counts, flush=True)
    index = [(r["league"], r["tip"], r["home"], r["away"]) for r in data]
    require(len(index) == len(set(index)), "duplicate fixture")
    out = ROOT / "football.npz"
    np.savez(out, **{k: np.array([v[k] for v in data]) for k in data[0]})
    save(
        "fixtures",
        dict(
            plan=checksum(HERE / "transfer.md"),
            sources=checksum(HERE / "football.json"),
            file=checksum(out),
            audit=audit,
        ),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--download", action="store_true")
    main(cli.parse_args().download)
