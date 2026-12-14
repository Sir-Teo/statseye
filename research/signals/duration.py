"""W106–107. Delayed updates and downstream outcome scores."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.flow.features import mid, width
from research.linked.data import subset
from research.linked.movement import interact
from statseye.residual import residual_replay

from .archive import HERE, ROOT
from .payout import paired
from .replay import score
from .transfer import PAIRS, load


def reissue(d, lag):
    require(lag in (1, 3), "bad reissue time")
    book = d["future"][:, lag - 1]
    use = np.isfinite(book).all(1)
    q = subset(d, use)
    p = mid(book[use])
    z = 0.5 - p
    stat = q["stat"]
    x = interact(stat, z, z**3, z * width(book[use]), p - q["midpoint"], z * q["age"])
    extra = interact(stat, q["sports"] - q["midpoint"])
    y = mid(q["future"][:, 4])
    cut = q["cut"] + lag * 60
    ready = np.where(np.isfinite(y), q["cut"] + 360, np.inf)
    forecasts = dict(carry=p)
    for k, a in (("control", x), ("sports", np.column_stack((x, extra)))):
        f = np.full(len(p), np.nan)
        for b in residual_replay(a, cut, ready, p, y, max_change=0.08, bounds=(0, 1)):
            f[b.indices] = b.forecast
        require(np.isfinite(f).all(), "missing predictions")
        forecasts[k] = f
    return q, forecasts, y


def report(d, p, y, lag=None):
    changes = (("sports", "control"), ("sports", "carry")) if lag else PAIRS
    out = {}
    for name, take in (("all", np.ones(len(y), bool)), ("outside", d["outside"])):
        losses = {k: (v[take] - y[take]) ** 2 for k, v in p.items()}
        table = dict(
            scores=paired(d["date"][take], losses, changes, 8 if lag else 6),
            exact=score(p, y, take),
        )
        if lag:
            table["volume"] = score(p, y, take & (d["volume"][:, lag - 1] > 0))
        else:
            table.update(
                fresh=score(p, y, take & (d["age"] == 0)),
                binary=score(p, y, take & np.isin(y, [0, 1])),
            )
        out[name] = table
    return out


def run():
    d = load()
    pin = json.loads((HERE / "transfer.json").read_text())
    path = ROOT / "transfer.npz"
    require(
        pin["file"] == checksum(path) and pin["source"] == checksum(HERE / "expanded.json"),
        "movement drift",
    )
    with np.load(path) as f:
        np.testing.assert_array_equal(d["ticker"], f["ticker"])
        pred = {k: f[k] for k in f if k != "ticker"}
    outcomes = report(d, pred, d["paid"])
    delays = {str(lag): report(*reissue(d, lag), lag) for lag in (1, 3)}
    write(
        ROOT / "duration.json",
        dict(
            plan=checksum(HERE / "duration.md"),
            source=checksum(HERE / "transfer.json"),
            delays=delays,
            outcomes=outcomes,
        ),
    )
    for key, table in dict(delays, outcomes=outcomes).items():
        print(key, table["all"]["exact"], table["outside"]["scores"])


if __name__ == "__main__":
    run()
