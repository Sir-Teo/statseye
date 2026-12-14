"""Pin and align W24, W25, W17 and W14 questions before estimation."""

import json
import os
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import inputs
from research.edge.models import week_start
from research.execution.attribution import attach
from research.joint.quoted import quotes
from research.prior.pooled import archives

HERE = Path(__file__).parent
ROOT = Path(".data/linked")


def save(name, **data):
    ROOT.mkdir(exist_ok=True, parents=True)
    (ROOT / (name + ".json")).write_text(
        json.dumps(
            dict(data, plan=checksum(HERE / "plan.md")), sort_keys=True, allow_nan=False, indent=2
        )
        + "\n"
    )


def build():
    os.environ["STATSEYE_OFFLINE"] = "1"
    q = quotes(*inputs())
    a, b = archives()
    d = attach(a, b)
    with np.load(".data/possessions/market.npz") as f:
        for k in ("cut", "ticker", "event", "midpoint"):
            np.testing.assert_array_equal(d[k], q[k])
            np.testing.assert_array_equal(f[k], q[k])
        q["W17"] = f["W17"]
    np.testing.assert_array_equal(d["y"], q["y"])
    for k in ("width", "paid", "age", "future", "seen", "close", "volume", "worst"):
        q[k] = d[k]
    require(
        np.all(q["cut"] < q["ready"])
        and np.all(q["age"] <= 120)
        and np.all(np.isfinite(q["W17"]))
        and len(set(q["ticker"])) == 6466
        and np.all((q["sports"] > 0) & (q["sports"] < 1)),
        "panel alignment",
    )
    ROOT.mkdir(exist_ok=True, parents=True)
    path = ROOT / "panel.npz"
    np.savez(path, **q)
    save(
        "panel",
        file=checksum(path),
        contracts=len(q["event"]),
        graded=int(np.isfinite(q["y"]).sum()),
        games=len(set(q["event"])),
        w25=checksum(HERE.parent / "universal/lines.json"),
        w73=checksum(HERE.parent / "joint/quoted.json"),
    )


def load(name="panel"):
    pin = json.loads((HERE / (name + ".json")).read_text())
    path = ROOT / (name + ".npz")
    require(
        checksum(path) == pin["file"] and checksum(HERE / "plan.md") == pin["plan"], "input drift"
    )
    with np.load(path) as f:
        return dict(f)


def subset(d, mask):
    return {k: v[mask] for k, v in d.items()}


def resample(d, metrics):
    parts = [subset(d, d["archive"] == flag) for flag in (False, True)] if "archive" in d else [d]
    for k in ("game", "week"):
        rng = np.random.default_rng(20261214)
        draws = 0
        n = 0
        for part in parts:
            key = part["event"] if k == "game" else week_start(part["cut"])
            keys, ids = np.unique(key, return_inverse=True)
            m = len(keys)
            require(m > 0, "empty stratum")
            n += m
            data = np.column_stack([np.bincount(ids, weights=v) for v in metrics(part)])
            sample = np.empty((20000, data.shape[1]))
            for i in range(0, len(sample), 500):
                sample[i : i + 500] = rng.multinomial(m, np.full(m, 1 / m), size=500) @ data
            draws += sample
        yield k, draws, n


def interval(v, family):
    a = 0.025 / family
    return np.quantile(v, [a, 1 - a]).tolist()


def compare(d, arms):
    # Each arm is (baseline losses, alternative losses) with identical eligibility.
    def metrics(part):
        for k in arms:
            yield part[k + "_use"].astype(float)
            yield part[k + "_delta"]

    out = {}
    tab = {k: d[k] for k in ("event", "cut", "archive") if k in d}
    for k, (a, b) in arms.items():
        keep = np.isfinite(a)
        require(
            not np.isinf(a).any()
            and not np.isinf(b).any()
            and keep.any()
            and np.array_equal(keep, np.isfinite(b)),
            "unpaired losses",
        )
        tab[k + "_use"] = keep
        tab[k + "_delta"] = np.where(keep, b - a, 0)
        out[k] = dict(
            n=int(keep.sum()),
            base=float(a[keep].mean()),
            model=float(b[keep].mean()),
            delta=float((b - a)[keep].mean()),
            by_archive={},
        )
        for name, flag in (("prior", False), ("recent", True)) if "archive" in d else ():
            ix = keep & (d["archive"] == flag)
            out[k]["by_archive"][name] = dict(
                n=int(ix.sum()), delta=float((b - a)[ix].mean()) if ix.any() else None
            )
    for group, draws, n in resample(tab, metrics):
        for i, k in enumerate(arms):
            count, delta = draws[:, 2 * i : 2 * i + 2].T
            require(np.all(count > 0), "empty resample")
            out[k][group] = dict(clusters=n, interval=interval(delta / count, len(arms)))
    return out


if __name__ == "__main__":
    build()
