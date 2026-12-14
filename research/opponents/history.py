"""Separate local research archive. Attribution and usage in replication.md."""

import csv
import json
import os
import re
from collections import Counter
from datetime import UTC, datetime
from urllib.request import urlopen

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.conversion.tennis import records
from research.walkforward.clock import monday

from .source import HERE, ROOT

REV = "1c1a882a7f8c59a622e8ab920ea47f1bae39cde5"
URL = "https://huggingface.co/datasets/Jackk7924/tennis-sackmann/resolve/" + REV + "/"
PLAN = "a36f142015ee816f6a55a0c1c28e4ecba7b2a9def7f0eacec058b67de037a51c"
VALIDATION = "6db3144d2ed813d360ba92a3a2979098f7fb215bed3982f1f0e46c957a2ffdee"
ARCHIVE = ROOT / "noncommercial"
TOURS = ("atp", "wta")
YEARS = range(2015, 2025)
DAY = 86400


def fetch():
    require(checksum(HERE / "replication.md") == PLAN, "replication plan")
    ARCHIVE.mkdir(exist_ok=True, parents=True)
    files = {}
    for tour in TOURS:
        for year in YEARS:
            key = f"{tour}_matches_{year}.csv"
            path = ARCHIVE / key
            if not path.exists():
                require(os.environ.get("STATSEYE_OFFLINE") == "0", "offline")
                with urlopen(URL + tour + "/" + key, timeout=30) as r:
                    body = r.read(8 << 20)
                require(len(body) < 8 << 20 and body.startswith(b"tourney_id,"), "bad archive")
                with path.open("xb") as f:
                    f.write(body)
            files[key] = checksum(path)
    result = dict(revision=REV, plan=PLAN, files=files)
    if (HERE / "history.json").exists():
        require(json.loads((HERE / "history.json").read_text()) == result, "archive drift")
    write(ROOT / "history.json", result)


def parse(row, year):
    if not all(
        row[k] for k in ("winner_id", "loser_id", "match_num", "tourney_id", "tourney_date")
    ):
        return "missing_id", []
    if row["winner_id"] == row["loser_id"]:
        return "same_id", []
    t = datetime.strptime(row["tourney_date"], "%Y%m%d").replace(tzinfo=UTC)
    event = row["tourney_id"] + "|" + row["match_num"]
    data = dict(row, match_id=event, start_time_utc=t.isoformat(), minutes="")
    kind, pair = records(data, year)
    require((kind, pair) == records(data, year, True), "ordering")
    sets = [re.fullmatch(r"(\d+)-(\d+)(?:\(\d+\))?", v) for v in row["score"].split()]
    if pair and sets and all(sets):
        won = {
            row[k + "_id"]: sum(int(m.group(j)) for m in sets)
            for j, k in enumerate(("winner", "loser"), 1)
        }
        if any(r["a"] - r["b"] > won[r["opponent"]] for r in pair):
            return "impossible_breaks", []
    for r in pair:
        r.update(cut=int(t.timestamp()) - 7 * DAY, ready=int(t.timestamp()) + 28 * DAY)
    return kind, pair


def load(tour):
    require(checksum(HERE / "validation.md") == VALIDATION, "validation drift")
    pin = json.loads((HERE / "history.json").read_text())
    require(
        checksum(HERE / "replication.md") == pin["plan"] == PLAN and pin["revision"] == REV,
        "source drift",
    )
    rows = []
    seen = set()
    audit = {}
    for year in YEARS:
        path = ARCHIVE / f"{tour}_matches_{year}.csv"
        require(checksum(path) == pin["files"][path.name], "file drift")
        statuses = Counter()
        with path.open(encoding="utf-8-sig") as f:
            for raw in csv.DictReader(f):
                kind, pair = parse(raw, year)
                statuses[kind] += 1
                if pair:
                    event = pair[0]["event"]
                    require(event not in seen, "duplicate fixture " + event)
                    seen.add(event)
                    rows.extend(pair)
        audit[year] = dict(statuses)
    rows.sort(key=lambda v: (v["cut"], v["event"]))
    d = {k: np.array([v[k] for v in rows]) for k in rows[0]}
    test = d["year"] >= 2018
    first = monday(d["cut"][test]).min()
    warm = (~test) & (d["ready"] + 2 * DAY < first)
    size = 64 if d["a"].max() < 64 else 128
    require(d["a"].max() < size and max(d["cut"][~test]) < min(d["cut"][test]), "invalid split")
    np.testing.assert_array_equal(d["who"].reshape(-1, 2), d["opponent"].reshape(-1, 2)[:, ::-1])
    return (
        dict(d, warm=warm, test=test),
        size,
        dict(
            years=audit,
            excluded_warm=int((~warm & ~test).sum() // 2),
            warm=int(warm.sum() // 2),
            test=int(test.sum() // 2),
            support=size,
        ),
    )


if __name__ == "__main__":
    fetch()
