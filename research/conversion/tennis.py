"""W397–398. Transfer the same paired count forecast to break points."""

import csv
import json
import sys
from collections import Counter
from datetime import timedelta

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.universal import tour
from research.walkforward.clock import monday
from statseye.core import instant

from . import fit, grade
from .data import HERE, ROOT, save

PLAN = "3f2c867d49edab355144ae3afe2f6c6edc8aa7ac1f0f36f623f34dd7ae9a6ebd"


def records(row, year, reverse=False):
    event = row["match_id"]
    entries = [
        (row[label + "_id"], row[k + "_bpFaced"], row[k + "_bpSaved"])
        for k, label in (("w", "winner"), ("l", "loser"))
    ]
    if reverse:
        entries.reverse()
    if "W/O" in row["score"].upper():
        return "walkover", []
    ids = tour.order(event, entries[0][0], entries[1][0])
    values = {key: (x, y) for key, x, y in entries}
    if any(not x or not y for _, x, y in entries):
        return "missing", []
    tip = instant(row["start_time_utc"])
    t = int((tip - timedelta(minutes=30)).timestamp())
    ready = int((tip + timedelta(minutes=max(720, float(row["minutes"] or 0)))).timestamp())
    surface = row["surface"].lower()
    x = [int(surface == k) for k in ("clay", "hard", "grass")]
    x.append(int(not any(x)))
    rows = []
    for i, key in enumerate(ids):
        a, b = map(float, values[key])
        if not 0 <= b <= a or int(a) != a or int(b) != b:
            return "invalid", []
        rows.append(
            dict(
                event=event,
                year=year,
                who=key,
                opponent=ids[1 - i],
                cut=t,
                ready=ready,
                x=x,
                a=int(a),
                b=int(b),
            )
        )
    return ("retirement" if "RET" in row["score"].upper() else "normal"), rows


def extract(name):
    refs = json.loads((tour.HERE / "tour.json").read_text())
    rows = []
    counts = {}
    seen = set()
    for year in (2025, 2026):
        path = tour.ROOT / f"{name}_matches_{year}.csv"
        tour.verify(path, refs[path.name])
        count = Counter()
        with path.open(encoding="utf8") as f:
            for row in csv.DictReader(f):
                event = row["match_id"]
                require(event not in seen, "duplicate match")
                seen.add(event)
                status, valid = records(row, year)
                require((status, valid) == records(row, year, True), "outcome order leaked")
                count[status] += 1
                rows.extend(valid)
        counts[str(year)] = dict(count)
    rows.sort(key=lambda r: (r["cut"], r["event"]))
    d = {k: np.array([r[k] for r in rows]) for k in rows[0]}
    test = d["year"] == 2026
    stop = monday(d["cut"][test]).min()
    warm = (~test) & (d["ready"] + 172800 < stop)
    d.update(warm=warm, test=test)
    return save(name, d, dict(counts=counts, source=checksum(tour.HERE / "tour.json")))


def load(name):
    path = ROOT / (name + ".npz")
    ref = json.loads((HERE / "tours.json").read_text())
    require(
        ref["plan"] == PLAN == checksum(HERE / "transfer.md")
        and ref[name]["file"] == checksum(path),
        "changed tour",
    )
    with np.load(path) as f:
        return dict(f), ref[name]["size"]


def run(action):
    require(checksum(HERE / "transfer.md") == PLAN, "different protocol")
    if action == "data":
        write(ROOT / "tours.json", dict(plan=PLAN, **{k: extract(k) for k in tour.TOURS}))
    elif action == "fit":
        write(
            ROOT / "tennis-fit.json",
            dict(
                source=checksum(HERE / "tours.json"),
                **{k: fit.run_panel(k, *load(k)) for k in tour.TOURS},
            ),
        )
    elif action == "grade":
        results = {k: grade.evaluate(k, load, "tennis-fit.json", "tours.json") for k in tour.TOURS}
        write(ROOT / "tennis.json", dict(source=checksum(HERE / "tennis-fit.json"), panels=results))
    else:
        raise ValueError("unknown action")


if __name__ == "__main__":
    run(sys.argv[1])
