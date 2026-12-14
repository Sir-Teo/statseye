"""W570–572. Frozen partitions and weekly released empirical remainders."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import CACHE, STATS, inputs, mass
from research.combinations.source import write
from research.intermission import model, plays
from research.walkforward.clock import monday
from research.workload.calendar import PANELS, panel, sample
from statseye.remainder import partial_count

from .archive import HERE, HORIZONS, PLAN, ROOT, verify
from .state import COUNTS, FLOOR, NAMES, SPEC

ARMS = ("frozen", "counts", "floor", "team")
RUNS = ("normal", "delay")


def check():
    verify()
    ref = json.loads((HERE / "state.json").read_text())
    require(
        ref["spec"] == SPEC == checksum(HERE / "state.md")
        and ref["plan"] == PLAN
        and ref["clocks"] == checksum(ROOT / "clocks.json")
        and ref["plays"] == checksum(plays.HERE / "plays.json")
        and ref["file"] == checksum(ROOT / "state.npz"),
        "state changed",
    )


def estimate(d, warm, test, x, cut, prior, j, stat, lag, audit):
    seen = d[stat] + x[:, NAMES.index(stat)].astype(int)
    truth = d["y"][:, j].astype(int)
    np.testing.assert_array_equal(truth, d["y"][:, j])
    ready = d["ready"] + lag
    week = monday(cut)
    require(ready[warm].max() < week[test].min() and (ready > cut).all(), "release violation")
    base = model.designs(d, stat, prior)["role"]
    fallback = partial_count(prior[test], seen[test], 0.5 + x[test, NAMES.index("elapsed")] / 2880)
    pred = {}
    for name, n in zip(ARMS[1:], (len(COUNTS), len(COUNTS) + len(FLOOR), len(NAMES)), strict=True):
        leaves = model.learn(np.column_stack((base, x[:, :n])), seen, truth, warm)
        p = model.estimate(leaves, seen, truth, week, ready, test, fallback)
        if audit and name == "team":
            pivot = int(np.median(cut[test]))
            early = cut[test] <= pivot
            other = np.where(ready > pivot, (truth + 5) % prior.shape[1], truth)
            np.testing.assert_array_equal(truth[warm], other[warm])
            z = model.estimate(leaves, seen, other, week, ready, test, fallback)
            np.testing.assert_array_equal(z[early], p[early])
            require((z[~early] != p[~early]).any(), "inert perturbation")
        p = (0.999 * p + 0.001 * prior[test]) * (1 - 1e-6) + 1e-6 / prior.shape[1]
        require((p > 0).all(), "invalid probability")
        np.testing.assert_allclose(p.sum(1), 1, atol=1e-12, rtol=0)
        pred[name] = p
    return pred


def file(key, h, k):
    return ROOT / f"{key}-{h}-{k}.npz"


def fit(key, pin, state):
    raw, warm, test = panel(key)
    q, read = sample(key)
    np.testing.assert_array_equal(q["index"], raw["index"][test])
    index = state["index"]
    require((np.diff(index) > 0).all(), "unordered participant index")
    ix = np.searchsorted(index, raw["index"])
    np.testing.assert_array_equal(index[ix], raw["index"])
    np.testing.assert_array_equal(state["names"], NAMES)
    hashes = {}
    for j, k in enumerate(STATS, 1):
        prior = mass(CACHE, pin, k)[raw["index"]]
        frozen = read(q, k)
        for a, h in enumerate(HORIZONS):
            ok = state["ok"][a, ix]
            d = {z: v[ok] for z, v in raw.items()}
            cut = state["cut"][a, ix[ok]]
            out = dict(
                index=d["index"][test[ok]], participant=np.flatnonzero(ok[test]), cut=cut[test[ok]]
            )
            for b, mode in enumerate(RUNS):
                x = state["x"][a, b, ix[ok]]
                pred = estimate(
                    d, warm[ok], test[ok], x, cut, prior[ok], j, k, b * 172800, j == 1 and h == 9
                )
                pred["frozen"] = frozen["delay" if b else "role"][ok[test]]
                out.update({mode + "_" + name: p for name, p in pred.items()})
            path = file(key, h, k)
            np.savez(path, **out)
            hashes[path.name] = checksum(path)
            print(key, h, k, len(out["index"]), flush=True)
    return hashes


def load(key, h, k, q):
    ref = json.loads((HERE / "fit.json").read_text())
    path = file(key, h, k)
    require(
        ref["state"] == checksum(HERE / "state.json")
        and checksum(path) == ref["files"][key][path.name],
        "forecast drift",
    )
    with np.load(path) as f:
        np.testing.assert_array_equal(q["index"][f["participant"]], f["index"])
        return dict(f)


if __name__ == "__main__":
    check()
    _, pin = inputs()
    with np.load(ROOT / "state.npz") as f:
        state = dict(f)
    files = {key: fit(key, pin, state) for key in PANELS}
    write(ROOT / "fit.json", dict(state=checksum(HERE / "state.json"), files=files))
