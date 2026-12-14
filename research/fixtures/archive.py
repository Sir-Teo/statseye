"""Reconstruct dated goals, including fixtures without market prices."""

import json
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile

from research.arena.data import checksum, require
from research.trust.football import ZONE, fetch, number, sheet

from .teams import Game, probabilities

HERE = Path(__file__).parent
TRUST = HERE.parent / "trust"
ROOT = Path(".data/fixtures")


def save(name, row):
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / f"{name}.json").write_text(
        json.dumps(row, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )


def extract():
    pin = json.loads((TRUST / "fixtures.json").read_text())
    require(checksum(TRUST / "football.json") == pin["sources"], "sources changed")
    for year, sha in json.loads((TRUST / "football.json").read_text()).items():
        count = 0
        with ZipFile(fetch(int(year), sha, False)) as book:
            shared = [
                "".join(x.itertext())
                for x in ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
            ]
            tabs = ElementTree.fromstring(book.read("xl/workbook.xml")).findall(".//{*}sheet")
            links = {
                x.get("Id"): x.get("Target")
                for x in ElementTree.fromstring(book.read("xl/_rels/workbook.xml.rels"))
            }
            for tab in tabs:
                key = next(v for k, v in tab.items() if k.endswith("}id"))
                for r in sheet(book, links[key], shared):
                    if r.get("FTR") not in ("A", "D", "H"):
                        continue
                    time = (
                        datetime(1899, 12, 30)
                        + timedelta(
                            days=int(number(r["Date"])), seconds=round(number(r["Time"]) * 86400)
                        )
                    ).replace(tzinfo=ZONE)
                    hg, ag = int(r["FTHG"]), int(r["FTAG"])
                    require(
                        r["FTR"] == "ADH"[1 + (hg > ag) - (hg < ag)]
                        and r["Div"] == tab.get("name"),
                        "score drift",
                    )
                    prices = [
                        probabilities([number(r.get(b + k)) for k in "ADH"])
                        for b in ("Avg", "AvgC")
                    ]
                    yield Game(
                        r["Div"],
                        r["HomeTeam"],
                        r["AwayTeam"],
                        int(time.timestamp()),
                        hg,
                        ag,
                        *prices,
                    )
                    count += 1
        require(count == pin["audit"][year]["finished"], "coverage changed")
        print(year, count, flush=True)


def main():
    games = sorted(extract(), key=lambda g: (g.tip, g.key))
    require(len(games) == len({g.key for g in games}), "duplicate game")
    ROOT.mkdir(parents=True, exist_ok=True)
    path = ROOT / "scores.jsonl"
    with TemporaryDirectory(dir=ROOT) as tmp:
        candidate = Path(tmp) / path.name
        with candidate.open("w") as f:
            for g in games:
                f.write(json.dumps(g.__dict__, allow_nan=False, sort_keys=True) + "\n")
        if path.exists():
            require(checksum(candidate) == checksum(path), "existing archive differs")
        else:
            path.hardlink_to(candidate)
    save(
        "archive",
        dict(file=checksum(path), count=len(games), fixtures=checksum(TRUST / "fixtures.json")),
    )


if __name__ == "__main__":
    main()
