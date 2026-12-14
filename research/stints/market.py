"""T−30 price replay. No observed starter assignment is admissible here."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.dynamic.market import execution, game_tests, price_models
from research.dynamic.transfer import probability
from research.redistribution.market import W2, lines
from research.redistribution.score import combine
from research.tight.analysis import paired
from research.walkforward.props import imply, panel

from .fit import PRE
from .score import P11, W11, load
from .source import ROOT, save


def inputs(d):
    data, means, w4, _ = load()
    require(set(means) == {"W11", *PRE}, "ineligible forecast")
    a, index, forecasts = combine(data, dict(W4=w4, **means))
    keys = {(data["event"][j], data["pid"][j]): j for j in np.flatnonzero(data["year"] == 2027)}
    ix = np.array([keys[k] for k in zip(d["event"], d["pid"], strict=True)])
    positions = index[ix]
    require(np.array_equal(a["cut"][a["pg"][positions]], d["cut"]), "forecast clock mismatch")
    with np.load(W2 / "means.npz") as f:
        flags = f["flags"][positions]
    return {
        k: probability(a, forecasts[k], 2027, positions, d["stat"], d["threshold"]) for k in means
    }, flags


def run():
    rows, d, idx, pmfs, cut, actual = panel()
    ix, good, asks, future, paid = lines(d)
    sports, flags = inputs(d)
    signal = imply(rows, idx, pmfs, cut, actual)
    archived = json.loads((W11 / "market.json").read_text())
    require(checksum(P11 / "prices.npz") == archived["forecast"], "input drift")
    models = {"midpoint": d["midpoint"]}
    for k, v in sports.items():
        pp, _ = price_models(d, signal, v, flags)
        models[k] = pp["dynamic_lag"]
    with np.load(P11 / "prices.npz") as ref:
        require(
            np.array_equal(d["ticker"], ref["ticker"])
            and np.array_equal(ix, ref["index"])
            and np.array_equal(good, ref["graded"])
            and np.array_equal(sports["W11"], ref["sports_pairs"])
            and np.array_equal(models["W11"], ref["pairs"], equal_nan=True),
            "original forecasts drift",
        )
        changed = ref["changed"]
    scores = {}
    for name, mask in dict(all=good, news=good & changed, other=good & ~changed).items():
        report = {}
        for label, values in (("raw", dict(sports, midpoint=d["midpoint"])), ("corrected", models)):
            report[label] = paired(
                d["event"][mask],
                d["cut"][mask],
                d["y"][mask],
                {k: v[mask] for k, v in values.items()},
                detail=True,
            )
            tests = game_tests(d, mask, {"W1" if k == "W11" else k: v for k, v in values.items()})
            for key, val in tests.items():
                report[label + "_vs_" + ("W11" if key == "W1" else key)] = {
                    "W11" if k == "W1" else k: v for k, v in val.items()
                }
        scores[name] = report
    net = execution(d, models, np.zeros(len(good)), ix, asks, future, paid)
    require(net["W11"] == archived["execution"]["pairs"], "W11 execution drift")
    np.savez(
        ROOT / "prices.npz",
        ticker=d["ticker"],
        **models,
        **{"sports_" + k: v for k, v in sports.items()},
    )
    save(
        "market", dict(n=len(ix), scores=scores, execution=net, file=checksum(ROOT / "prices.npz"))
    )
    for kind in ("raw", "corrected"):
        print(kind, scores["all"][kind]["brier"])
    for k, v in net.items():
        print(k, [round(r["net"], 3) for r in v.values()])


if __name__ == "__main__":
    run()
