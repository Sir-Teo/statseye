"""W25. Matched probabilities and delayed, fee-inclusive simulations on frozen quotes."""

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

from .fetch import HERE, ROOT

PAIRS = (("sports_W24", "sports_W19"), ("W24", "W19"), ("W24", "midpoint"))


def profits(d):
    for unit in UNITS:
        for model in ("W24", "W19"):
            for delay, kind, pnl, _ in measure(order(d, model, unit)):
                yield f"{unit}/{delay}/{kind}", model, pnl


def metrics(d):
    good = np.isfinite(d["y"])
    yield good.astype(float)
    for k, ref in PAIRS:
        yield np.where(good, (d[k] - d["y"]) ** 2 - (d[ref] - d["y"]) ** 2, 0)
    previous = {}
    for key, model, pnl in profits(d):
        if model == "W24":
            previous[key] = pnl
            yield pnl
        else:
            yield previous[key] - pnl


def main():
    os.environ["STATSEYE_OFFLINE"] = "1"
    base, cache = HERE.parent / "matchups", ROOT.parent / "matchups"
    pin = json.loads((HERE / "tails.json").read_text())
    old = json.loads((base / "replay.json").read_text())
    check = json.loads((base / "market.json").read_text())
    require(
        check["replay"]
        == checksum(base / "replay.json")
        == json.loads((HERE / "props.json").read_text())["reference"]
        and pin["inputs"] == checksum(HERE / "props.json")
        and old["state"] == checksum(base / "state.json")
        and checksum(cache / "state.npz") == json.loads((base / "state.json").read_text())["file"],
        "state drift",
    )
    with np.load(cache / "state.npz") as s:
        d = {k: s[k][s["year"] >= 2026] for k in ("pid", "event", "cut", "y")}
    lookup = {k: i for i, k in enumerate(zip(d["event"], d["pid"], strict=True))}
    require(len(lookup) == len(d["event"]), "duplicate candidates")

    def before(stat):
        path = cache / f"{stat}.npz"
        require(checksum(path) == old["mass"][stat], "W19 drift")
        with np.load(path) as f:
            return f["full"]

    def after(stat):
        path = ROOT / f"{stat}.npy"
        require(checksum(path) == pin["mass"][stat], "W24 drift")
        return np.load(path, mmap_mode="r")

    def panel(prior):
        left = value(d, lookup, prior, challenger=before)
        right = value(d, lookup, prior, challenger=after)
        for k in ("ticker", "event", "cut", *KEYS):
            require(np.array_equal(left[k], right[k]), "market alignment")
        for data, tag in [(left, "W19"), (right, "W24")]:
            for prefix in ("sports_", ""):
                right[prefix + tag] = data.pop(prefix + "extra_model")
        return right

    a, b = panel(True), panel(False)
    both = attach(a, b)
    require(not set(a["event"]).intersection(b["event"]), "overlap")
    file = ROOT.parent / "possessions" / "market.npz"
    ref = HERE.parent / "possessions" / "market.json"
    require(
        checksum(ref) == check["reference"]
        and checksum(file) == json.loads(ref.read_text())["file"],
        "reference drift",
    )
    with np.load(file) as f:
        for k in ("ticker", "event", "cut", *KEYS):
            require(np.array_equal(f[k], both[k]), "baseline drift")
    out = dict(
        plan=checksum(HERE / "lines.md"),
        inputs=checksum(HERE / "tails.json"),
        reference=checksum(base / "market.json"),
    )
    for name, x in [("prior", a), ("recent", b), ("combined", both)]:
        good = np.isfinite(x["y"])
        scores = {
            k: float(np.mean((x[k][good] - x["y"][good]) ** 2))
            for k in ("W19", "W24", "sports_W19", "sports_W24", "W17", "midpoint")
        }
        for k in ("W19", "sports_W19", "W17", "midpoint"):
            require(
                abs(check[name]["brier"][k.replace("W19", "matchup")] - scores[k]) < 1e-12,
                "W19 drift",
            )
        out[name] = dict(
            n=len(good),
            graded=int(good.sum()),
            brier=scores,
            execution={str(u): one(x, "W24", u) for u in UNITS},
        )
        print(name, scores, flush=True)
    passed = True
    labels = [(k, model) for k, model, _ in profits(both)]
    for group in ("game", "week"):
        draws, n = bootstrap(a, b, group, metrics)
        comparisons = {
            k + "_vs_" + ref: limits(draws[:, i] / draws[:, 0], len(PAIRS))
            for i, (k, ref) in enumerate(PAIRS, 1)
        }
        net, delta = {}, {}
        for (key, model), v in zip(labels, draws[:, 1 + len(PAIRS) :].T, strict=True):
            table = net if model == "W24" else delta
            table[key] = limits(v, len(labels) // 2)
        passed &= comparisons["W24_vs_midpoint"]["simultaneous"][1] < 0 and all(
            net[f"100/{delay}/worst"]["simultaneous"][0] > 0 for delay in DELAYS
        )
        out[group] = dict(n=n, comparisons=comparisons, net=net, change_vs_W19=delta)
    out["gate"] = passed
    (ROOT / "lines.json").write_text(
        json.dumps(out, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
