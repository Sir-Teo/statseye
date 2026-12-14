"""Reprice the original W4 panel under the weekly opportunity adjustments."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.dynamic.market import execution, game_tests, price_models
from research.dynamic.state import DAY
from research.dynamic.transfer import probability
from research.edge.models import week_start
from research.edge.selection import build
from research.rotation.market import W2
from research.tight.analysis import paired
from research.walkforward.props import imply, panel

from .features import P4, ROOT, W4, save
from .score import combine, load


def lines(d):
    offers, prices, _, paid, _ = build()
    lookup = {k: i for i, k in enumerate(d["ticker"])}
    ix = np.array([lookup[r[4]] for r in offers])
    t, q, width = d["cut"], d["midpoint"], d["width"]
    use = (
        (week_start(t) >= t.min() + 21 * DAY)
        & (d["age"] >= 0)
        & (d["age"] <= 120)
        & (width <= 0.01 + 1e-10)
    )
    good = use & np.isfinite(d["y"])
    require(
        good.sum() == 5209 and len(ix) == 5253 and set(ix) == set(np.flatnonzero(use)),
        "price population drift",
    )
    future = np.full((len(t), 3, 2), np.nan)
    future[ix] = prices[:, :3]
    asks = np.column_stack((q + width / 2, 1 - q + width / 2))
    return ix, good, asks, future, paid


def inputs(d):
    data, means = load()
    a, index, forecasts = combine(data, means)
    keys = {(data["event"][j], data["pid"][j]): j for j in np.flatnonzero(data["year"] == 2027)}
    ix = np.array([keys[k] for k in zip(d["event"], d["pid"], strict=True)])
    positions = index[ix]
    require(np.array_equal(a["cut"][a["pg"][positions]], d["cut"]), "forecast clock mismatch")
    with np.load(W2 / "means.npz") as f:
        flags = f["flags"][positions]
    sports = {
        k: probability(a, v, 2027, positions, d["stat"], d["threshold"])
        for k, v in forecasts.items()
    }
    return sports, flags, data["changed"][ix]


def run():
    rows, d, idx, pmfs, cut, actual = panel()
    ix, good, asks, future, paid = lines(d)
    sports, flags, changed = inputs(d)
    signal = imply(rows, idx, pmfs, cut, actual)
    archived = json.loads((W4 / "market.json").read_text())
    require(checksum(P4 / "market.npz") == archived["forecast"], "W4 file drift")
    prior = archived["runs"]["stack"]
    models = {"midpoint": d["midpoint"]}
    with np.load(P4 / "market.npz") as ref:
        require(np.array_equal(d["ticker"], ref["ticker"]), "ticker mismatch")
        for k, v in sports.items():
            pp, _ = price_models(d, signal, v, flags)
            if k == "W4":
                require(
                    np.allclose(
                        pp["dynamic_lag"],
                        ref["stack_dynamic_lag"],
                        atol=1e-10,
                        rtol=0,
                        equal_nan=True,
                    ),
                    "W4 price correction mismatch",
                )
                models["W1"] = pp["W1"]
            models[k] = pp["dynamic_lag"]
    raw = dict(sports, midpoint=d["midpoint"])

    def score(values, m, ref):
        return paired(
            d["event"][m],
            d["cut"][m],
            d["y"][m],
            {k: v[m] for k, v in values.items()},
            ref=ref,
            detail=True,
        )

    forecasts = score(raw, good, "W4")
    pin = json.loads((W4 / "scores.json").read_text())["quotes"]["brier"]["stack"]
    require(abs(forecasts["brier"]["W4"] - pin) < 1e-10, "W4 conditional probability drift")
    corrected = score(models, good, "midpoint")
    tests = game_tests(d, good, models)
    paired_w4 = game_tests(d, good, dict(models, W1=models["W4"]))["W1"]
    figures = execution(d, models, np.zeros(len(good)), ix, asks, future, paid)
    require(figures["W4"] == prior["execution"]["dynamic_lag"], "execution drift")
    detail = {}
    for name, mask in dict(changed=changed, other=~changed).items():
        use = mask[ix]
        detail[name] = dict(
            sports=score(raw, good & mask, "W4"),
            corrected=score(models, good & mask, "midpoint"),
            decisions=int(use.sum()),
            execution=execution(d, models, np.zeros(len(good)), ix[use], asks, future, paid[use]),
        )
    np.savez(
        ROOT / "prices.npz",
        ticker=d["ticker"],
        index=ix,
        graded=good,
        changed=changed,
        **models,
        **{"sports_" + k: v for k, v in sports.items()},
    )
    save(
        "market",
        dict(
            n=int(len(ix)),
            sports=forecasts,
            corrected=corrected,
            tests=tests,
            vs_W4=paired_w4,
            execution=figures,
            cohorts=detail,
            forecast=checksum(ROOT / "prices.npz"),
        ),
    )
    print(forecasts["brier"])
    print(corrected["brier"])
    for k, v in figures.items():
        print(k, [round(r["net"], 3) for r in v.values()])


if __name__ == "__main__":
    run()
