"""W359. Bind release-only forecasts to portable models before the live slate."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import CACHE, STATS, inputs, mass
from research.combinations.source import write
from research.intermission import football, model
from research.intermission.plays import load
from research.universal import tails
from research.walkforward.clock import monday
from statseye.count_forest import CountForest
from statseye.remainder import partial_count, replay_remainder

HERE = Path(__file__).parent
ROOT = Path(".data/halftime")
FREEZE = int(np.datetime64("2026-12-14", "s").astype(int))
PLAN = "5502ed75d408682441da30848c0cd660f251db4f29be192a2463a8dffdd20124"
ARMS = ("minutes", "role")


def smooth(p, w):
    parts = tails.components(p)
    q = sum(v * np.asarray(w)[..., i, None] for i, v in enumerate(parts))
    return (1 - tails.FLOOR) * q + tails.FLOOR / p.shape[1]


def weights(d, pin, k, j):
    path = CACHE.parent / "matchups" / (k + ".npz")
    ref = json.loads((HERE.parent / "matchups" / "replay.json").read_text())
    require(checksum(path) == ref["mass"][k], "W19 changed")
    with np.load(path) as f:
        p = f["full"]
    ready = np.where(d["y"][:, 0] > 0, d["ready"], np.inf)
    y = d["y"][:, j].astype(int)
    obs = np.column_stack([a[np.arange(len(y)), y] for a in tails.components(p)])
    costs = -np.log((1 - tails.FLOOR) * (obs @ tails.GRID.T) + tails.FLOOR / p.shape[1])
    w = tails.adapt(
        np.r_[d["cut"], FREEZE], np.r_[ready, np.inf], np.vstack((costs, np.zeros(len(tails.GRID))))
    )
    np.testing.assert_allclose(smooth(p, w[:-1]), mass(CACHE, pin, k), rtol=0, atol=1e-12)
    return w[-1].tolist()


def correction(v, prior):
    return (0.999 * v + 0.001 * prior) * (1 - 1e-6) + 1e-6 / prior.shape[1]


def rebuild(x, seen, y, warm, weeks, ready, test, size):
    fit = model.partition(x, seen, y, warm)
    cells = fit.apply(x)

    def export(mask):
        return CountForest.export(fit, cells[mask], seen[mask], y[mask], size=size)

    pred = np.empty((test.sum(), size))
    for t in np.unique(weeks[test]):
        ix = weeks[test] == t
        model_at = export(ready <= t)
        pred[ix] = model_at.predict(x[test][ix], seen[test][ix])
    return pred, export(ready <= FREEZE), cells


def check_nfl():
    d = football.build()
    warm = d["year"] <= 2019
    test = ~warm
    weeks = monday(d["cut"])
    ready = d["cut"] + 43200
    errors = {}
    for j, k in enumerate(football.STATS):
        x = d["context"]
        seen = d["first"][:, j]
        y = d["final"][:, j]
        p, _, cells = rebuild(x, seen, y, warm, weeks, ready, test, 96)
        ref = replay_remainder(
            cells, seen, y, size=96, decision=weeks, released=ready, evaluate=test
        )
        np.testing.assert_allclose(p, ref, rtol=0, atol=1e-12)
        errors[k] = float(abs(p - ref).max())
        print(k, len(p), errors[k], flush=True)
    return dict(test=int(test.sum()), weeks=len(set(weeks[test])), errors=errors)


def run():
    ROOT.mkdir(exist_ok=True, parents=True)
    require(checksum(HERE / "plan.md") == PLAN, "pilot plan changed")
    d = load()
    control, pin = inputs()
    require(max(control["ready"]) <= FREEZE and max(d["ready"]) <= FREEZE, "future history")
    test = d["year"] == 2027
    current = {k: v[test] for k, v in d.items()}
    report = {}
    for j, k in enumerate(STATS, 1):
        w = weights(control, pin, k, j)
        p = mass(CACHE, pin, k)[d["index"]]
        seen = d[k]
        y = d["y"][:, j].astype(int)
        designs = model.designs(d, k, p)
        refs = model.forecasts(current, k)
        half = partial_count(p[test], seen[test], 0.5)
        np.testing.assert_allclose(correction(half, p[test]), refs["half"], rtol=0, atol=1e-12)
        group = dict(weights=w, models={})
        for name in ARMS:
            x = designs[name]
            raw, frozen, _ = rebuild(
                x, seen, y, ~test, monday(d["at"]), d["ready"], test, p.shape[1]
            )
            q = correction(0.9 * raw + 0.1 * half, p[test])
            np.testing.assert_allclose(q, refs[name], rtol=0, atol=1e-12)
            path = ROOT / (k + "-" + name + ".npz")
            np.savez_compressed(path, **frozen.arrays())
            with np.load(path, allow_pickle=False) as f:
                restored = CountForest(**dict(f))
            np.testing.assert_array_equal(
                restored.predict(x[:50], seen[:50]), frozen.predict(x[:50], seen[:50])
            )
            group["models"][name] = dict(
                file=checksum(path),
                bytes=path.stat().st_size,
                max_error=float(abs(q - refs[name]).max()),
            )
        report[k] = group
        print(k, len(p[test]), flush=True)
    write(
        ROOT / "export.json",
        dict(
            plan=PLAN,
            freeze=FREEZE,
            release=int(d["ready"].max()),
            n=len(test),
            test=int(test.sum()),
            adaptive=len(control["ready"]),
            models=report,
            nfl=check_nfl(),
        ),
    )


def restore():
    ref = json.loads((HERE / "export.json").read_text())
    require(
        ref["plan"] == checksum(HERE / "plan.md") == PLAN
        and ref["release"] <= ref["freeze"] == FREEZE,
        "release drift",
    )
    result = {}
    for k in STATS:
        row = ref["models"][k]
        result[k] = dict(weights=row["weights"])
        for name in ARMS:
            path = ROOT / (k + "-" + name + ".npz")
            require(row["models"][name]["file"] == checksum(path), "forest drift")
            with np.load(path, allow_pickle=False) as f:
                result[k][name] = CountForest(**dict(f))
    return result


if __name__ == "__main__":
    run()
