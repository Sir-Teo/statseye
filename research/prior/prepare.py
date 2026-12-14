"""Forecast every preselected historical contract before joining exchange observations."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.dynamic.state import ROOT as W2
from research.dynamic.transfer import probability
from research.frontier.robustness import predict
from research.walkforward.longrun import sample
from statseye.learn import STATS

from .archive import HERE, ROOT


def run():
    pins = json.loads((HERE / "selection.json").read_text())
    require(checksum(ROOT / "selected.json") == pins["strikes"], "strikes drift")
    rows = json.loads((ROOT / "selected.json").read_text())
    d = sample()
    ids = np.array([r["index"] for r in rows])
    game = d["pg"][ids]
    require(
        np.array_equal(d["event"][game], [r["event"] for r in rows])
        and np.array_equal(d["pids"][ids], [r["pid"] for r in rows])
        and np.array_equal(d["cut"][game], [r["cut"] for r in rows]),
        "different identities",
    )
    stat = np.array([r["stat"] for r in rows])
    strikes = np.array([r["threshold"] for r in rows])
    ref = json.loads((W2 / "players.json").read_text())
    require(
        checksum(W2 / "means.npz") == ref["means"]
        and pins["model"] == ref["inner"]["2026"]["chosen"],
        "different forecasts",
    )
    with np.load(W2 / "means.npz") as m:
        ind = probability(d, m[pins["model"]], 2026, ids, stat, strikes)
        flags = m["flags"][ids]
    artifact = Path(".data/frontier/opportunity-2026.npz")
    require(
        checksum(artifact) == "16a6d819838f03a10083f72b2615073d017b6484c8d69043ee47a52540c2e23e",
        "changed D1",
    )
    with np.load(artifact) as saved:
        require(saved["year"].item() == 2026, "wrong year")
        pmf = predict(dict(saved), d["px"][ids])
    own = np.full(len(rows), np.nan)
    for s in np.unique(stat):
        ix = np.flatnonzero(stat == s)
        tail = pmf[s][:, ::-1].cumsum(1)[:, ::-1]
        own[ix] = np.column_stack((tail, np.zeros(len(tail))))[
            ix, np.minimum(strikes[ix], tail.shape[1])
        ]
    outcome = d["py"][ids, [STATS.index(k) for k in stat]]
    y = np.where(d["py"][ids, 0] > 0, (outcome >= strikes).astype(float), np.nan)
    require(
        np.isfinite(own).all() and (d["ready"][game] == d["cut"][game] + 45000).all(),
        "invalid released label",
    )
    dest = ROOT / "forecasts.npz"
    np.savez(dest, ticker=np.array([r["ticker"] for r in rows]), own=own, ind=ind, flags=flags, y=y)
    print(checksum(dest))


if __name__ == "__main__":
    run()
