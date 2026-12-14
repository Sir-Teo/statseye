"""Reprice the same contracts and repeat the historical delayed execution rules."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.dynamic.market import execution, game_tests, price_models
from research.frontier.counts import STATS5
from research.redistribution.market import W2, lines
from research.stints.source import ROOT as P12
from research.tight.analysis import paired
from research.walkforward.props import imply, panel

from .forecasts import KEYS, load
from .risk import HERE, ROOT, W12, save


def inputs(d):
    data, _, index, _, risk = load()
    sub = np.flatnonzero(data["year"] == 2027)
    lookup = {(data["event"][i], data["pid"][i]): j for j, i in enumerate(sub)}
    require(len(lookup) == len(sub), "duplicate candidates")
    ix = np.array([lookup[key] for key in zip(d["event"], d["pid"], strict=True)])
    pos = sub[ix]
    require(np.array_equal(data["cut"][pos], d["cut"]), "clock drift")
    with np.load(W2 / "means.npz") as f:
        flags = f["flags"][index[pos]]
    pin = json.loads((HERE / "forecasts.json").read_text())
    sports = {key: np.full(len(ix), np.nan) for key in KEYS}
    for stat in STATS5:
        path = ROOT / (stat + ".npz")
        require(checksum(path) == pin["files"][stat], "changed mass")
        use = d["stat"] == stat
        with np.load(path) as f:
            for k in KEYS:
                p = f[k][ix[use]]
                tail = p[:, ::-1].cumsum(1)[:, ::-1]
                q = np.column_stack((tail, np.zeros(len(p))))[
                    np.arange(len(p)), np.minimum(p.shape[1], d["threshold"][use])
                ]
                sports[k][use] = np.clip(q, 0, 1)
    require(all(np.isfinite(p).all() for p in sports.values()), "missing prices")
    return sports, flags, risk["risk"][pos, 0] >= 5.5


def eligible(table):
    return len(table) == 6 and all(
        r["net"] > 0 and r["game_interval"][0] > 0 and r["without_best"] > 0 for r in table.values()
    )


def run():
    rows, d, idx, pmfs, cut, actual = panel()
    ix, good, asks, future, paid = lines(d)
    sports, flags, high = inputs(d)
    signal = imply(rows, idx, pmfs, cut, actual)
    ref = json.loads((W12 / "market.json").read_text())
    require(checksum(P12 / "prices.npz") == ref["file"], "prices drift")
    with np.load(P12 / "prices.npz") as f:
        require(
            np.array_equal(f["ticker"], d["ticker"])
            and np.allclose(f["sports_slots"], sports["W12"], rtol=0, atol=1e-10),
            "W12 alignment",
        )
        prior = f["slots"]
    corrected = {"midpoint": d["midpoint"]}
    for k, p in sports.items():
        corrected[k] = price_models(d, signal, p, flags)[0]["dynamic_lag"]
    require(
        np.allclose(corrected["W12"], prior, atol=1e-10, rtol=0, equal_nan=True),
        "price model drift",
    )
    report = {}
    for key, values in (("raw", dict(sports, midpoint=d["midpoint"])), ("corrected", corrected)):
        detail = {}
        for group, mask in (("all", good), ("high", good & high), ("other", good & ~high)):
            detail[group] = paired(
                d["event"][mask],
                d["cut"][mask],
                d["y"][mask],
                {k: v[mask] for k, v in values.items()},
                detail=True,
            )
        tests = game_tests(d, good, {"W1" if k == "W12" else k: v for k, v in values.items()})
        for name, v in tests.items():
            detail["vs_" + ("W12" if name == "W1" else name)] = {
                "W12" if k == "W1" else k: b for k, b in v.items()
            }
        report[key] = detail
        print(key, detail["all"]["brier"])
    net = execution(d, corrected, np.zeros(len(good)), ix, asks, future, paid)
    require(net["W12"] == ref["execution"]["slots"], "W12 cost mismatch")
    for k, v in net.items():
        print(k, [round(r["net"], 3) for r in v.values()])
    np.savez(
        ROOT / "prices.npz",
        ticker=d["ticker"],
        **corrected,
        **{"sports_" + k: v for k, v in sports.items()},
    )
    gate = dict(
        pricing=all(
            report["corrected"][k]["full"]["simultaneous"][1] < 0 for k in ("vs_midpoint", "vs_W12")
        ),
        execution=eligible(net["full"]),
    )
    save(
        "market",
        dict(
            n=len(ix), scores=report, execution=net, gate=gate, prices=checksum(ROOT / "prices.npz")
        ),
    )
    print(gate)


if __name__ == "__main__":
    run()
