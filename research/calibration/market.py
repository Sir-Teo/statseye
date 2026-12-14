"""W64. Compare the same charged contracts and delay scenarios as W25."""

import json
import os

import numpy as np

from research.arena.data import checksum, require
from research.dispersion.pooled import limits
from research.dynamic.market import DELAYS, UNITS
from research.execution.attribution import attach, order
from research.possessions.market import KEYS, value
from research.prior.pooled import bootstrap
from research.visibility.archive import measure, one

from .common import HERE, ROOT, save
from .props import CACHE, PREV, inputs, mass

PAIRS = (("sports_W63", "sports_W24"), ("W63", "W24"), ("W63", "midpoint"))


def returns(d):
    for unit in UNITS:
        for delay, kind, v, _ in measure(order(d, "W63", unit)):
            yield f"{unit}/{delay}/{kind}", v


def measures(d):
    good = np.isfinite(d["y"])
    yield good.astype(float)
    for k, ref in PAIRS:
        yield np.where(good, (d[k] - d["y"]) ** 2 - (d[ref] - d["y"]) ** 2, 0)
    for _, v in returns(d):
        yield v


def main():
    os.environ["STATSEYE_OFFLINE"] = "1"
    d, pin = inputs()
    new = json.loads((HERE / "props.json").read_text())
    check = json.loads((PREV / "lines.json").read_text())
    require(check["inputs"] == checksum(PREV / "tails.json") == new["reference"], "W24 drift")
    lookup = {k: i for i, k in enumerate(zip(d["event"], d["pid"], strict=True))}
    require(len(lookup) == len(d["pid"]), "duplicated candidate")

    def panel(prior):
        a = value(d, lookup, prior, challenger=lambda s: mass(CACHE, pin, s))
        b = value(d, lookup, prior, challenger=lambda s: mass(ROOT, new, s))
        for k in ("ticker", "event", "cut", "paid", "future", "y", *KEYS):
            np.testing.assert_array_equal(a[k], b[k])
        for data, name in [(a, "W24"), (b, "W63")]:
            for prefix in ("sports_", ""):
                b[prefix + name] = data.pop(prefix + "extra_model")
        return b

    a, b = panel(True), panel(False)
    require(not set(a["event"]).intersection(b["event"]), "overlap")
    both = attach(a, b)
    report = {}
    for key, dataset in [("prior", a), ("recent", b), ("combined", both)]:
        good = np.isfinite(dataset["y"])
        scores = {
            k: float(np.mean((dataset[k][good] - dataset["y"][good]) ** 2))
            for k in ("W24", "sports_W24", "W63", "sports_W63", "midpoint", "W17")
        }
        for k in check[key]["brier"].keys() & scores.keys():
            require(abs(scores[k] - check[key]["brier"][k]) < 1e-12, "W25 drift")
        report[key] = dict(
            brier=scores,
            n=len(good),
            graded=int(good.sum()),
            execution={str(u): one(dataset, "W63", u) for u in UNITS},
        )
        print(key, scores, flush=True)
    labels = [k for k, _ in returns(both)]
    passed = True
    for group in ("game", "week"):
        draws, n = bootstrap(a, b, group, measures)
        comparisons = {
            k + "_vs_" + ref: limits(draws[:, i] / draws[:, 0], len(PAIRS))
            for i, (k, ref) in enumerate(PAIRS, 1)
        }
        net = {
            k: limits(v, len(labels))
            for k, v in zip(labels, draws[:, 1 + len(PAIRS) :].T, strict=True)
        }
        report[group] = dict(n=n, comparisons=comparisons, net=net)
        passed &= comparisons["W63_vs_midpoint"]["simultaneous"][1] < 0 and all(
            net[f"100/{delay}/worst"]["simultaneous"][0] > 0 for delay in DELAYS
        )
    save(
        "market",
        gate=bool(passed),
        reference=checksum(PREV / "lines.json"),
        inputs=checksum(HERE / "props.json"),
        **report,
    )


if __name__ == "__main__":
    main()
