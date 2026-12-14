"""W295. Conditional player points revisions on one-cent contracts."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.execution import simulate
from research.lateprops.grade import paired
from research.lateprops.quotes import decision, execution_data, inputs

from .data import HERE, PLAN, ROOT, read
from .score import align, path_frame


def evaluate(d, samples):
    tab, book, bars = inputs()
    full, _ = decision(book, tab, bars, 14)
    key = {
        (d["event"][c // 2], p): i for i, (c, p) in enumerate(zip(d["club"], d["pid"], strict=True))
    }
    require(len(key) == len(d["pid"]), "ambiguous candidates")
    row = np.array([key.get(k, -1) for k in zip(full["event"], full["pid"], strict=True)])
    use = (full["stat"] == "pts") & (row >= 0)
    f = {k: v[use] for k, v in full.items()}
    i = row[use]
    np.testing.assert_array_equal(d["cut"][d["club"][i] // 2] + 960, f["cut"])
    require(f["known"].all(), "missing identities")
    line = f["strike"]
    ref = (d["W202"][i] * (np.arange(d["W202"].shape[1]) >= line[:, None])).sum(1)
    success = np.zeros(len(i))
    played = np.zeros(len(i))
    for v in samples:
        active = v["minutes"][i] > 0
        success += (active & (v["points"][i] >= line[:, None])).sum(1)
        played += active.sum(1)
    change = np.divide(success, played, out=ref.copy(), where=played > 0) - ref
    midpoint = f["midpoint"]
    p = {
        k: np.clip(midpoint + np.clip(w * change, -0.08, 0.08), 0.0, 1.0)
        for k, w in (("quarter", 0.25), ("full", 1.0))
    }
    loss = {k: (v - f["paid"]) ** 2 for k, v in dict(midpoint=midpoint, **p).items()}
    tests = paired(f, loss, [(k, "midpoint") for k in p])
    results = simulate(f, execution_data(f, bars, 14), p, tests)
    return dict(
        quotes=checksum(HERE.parent / "lateprops/archive.json"),
        settlements=checksum(HERE.parent / "lateprops/sports.json"),
        n=len(i),
        games=len(set(f["event"])),
        abstained=int((played == 0).sum()),
        mse={k: v.mean() for k, v in loss.items()},
        tests=tests,
        execution=results,
    )


def run():
    d = read("evaluation")
    _, order = align(d)
    results = evaluate(d, (path_frame(d, k, order) for k in ("linked", "repeat")))
    write(ROOT / "market.json", dict(plan=PLAN, engine=checksum(HERE / "engine.json"), **results))
    print(results["n"], results["execution"]["passed"])


if __name__ == "__main__":
    run()
