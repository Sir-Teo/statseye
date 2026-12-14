"""W353. Acquire the complete fixed set of historical halftime marks."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.intermission import archive as previous
from research.intermission.plays import load
from research.prior import archive as old
from research.prior.candles import checkpoint

HERE = Path(__file__).parent
ROOT = Path(".data/replication")
PLAN = "ccdf152b7bba0e6b43936bb2996fd556662c53b67362adc7b8d53388b484bb22"
START = int(datetime(2026, 1, 5, tzinfo=UTC).timestamp())


def eligible(d):
    return (d["year"] == 2026) & (d["at"] >= START)


def candidates():
    ref = json.loads((old.HERE / "selection.json").read_text())
    path = old.ROOT / "selected.json"
    require(
        checksum(path) == ref["strikes"] and checksum(HERE / "design.md") == PLAN,
        "changed selection",
    )
    d = load()
    index = {(d["event"][i], d["pid"][i]): i for i in np.flatnonzero(eligible(d))}
    require(len(index) == eligible(d).sum(), "duplicate player game")
    rows = []
    for r in json.loads(path.read_text()):
        i = index.get((r["event"], r["pid"]))
        if i is None:
            continue
        require(d["cut"][i] == r["cut"], "pregame drift")
        rows.append(dict(r, at=int(d["at"][i]), row=int(i)))
    require(len({r["ticker"] for r in rows}) == len(rows) == 10173, "different cohort")
    require(len({(r["row"], r["stat"]) for r in rows}) == len(rows), "multiple strikes")
    return rows


def run():
    rows = candidates()
    ROOT.mkdir(exist_ok=True, parents=True)
    cache = old.Cache(ROOT / "raw", delay=0.25)
    table = np.empty((len(rows), 9, 5))
    for i, r in enumerate(rows):
        k = r["ticker"]
        t = r["at"]
        raw = cache.get(
            "/" + k + "/candlesticks", start_ts=t - 180, end_ts=t + 300, period_interval=1
        )
        require(raw["ticker"] == k, "historical ticker changed")
        table[i] = previous.extract(raw["candlesticks"], t)
        if i == 0 or (i + 1) % 100 == 0 or i + 1 == len(rows):
            progress = dict(received=i + 1, total=len(rows), utc=datetime.now(UTC).isoformat())
            checkpoint(progress, ROOT / "progress.json")
            print(progress, flush=True)
    require(len(cache.hashes) == len(rows), "missing hashes")
    path = ROOT / "candles.npz"
    np.savez_compressed(
        path,
        table=table,
        ticker=np.array([r["ticker"] for r in rows]),
        at=np.array([r["at"] for r in rows]),
    )
    write(ROOT / "sources.json", cache.hashes)
    write(
        ROOT / "archive.json",
        dict(
            plan=PLAN,
            file=checksum(path),
            sources=checksum(ROOT / "sources.json"),
            cohort=hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
            games=len(set(r["event"] for r in rows)),
            contracts=len(rows),
        ),
    )


if __name__ == "__main__":
    run()
