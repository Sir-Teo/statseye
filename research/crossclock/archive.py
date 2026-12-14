"""W239. Rebuild every eligible total strike, separate from the forward trial."""

import json
from datetime import datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.bridge.archive import prices
from research.bridge.meta import winners
from research.combinations.source import write
from research.flow.archive import OFFSETS, matrix
from research.frontier.archive import Fetch
from research.frontier.gamebook import decode
from research.race.models import training

HERE = Path(__file__).parent
ROOT = Path(".data/crossclock")
D2 = Path(".data/frontier")


def metadata():
    d = training()
    w = winners()
    use = w["year"] == 2027
    events = w["event"][use]
    cut = w["cut"][use]
    pos = {k: i for i, k in enumerate(d["event"])}
    tags = {key.split("-")[1]: i for i, key in enumerate(w["ticker"][use])}
    require(len(tags) == len(set(events)) == 355, "missing game")
    prior = json.loads((D2 / "game-archive.json").read_text())
    fetch = Fetch()
    rows = {}
    cursor = ""
    for _ in range(100):
        page = fetch.get(
            series_ticker="KXNBATOTAL",
            limit=1000,
            min_close_ts=1792454400,
            max_close_ts=1797138000,
            **({"cursor": cursor} if cursor else {}),
        )
        for r in page["markets"]:
            tag = r["event_ticker"].split("-")[1]
            if tag not in tags:
                continue
            i = tags[tag]
            opened = datetime.fromisoformat(r["open_time"]).timestamp()
            spec = decode(r, "KXNBATOTAL", tag)
            if not spec or opened > cut[i]:
                continue
            k = r["ticker"]
            line = spec[1]
            j = pos[events[i]]
            require(
                k not in rows
                and r["status"] == "finalized"
                and cut[i] == d["cut"][j]
                and float(r["settlement_value_dollars"]) == int(d["totals"][j] > line),
                "wrong total identity or settlement",
            )
            rows[k] = dict(index=i, opened=opened, cut=int(cut[i]), line=line)
        cursor = page["cursor"]
        if not cursor:
            break
    require(
        not cursor
        and len(rows) == prior["counts"]["total"] == len(events) * 29
        and all(prior["raw"][k] == v for k, v in fetch.hashes.items()),
        "D2 drift",
    )
    return rows, events, cut


def run():
    rows, events, cut = metadata()
    fetch = Fetch()
    fetch.folder = ROOT / "bars"
    fetch.folder.mkdir(parents=True, exist_ok=True)
    keys = sorted(rows, key=lambda k: (rows[k]["index"], rows[k]["line"]))
    indexes = {k: i for i, k in enumerate(keys)}
    levels = np.array([rows[k]["line"] for k in keys]).reshape(-1, 29)
    require((np.diff(levels, axis=1) > 0).all(), "total strike order")
    arrays = np.empty((len(keys), len(OFFSETS), 5))
    for key, r in prices(2027, rows, fetch):
        j = indexes.pop(key)
        v = rows[key]
        arrays[j] = matrix(r, key, v["cut"], v["opened"], False)
    require(not indexes, "incomplete archive")
    path = ROOT / "totals.npz"
    np.savez_compressed(
        path,
        event=events,
        cut=cut,
        level=levels,
        ticker=np.array(keys).reshape(-1, 29),
        bars=arrays.reshape(len(events), 29, len(OFFSETS), 5),
    )
    write(ROOT / "sources.json", fetch.hashes)
    write(
        ROOT / "archive.json",
        dict(
            source=checksum(D2 / "game-archive.json"),
            plan=checksum(HERE / "plan.md"),
            panel=checksum(path),
            contracts=len(keys),
            batches=len(fetch.hashes),
            sources=checksum(ROOT / "sources.json"),
            games=len(events),
        ),
    )
    print("total panel", len(keys), flush=True)


if __name__ == "__main__":
    run()
