"""W296. Reweight complete paths while keeping score and roster identities."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.joint.overtime import durations, group
from research.lateprops.grade import paired
from research.teamplay.data import load
from statseye.evidence import match_partitions

from .data import HERE, ROOT, read
from .engine import paths
from .score import align, measure, reference, unconditional

FOLLOW = "19a4d8dc3a6c3fe160e792e62e2cab0e38fb2896c5ddede1be6192a27aa9417e"
BANDS = np.array([-15, -7, 0, 7, 15])


def project(m, ot, p, rate):
    require(np.all(m != 0) and 0 < rate < 1, "unsupported projection")
    mass = np.full(len(m), 1 / len(m))
    if not ot.any() or ot.all():
        return mass, mass, "no_overtime_overlap"
    first = np.where(ot, rate / ot.sum(), (1 - rate) / (~ot).sum())
    category = np.searchsorted(BANDS, m)
    target = np.bincount(np.searchsorted(BANDS, np.arange(-100, 101)), weights=p)
    if not (np.bincount(category, minlength=6) > 0).all():
        return first, first, "empty_band"
    try:
        second = match_partitions(
            first, [(category, target), (ot.astype(int), np.array([1 - rate, rate]))]
        )
    except ArithmeticError:
        return first, first, "infeasible_or_slow"
    return first, second, "both"


def cdf(v, w, idx, lo, hi):
    require(v.min() >= lo and v.max() <= hi, "outside support")
    width = hi - lo + 1
    result = np.empty((len(v), width - 1))
    for start in range(0, len(v), 1024):
        rows = slice(start, start + 1024)
        values = v[rows].astype(int)
        bins = values - lo + width * np.arange(len(values))[:, None]
        weights = w[idx[rows]]
        table = np.bincount(bins.ravel(), weights=weights.ravel(), minlength=width * len(values))
        result[rows] = table.reshape(-1, width).cumsum(1)[:, :-1]
    return result


def run():
    require(checksum(HERE / "followup.md") == FOLLOW, "protocol drift")
    d = read("evaluation")
    _, order = align(d)
    g, _, _ = load()
    np.testing.assert_array_equal(g["event"], d["event"])
    chance = np.sum(d["p"] * g["params"][:, 5:][:, group(np.arange(-100, 101))], axis=1)
    actual = durations(g) > 0
    sim = [paths(k) for k in ("linked", "repeat")]
    meta = np.concatenate([v["meta"] for v in sim], axis=1)
    pts = np.column_stack([v["box"][order, :, 1] for v in sim])
    del sim
    ot = meta[:, :, 0] > 0
    margin = meta[:, :, 4].astype(int) - meta[:, :, 5]
    total = meta[:, :, 4].astype(int) + meta[:, :, 5]
    one, two, reasons = zip(
        *(project(*row) for row in zip(margin, ot, d["p"], chance, strict=True)), strict=True
    )
    w = dict(
        raw=np.ones_like(margin, dtype=float) / margin.shape[1],
        overtime=np.stack(one),
        bands=np.stack(two),
    )
    for v in w.values():
        np.testing.assert_allclose(v.sum(1), 1.0, rtol=0, atol=1e-9)
    index = np.arange(len(g["year"]))
    results = {}
    for y in (2026, 2027):
        m = d["year"] == y
        labels, n = np.unique(np.array(reasons)[m], return_counts=True)
        results[str(y)] = dict(
            n=int(m.sum()),
            coverage={str(k): int(t) for k, t in zip(labels, n, strict=True)},
            effective={
                k: np.quantile(1 / (v[m] ** 2).sum(1), [0, 0.5, 1]).tolist() for k, v in w.items()
            },
            observed=actual[m].mean(),
            expected=chance[m].mean(),
            path_rate=ot[m].mean(),
        )

    def evaluate(name, idx, loss):
        for y in (2026, 2027):
            use = d["year"][idx] == y
            f = dict(event=d["event"][idx[use]], cut=d["cut"][idx[use]] + 900)
            values = {k: v[use] for k, v in loss.items()}
            results[str(y)][name] = dict(
                means={k: v.mean() for k, v in values.items()},
                tests=paired(
                    f, values, [(k, r) for k in ("overtime", "bands") for r in ("raw", "reference")]
                ),
            )

    evaluate(
        "brier",
        index,
        dict(
            reference=(chance - actual) ** 2,
            **{k: ((v * ot).sum(1) - actual) ** 2 for k, v in w.items()},
        ),
    )
    win = dict(
        reference=d["p"][:, 101:].sum(1), **{k: (v * (margin > 0)).sum(1) for k, v in w.items()}
    )
    evaluate(
        "winner",
        index,
        {k: measure("winner", v[:, None], (g["margin"] > 0)[:, None]) for k, v in win.items()},
    )
    for name, idx, draws, ref, obs, lo, hi in (
        ("margin", index, margin, reference(d["p"], -100, -160, 160), d["margin"], -160, 160),
        ("total", index, total, reference(d["total_law"], 0, 0, 400), d["total"], 0, 400),
        (
            "points",
            d["club"] // 2,
            pts,
            reference(unconditional(d, "W202", "play"), 0, 0, 127),
            d["y"][:, 1],
            0,
            127,
        ),
    ):
        y = obs[:, None] <= np.arange(lo, hi)
        loss = {"reference": measure(name, ref, y)}
        for k, v in w.items():
            loss[k] = measure(name, cdf(draws, v, idx, lo, hi), y)
        evaluate(name, idx, loss)
    for key, r in results.items():
        print(key, r["coverage"], r["observed"], r["expected"], r["points"]["means"], flush=True)
    write(
        ROOT / "overtime.json",
        dict(plan=FOLLOW, engine=checksum(HERE / "engine.json"), results=results),
    )


if __name__ == "__main__":
    run()
