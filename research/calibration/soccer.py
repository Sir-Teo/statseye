"""W65. Recover goal differences for every W29 fixture from its pinned source."""

import json
from datetime import datetime, timedelta
from xml.etree import ElementTree
from zipfile import ZipFile

import numpy as np

from research.arena.data import checksum, require
from research.trust.football import HERE as W29
from research.trust.football import ROOT as CACHE
from research.trust.football import ZONE, fetch, number, sheet

from .common import ROOT, save


def goals(file):
    with ZipFile(file) as book:
        shared = [
            "".join(x.itertext()) for x in ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
        ]
        tabs = ElementTree.fromstring(book.read("xl/workbook.xml")).findall(".//{*}sheet")
        links = {
            x.get("Id"): x.get("Target")
            for x in ElementTree.fromstring(book.read("xl/_rels/workbook.xml.rels"))
        }
        for tab in tabs:
            key = next(v for k, v in tab.items() if k.endswith("}id"))
            for row in sheet(book, links[key], shared):
                if row.get("FTR") not in ("A", "D", "H") or not all(
                    1 < number(row.get("Avg" + c)) < np.inf for c in "ADH"
                ):
                    continue
                t = (
                    datetime(1899, 12, 30)
                    + timedelta(
                        days=int(number(row["Date"])), seconds=round(number(row["Time"]) * 86400)
                    )
                ).replace(tzinfo=ZONE)
                diff = number(row["FTHG"]) - number(row["FTAG"])
                require(
                    diff == int(diff) and np.sign(diff) + 1 == "ADH".index(row["FTR"]),
                    "invalid score",
                )
                yield (row["Div"], int(t.timestamp()), row["HomeTeam"], row["AwayTeam"]), int(diff)


def fixtures():
    path = CACHE / "football.npz"
    pin = json.loads((W29 / "fixtures.json").read_text())
    require(
        checksum(path) == pin["file"] and checksum(W29 / "football.json") == pin["sources"],
        "W29 drift",
    )
    return dict(np.load(path))


def main():
    d = fixtures()
    table = {}
    for year, sha in sorted(json.loads((W29 / "football.json").read_text()).items()):
        for k, y in goals(fetch(int(year), sha, False)):
            require(k not in table, "duplicate fixture")
            table[k] = y
        print(year, len(table), flush=True)
    index = list(zip(d["league"], d["tip"], d["home"], d["away"], strict=True))
    require(len(set(index)) == len(index) == len(table), "fixture mismatch")
    y = np.array([table[k] for k in index])
    np.testing.assert_array_equal(np.sign(y) + 1, d["y"])
    ROOT.mkdir(exist_ok=True, parents=True)
    path = ROOT / "goals.npy"
    np.save(path, y)
    save("goals", file=checksum(path), games=len(y), inputs=checksum(W29 / "fixtures.json"))


if __name__ == "__main__":
    main()
