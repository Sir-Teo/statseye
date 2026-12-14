"""W182. Forecast later midpoints on exactly the same one-cent contracts."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.flow.features import mid
from research.lateprops.archive import HERE as W0
from research.lateprops.archive import ROOT as P0
from research.lateprops.grade import influence, paired, summarize
from research.lateprops.movement import marks
from research.lateprops.quotes import LEADS, decision, inputs
from research.lateprops.response import carry
from research.linked.movement import issue

from .forecast import HERE, ROOT, load
from .market import designs


def run():
    tab, a, bars = inputs()
    results = {}
    for h in LEADS:
        d, x = decision(a, tab, bars, h)
        v = designs(d, x, load(d, h)[0])
        siblings = np.column_stack(
            [v["ladder"], v["binary_sibling"][:, 6:], v["normal_sibling"][:, 6:]]
        )
        design = dict(ladder=x, W24=v["ladder"], sibling=siblings, full=v["full"])
        path = bars[d["index"], 31 - h : 36 - h]
        target = mid(path[:, -1])
        pred, audit = issue(d, design, target, 5)
        if h == 14:
            pin = json.loads((W0 / "movement.json").read_text())
            require(pin["file"] == checksum(P0 / "motion.npz"), "movement input drift")
            with np.load(P0 / "motion.npz") as prev:
                for k in ("ladder", "W24"):
                    np.testing.assert_allclose(pred[k], prev[k], atol=1e-12, rtol=0)
        r = results[str(h)] = dict(
            audit=audit, marks={k: marks(d, target, p) for k, p in pred.items()}
        )
        for name, y in [("exact", target), ("carried", mid(carry(d["ask"], path)[:, -1]))]:
            loss = {k: (z - y) ** 2 for k, z in dict(midpoint=d["midpoint"], **pred).items()}
            labels = list(loss)
            pairs = [(k, b) for j, k in enumerate(labels) for b in labels[:j]]
            r[name] = dict(
                n=int(np.isfinite(y).sum()),
                scores=summarize(d, loss),
                tests=paired(d, loss, pairs),
                impact={k: influence(d, loss[k] - loss["midpoint"]) for k in pred},
            )
        print(h, r["exact"]["scores"]["all"]["mse"], r["marks"]["full"])
    write(ROOT / "movement.json", dict(forecast=checksum(HERE / "forecast.json"), results=results))


if __name__ == "__main__":
    run()
