"""Reprice W18 against the pinned W17 comparison on exactly the same decisions."""

import json
import os

import numpy as np

from research.arena.data import checksum, require
from research.dispersion.pooled import limits
from research.dynamic.market import UNITS
from research.execution.attribution import attach, order
from research.possessions.market import KEYS, value
from research.possessions.players import original_panel
from research.prior.pooled import bootstrap
from research.visibility.archive import measure, one

from .replay import HERE, P17, ROOT, W17, save


def compare(here, root, field, label):
    """Evaluate one fixed challenger while keeping W17 and contract identity pinned."""
    sports = "sports_" + label
    pairs = ((sports, "sports_W17"), (label, "W17"), (label, "midpoint"))

    def metrics(d):
        good = np.isfinite(d["y"])
        yield good.astype(float)
        for k, ref in pairs:
            yield np.where(good, (d[k] - d["y"]) ** 2 - (d[ref] - d["y"]) ** 2, 0)
        for unit in UNITS:
            for _, _, profit, _ in measure(order(d, label, unit)):
                yield profit

    os.environ["STATSEYE_OFFLINE"] = "1"
    ref = json.loads((here / "replay.json").read_text())
    require(
        checksum(here / "plan.md") == ref["plan"] and checksum(W17 / "players.json") == ref["W17"],
        "replay drift",
    )

    def load(stat):
        path = root / (stat + ".npz")
        require(checksum(path) == ref["mass"][stat], "challenger mass drift")
        with np.load(path) as file:
            return file[field]

    original, *_ = original_panel()
    sub = original["year"] >= 2026
    d = {k: original[k][sub] for k in ("event", "pid", "cut", "y")}
    lookup = {(e, p): i for i, (e, p) in enumerate(zip(d["event"], d["pid"], strict=True))}
    require(len(lookup) == len(d["cut"]), "duplicate players")
    a, b = (value(d, lookup, prior, challenger=load) for prior in (True, False))
    for x in (a, b):
        require(label not in x and sports not in x, "label collision")
        x[label] = x.pop("extra_model")
        x[sports] = x.pop("sports_extra_model")
    both = attach(a, b)
    pin = json.loads((W17 / "market.json").read_text())
    path = P17 / "market.npz"
    require(checksum(path) == pin["file"], "market drift")
    with np.load(path) as file:
        for k in ("event", "ticker", "cut", *KEYS):
            require(np.array_equal(file[k], both[k]), "W17 pricing mismatch")
    result = dict(replay=checksum(here / "replay.json"), reference=checksum(W17 / "market.json"))
    for name, x in (("prior", a), ("recent", b), ("combined", both)):
        good = np.isfinite(x["y"])
        brier = {
            k: np.mean((x[k][good] - x["y"][good]) ** 2)
            for k in ("midpoint", "W17", "sports_W17", label, sports)
        }
        result[name] = dict(
            n=len(good),
            graded=int(good.sum()),
            brier=brier,
            execution={str(unit): one(x, label, unit) for unit in UNITS},
        )
        print(name, brier, flush=True)
    for group in ("game", "week"):
        draws, n = bootstrap(a, b, group, metrics)
        report = dict(n=n, comparisons={}, net={})
        for i, (key, base) in enumerate(pairs, 1):
            report["comparisons"][key + "_vs_" + base] = limits(
                draws[:, i] / draws[:, 0], len(pairs)
            )
        j = len(pairs) + 1
        for unit in UNITS:
            for delay, kind, _, _ in measure(order(a, label, unit)):
                report["net"][f"{unit}/{delay}/{kind}"] = limits(
                    draws[:, j], draws.shape[1] - len(pairs) - 1
                )
                j += 1
        require(j == draws.shape[1], "metric count")
        result[group] = report
    return result


def run():
    save("market", compare(HERE, ROOT, "online", "online"))


if __name__ == "__main__":
    run()
