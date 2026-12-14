"""W383. Only the original tight quarter signals determine the tape universe."""

import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import intents
from research.intermission import market
from research.passive.archive import Cache, trades
from research.passive.tape import CONTRACT, SECOND, decode
from research.realtime.grade import revise
from research.replication import market as previous

HERE = Path(__file__).parent
ROOT = Path(".data/halftape")
PLAN = "7a25ebb8068cc23b9f89583b3e9f52e2410b5466322890717af1c59e70ecae58"


def selected(key):
    require(key in ("recent", "earlier") and checksum(HERE / "plan.md") == PLAN, "changed panel")
    recent = key == "recent"
    d, bars = market.attach() if recent else previous.historical()
    tight = market.pools(d)["tight"]
    quarter = revise(d["role"], d["market"], 0.25)
    take, side, edge = intents(quarter, bars[:, 3, :2], tight)
    one = market.choose(d, take, -edge, player=True)
    source = market.HERE / "execution.json" if recent else previous.HERE / "historical.json"
    ref = json.loads(source.read_text())["results"]
    info = (ref if recent else ref["paper"])["tight"]["quarter"]
    require(
        info["player"]["1"]["signals"] == one.sum() and info["all"]["1"]["signals"] == take.sum(),
        "changed signals",
    )
    tab = {k: d[k][take] for k in ("event", "cut", "ticker", "paid", "actual", "first", "after")}
    tab.update(one=one[take], side=side[take])
    return tab, bars[take], checksum(source)


def verify(a, bars):
    volume = np.zeros(5, int)
    first = a[a[:, 0] < 300 * SECOND]
    np.add.at(volume, first[:, 0] // (60 * SECOND), first[:, 2])
    expected = bars[4:9, 4]
    diff = volume - np.rint(np.nan_to_num(expected, nan=0) * CONTRACT).astype(int)
    return diff


def run(key, download):
    d, bars, pin = selected(key)
    folder = ROOT / key
    folder.mkdir(exist_ok=True, parents=True)
    cache = Cache(download)
    cache.folder = folder / "raw"
    cache.folder.mkdir(exist_ok=True)
    boundary = datetime.fromisoformat(
        cache.get("historical/cutoff")["trades_created_ts"]
    ).timestamp()
    records = []
    diff = []
    skipped = 0
    offsets = [0]
    for i, k in enumerate(d["ticker"]):
        t = int(d["cut"][i])
        a, n = decode(trades(cache, str(k), t, boundary), k, t)
        skipped += n
        diff.append(verify(a, bars[i]))
        a = a[a[:, 0] < 300 * SECOND]
        records.append(a)
        offsets.append(offsets[-1] + len(a))
        if i % 25 == 0 or i + 1 == len(bars):
            print(key, i + 1, len(bars), flush=True)
    diff = np.array(diff).reshape(-1, 5)
    path = folder / "trades.npz"
    np.savez_compressed(
        path,
        table=np.concatenate(records) if records else np.empty((0, 4), int),
        offsets=np.array(offsets),
        ticker=d["ticker"],
        diff=diff,
    )
    write(folder / "sources.json", cache.hashes)
    write(
        folder / "archive.json",
        dict(
            plan=PLAN,
            signals=pin,
            file=checksum(path),
            sources=checksum(folder / "sources.json"),
            boundary=boundary,
            contracts=len(bars),
            records=offsets[-1],
            skipped_blocks_25min=skipped,
            missing=int((~np.isfinite(bars[:, 4:, 4])).sum()),
            different=int((diff != 0).sum()),
            affected=int((diff != 0).any(1).sum()),
            abs_error=int(abs(diff).sum()),
        ),
    )


def load(key):
    d, bars, pin = selected(key)
    ref = json.loads((HERE / key / "archive.json").read_text())
    path = ROOT / key / "trades.npz"
    require(
        checksum(path) == ref["file"]
        and ref["signals"] == pin
        and ref["sources"] == checksum(HERE / key / "sources.json")
        and ref["plan"] == PLAN,
        "altered archive",
    )
    with np.load(path) as f:
        np.testing.assert_array_equal(d["ticker"], f["ticker"])
        offsets = f["offsets"]
        tape = f["table"]
        d["clean"] = (f["diff"] == 0).all(1)
    return d, bars, [tape[a:b] for a, b in zip(offsets[:-1], offsets[1:], strict=True)]


if __name__ == "__main__":
    run(sys.argv[1], "--download" in sys.argv)
