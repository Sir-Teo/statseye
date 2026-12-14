"""W244. Walk forward by release time, independently for each decision horizon."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from statseye.residual import residual_replay

from .archive import HERE, ROOT
from .market import grade, panels, revisions


def designs(d, raw):
    q = d["midpoint"]
    z = q - 0.5
    price = np.column_stack((np.full_like(q, 0.025), z, z**3, 0.02 * d["age"]))
    sports = np.column_stack((raw["W24raw"] - q, raw["D1raw"] - q))
    rev = revisions(raw)
    game = np.column_stack(
        [rev[k] for k in ("D1_level30", "W24_level30", "D1_change", "W24_change", "W24_simple")]
    )
    full = np.column_stack((price, sports, game))
    keys = np.rec.fromarrays([d["event"], d["pid"]])
    _, ix, counts = np.unique(keys, return_inverse=True, return_counts=True)
    return dict(
        price=(price, None),
        sports=(sports, None),
        game=(game, None),
        full=(full, None),
        balanced=(full, 1 / counts[ix]),
    )


def predict(d, x, weights, ready, y):
    p = np.empty(len(y))
    for batch in residual_replay(
        x,
        d["cut"],
        ready,
        d["midpoint"],
        y,
        weights=weights,
        penalty=2,
        max_change=0.08,
        bounds=(0, 1),
    ):
        p[batch.indices] = batch.forecast
    return p


def evaluate(d, raw, path, lag):
    pivot = np.median(np.unique(d["cut"]))
    early = d["cut"] <= pivot
    ready = d["ready"] + lag * 3600
    y = d["paid"].astype(float)
    flipped = np.where(ready > pivot, 1 - y, y)
    p = {}
    changed = {}
    for k, (x, w) in designs(d, raw).items():
        p[k] = predict(d, x, w, ready, y)
        check = predict(d, x, w, ready, flipped)
        np.testing.assert_array_equal(p[k][early], check[early])
        changed[k] = int(np.count_nonzero(p[k] != check))
        require(changed[k] > 0, "mutation had no effect after release")
    result = grade(d, p, path)
    loss = {k: (v - y) ** 2 for k, v in dict(midpoint=d["midpoint"], **p).items()}
    return dict(
        result,
        changed_later=changed,
        pivot=pivot,
        control=paired(d, loss, [(k, "price") for k in p if k != "price"]),
        halves={k: [v[early].mean(), v[~early].mean()] for k, v in loss.items()},
    )


def run():
    results = {}
    for h, d, raw, path in panels():
        results[h] = {}
        for lag in (0, 48):
            v = evaluate(d, raw, path, lag)
            results[h][str(lag)] = v
            print(h, lag, v["payout"]["mse"], v["execution"]["passed"], flush=True)
    write(
        ROOT / "adaptive.json",
        dict(
            plan=checksum(HERE / "adaptive.md"),
            source=checksum(HERE / "market.json"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
