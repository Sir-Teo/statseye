"""Rebuild each decision using only the six most recent bars per strike."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.bridge.transfer import build
from research.flow.features import mid
from research.linked.ladder import features

from .archive import HERE, ROOT, W42
from .pricing import load

LEADS = (14, 12, 10)


def books(d):
    pin = json.loads((HERE / "archive.json").read_text())
    require(
        pin["upstream"] == checksum(W42 / "players.npz")
        and pin["panel"] == checksum(ROOT / "bars.npz")
        and pin["sources"] == checksum(ROOT / "sources.json"),
        "late price input drift",
    )
    a = build(True)
    with np.load(ROOT / "bars.npz") as f:
        for k in ("i", "j", "ticker"):
            np.testing.assert_array_equal(f[k], d[k])
        bars = f["bars"]
    i, j = d["i"], d["j"]
    old = a["bars"][i, j, -1]
    np.testing.assert_allclose(bars[:, 0, :2], old[:, :2], rtol=0, atol=1e-12)
    bars[:, 0] = old
    require(bars.shape == (len(i), 26, 5), "clock length")
    return a, bars


def decision(a, tab, bars, lead):
    """Issue from bars up to this lead. A cleared book cannot be carried."""
    minute = 30 - lead
    require(5 <= minute < bars.shape[1], "incomplete decision history")
    i, j = tab["i"], tab["j"]
    window = np.full((*a["levels"].shape, 6, 5), np.nan)
    window[..., 4] = 0
    window[i, j] = bars[:, minute - 5 : minute + 1]
    d, x, row, col = features(dict(a, bars=window), 5, a["cut"] + minute * 60)
    pos = np.full(a["levels"].shape, -1, int)
    pos[i, j] = np.arange(len(i))
    use = pos[row, col]
    require((use >= 0).all() and len(set(use)) == len(use), "unmapped selection")
    np.testing.assert_array_equal(d["cut"], tab["t30"][use] + minute * 60)
    np.testing.assert_array_equal(d["event"], tab["event"][use])
    d.update({k: v[use] for k, v in tab.items()})
    d["index"] = use
    d["ask"] = bars[use, minute - d["age"].astype(int), :2]
    require((d["age"] <= 2).all(), "stale quote")
    np.testing.assert_allclose(mid(d["ask"]), d["midpoint"], atol=1e-12, rtol=0)
    return d, x["ladder"]


def execution_data(d, bars, lead):
    j = 30 - lead
    path = bars[d["index"], j + 1 : j + 6]
    require(path.shape[1] == 5, "short future")
    return dict(
        close=path[:, :, :2],
        volume=path[:, :, 3],
        target=mid(path[:, 4]),
        later=mid(bars[d["index"], -1]),
    )


def inputs():
    d = load()
    a, bars = books(d)
    return d, a, bars
