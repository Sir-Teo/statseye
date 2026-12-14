"""W452. Dated shot pairs in competitions outside the initial five."""

import json
from collections import Counter
from datetime import datetime, timedelta
from xml.etree import ElementTree
from zipfile import ZipFile

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.trust import football as fb
from research.trust.transfer import load as prices
from research.universal.data import SOCCER

from .source import HERE, ROOT

TRANSFER = "271bdaf73c7b0cb2ad25d510acb405646d09c09858b9e95a1ccea4246747212e"
FIELDS = {
    "Div",
    "HomeTeam",
    "AwayTeam",
    "FTR",
    "FTHG",
    "FTAG",
    "Time",
    "Date",
    "HS",
    "AS",
    "HST",
    "AST",
}
BOOKS = ("Avg", "AvgC", "B365", "B365C")
FIELDS.update(b + k for b in BOOKS for k in "ADH")


def sheet(book, path, strings):
    header = {}
    for row in ElementTree.fromstring(book.read("xl/" + path)).find("{*}sheetData"):
        fields = {}
        for cell in row:
            key = cell.get("r").rstrip("0123456789")
            if row.get("r") != "1" and key not in header:
                continue
            val = cell.findtext("{*}v")
            if val and cell.get("t") == "s":
                val = strings[int(val)]
            if row.get("r") == "1":
                if val in FIELDS:
                    require(val not in header.values(), "duplicate field")
                    header[key] = val
            else:
                fields[header[key]] = val
        if fields.get("FTR") in ("H", "D", "A"):
            yield fields


def fixture(year, league, r):
    require(r["Div"] == league and r["HomeTeam"] != r["AwayTeam"], "identity")
    start = datetime(1899, 12, 30) + timedelta(
        days=int(r["Date"]), seconds=round(float(r["Time"]) * 86400)
    )
    at = int(start.replace(tzinfo=fb.ZONE).timestamp())
    goal = int(r["FTHG"]) - int(r["FTAG"])
    y = "ADH".index(r["FTR"])
    require(np.sign(goal) + 1 == y and start.year in (year - 1, year), "wrong score or date")
    pair = np.array([[fb.number(r.get(k + s)) for s in ("S", "ST")] for k in "HA"])
    seen = np.isfinite(pair).all()
    valid = (
        seen
        and (pair >= 0).all()
        and (pair[:, 0] >= pair[:, 1]).all()
        and (np.floor(pair) == pair).all()
    )
    if valid:
        require(pair.max() < 64, "support exceeded")
    else:
        pair[:] = -1
    return dict(
        league=league,
        year=year,
        cut=at - 1800,
        ready=at + 43200,
        goal=goal,
        y=y,
        event=json.dumps([league, at, r["HomeTeam"], r["AwayTeam"]]),
        home=league + "_" + r["HomeTeam"],
        away=league + "_" + r["AwayTeam"],
        valid=bool(valid),
        seen=bool(seen),
        shots=pair.astype(int),
        **{b: [fb.number(r.get(b + k)) for k in "ADH"] for b in BOOKS},
    )


def read(year, sha):
    with ZipFile(fb.fetch(year, sha, False)) as book:
        strings = [
            "".join(x.itertext()) for x in ElementTree.fromstring(book.read("xl/sharedStrings.xml"))
        ]
        tabs = ElementTree.fromstring(book.read("xl/workbook.xml")).findall(".//{*}sheet")
        targets = {
            x.get("Id"): x.get("Target")
            for x in ElementTree.fromstring(book.read("xl/_rels/workbook.xml.rels"))
        }
        require(len(tabs) == 22 and set(SOCCER) <= {x.get("name") for x in tabs}, "missing sheets")
        for tab in tabs:
            league = tab.get("name")
            if league in SOCCER:
                continue
            key = next(v for k, v in tab.items() if k.endswith("}id"))
            for r in sheet(book, targets[key], strings):
                yield fixture(year, league, r)


def run():
    require(checksum(HERE / "transfer.md") == TRANSFER, "protocol drift")
    src = fb.HERE / "football.json"
    rows = []
    counts = {}
    for s, sha in json.loads(src.read_text()).items():
        year = int(s)
        items = list(read(year, sha))
        c = Counter(r["league"] for r in items if r["valid"])
        counts[s] = dict(
            valid=dict(c),
            total=len(items),
            missing=sum(not r["seen"] for r in items),
            invalid=sum(r["seen"] and not r["valid"] for r in items),
        )
        rows.extend(items)
        print(s, counts[s], flush=True)
    d = {k: np.array([r[k] for r in rows]) for k in rows[0]}
    require(len(np.unique(d["event"])) == len(rows), "duplicate game")
    warm = Counter(d["league"][d["valid"] & (d["year"] <= 2023)])
    chosen = sorted(k for k, v in warm.items() if v >= 100)
    d["eligible"] = np.isin(d["league"], chosen)
    priced = np.isfinite(d["Avg"]).all(1) & (d["Avg"] > 1).all(1)
    ref = prices()
    for k in ("Avg", "AvgC", "B365", "year", "league", "y"):
        np.testing.assert_array_equal(d[k][priced], ref[k][~ref["source"]])
    np.testing.assert_array_equal(d["cut"][priced] + 1800, ref["tip"][~ref["source"]])
    for k in ("home", "away"):
        np.testing.assert_array_equal(
            d[k][priced],
            [s + "_" + t for s, t in zip(d["league"][priced], ref[k][~ref["source"]], strict=True)],
        )
    dest = ROOT / "fixtures.npz"
    np.savez_compressed(dest, **d)
    write(
        ROOT / "fixtures.json",
        dict(
            plan=TRANSFER,
            source=checksum(src),
            file=checksum(dest),
            divisions=chosen,
            counts=counts,
            matched=int(priced.sum()),
        ),
    )
    print("included", chosen)


def load():
    pin = json.loads((HERE / "fixtures.json").read_text())
    src = ROOT / "fixtures.npz"
    require(
        pin["file"] == checksum(src)
        and pin["plan"] == TRANSFER == checksum(HERE / "transfer.md")
        and pin["source"] == checksum(fb.HERE / "football.json"),
        "fixture drift",
    )
    with np.load(src) as f:
        return {k: f[k][f["eligible"]] for k in f}, pin["divisions"]


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    run()
