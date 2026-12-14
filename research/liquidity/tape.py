"""W117. Pair integer trade sizes to independent minute bars, without imputing liquidity."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.passive.archive import trades
from research.passive.tape import CONTRACT, SECOND, decode

from .source import HERE, ROOT, SIGNALS, boundary, cache, panel, selection


def reconcile(tape, volume):
    """Half-open minute intervals. The order also excludes its first timestamp."""
    actual = np.zeros(5, dtype=np.int64)
    minute = tape[:, 0] // (60 * SECOND)
    use = minute < 5
    require((minute >= 0).all(), "early trade")
    np.add.at(actual, minute[use], tape[use, 2])
    expected = np.where(np.isfinite(volume), volume, 0) * CONTRACT
    require((abs(expected - np.rint(expected)) < 1e-6).all(), "off-grid quantity")
    return actual - np.rint(expected).astype(np.int64)


def collect(d, c, limit):
    valid, active, controls = selection(d)
    selected = valid & active
    selected[controls] = True
    n = len(valid)
    offset = np.zeros(n + 1, dtype=np.int64)
    parts = []
    blocked = total = 0
    residual = np.zeros((n, 5), dtype=np.int64)
    ids = set()
    for i in range(n):
        if selected[i]:
            key = str(d["ticker"][i])
            t = int(d["cut"][i])
            data = list(trades(c, key, t, limit))
            a, blocks = decode(data, key, t)
            total += len(data)
            ids.update(r["trade_id"] for r in data)
            require(len(ids) == total, "duplicate tape id")
            blocked += blocks
            residual[i] = reconcile(a, d["volume"][i])
            if not active[i]:
                require(
                    not ((a[:, 0] > 60 * SECOND) & (a[:, 0] < 300 * SECOND)).any(),
                    "unreported control trade",
                )
            parts.append(a)
            offset[i + 1] = len(a)
    tape = np.concatenate(parts)
    offset = offset.cumsum()
    require(offset[-1] == len(tape), "lost transaction")
    window = (tape[:, 0] > 60 * SECOND) & (tape[:, 0] < 300 * SECOND)
    info = dict(
        records=total,
        blocks=blocked,
        usable=len(tape),
        inside=int(window.sum()),
        matched_volume=int(tape[window, 2].sum()) / CONTRACT,
        checked=int(selected.sum()),
        activity=int((valid & active).sum()),
        controls=len(controls),
        valid=int(valid.sum()),
        unqueried=int((valid & ~selected).sum()),
        missing_volume=int((~np.isfinite(d["volume"][valid, 1:])).sum()),
        discrepant_bars=int((residual[:, 1:] != 0).sum()),
        discrepant_tickers=int(np.any(residual[:, 1:] != 0, axis=1).sum()),
        minute_one_difference=int((residual[:, 0] != 0).sum()),
    )
    return dict(
        ticker=d["ticker"], selected=selected, offsets=offset, tape=tape, residual=residual
    ), info


def run():
    pin = json.loads((HERE / "source.json").read_text())
    require(
        pin["plan"] == checksum(HERE / "plan.md")
        and pin["source"] == checksum(SIGNALS / "expanded.json"),
        "W117 source drift",
    )
    d = panel()
    c = cache()
    limit = boundary(c)
    require(limit == pin["boundary"], "cutoff drift")
    arrays, info = collect(d, c, limit)
    require(
        c.hashes == pin["raw"]
        and info["records"] == pin["records"]
        and info["checked"] == pin["selected"],
        "transaction drift",
    )
    file = ROOT / "tape.npz"
    np.savez_compressed(file, **arrays)
    write(
        ROOT / "tape.json", dict(info, source=checksum(HERE / "source.json"), file=checksum(file))
    )
    print(info)


def load():
    pin = json.loads((HERE / "tape.json").read_text())
    file = ROOT / "tape.npz"
    require(
        pin["source"] == checksum(HERE / "source.json") and pin["file"] == checksum(file),
        "W117 tape drift",
    )
    d = panel()
    with np.load(file) as rows:
        np.testing.assert_array_equal(d["ticker"], rows["ticker"])
        d.update(rows)
    return d


if __name__ == "__main__":
    run()
