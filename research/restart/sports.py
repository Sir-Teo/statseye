"""W573. Paired player-level distribution scores on separate calendars."""

import numpy as np

from research.arena.data import checksum
from research.calibration.props import STATS, score
from research.combinations.source import write
from research.stages.paired import compare
from research.workload.calendar import PANELS, sample

from .archive import HERE, HORIZONS, ROOT
from .fit import ARMS, RUNS, check, load

PAIRS = (("counts", "frozen"), ("floor", "counts"), ("team", "counts"), ("team", "floor"))


def evaluate(key, h, q):
    losses = {mode: {arm: 0 for arm in ARMS} for mode in RUNS}
    means = {}
    frame = None
    for j, k in enumerate(STATS, 1):
        f = load(key, h, k, q)
        i = f["participant"]
        if frame is None:
            frame = dict(event=q["event"][i], cut=f["cut"], first=q["early"][i], participant=i)
        np.testing.assert_array_equal(i, frame["participant"])
        np.testing.assert_array_equal(f["cut"], frame["cut"])
        y = q["y"][i, j].astype(int)
        means[k] = {}
        for mode in RUNS:
            v = {a: score(f[mode + "_" + a], y) for a in ARMS}
            means[k][mode] = {
                a: {m: float(z.mean()) for m, z in scores.items()} for a, scores in v.items()
            }
            base = v["frozen"]["rps"].mean()
            for arm in ARMS:
                losses[mode][arm] += v[arm]["rps"] / base / len(STATS)
    tests = compare(frame, np.ones(len(i), bool), losses, PAIRS, 24)
    average = {
        mode: {a: float(z.mean()) for a, z in values.items()} for mode, values in losses.items()
    }
    print(
        key, h, len(i), average["normal"], [k for k, r in tests.items() if r["passed"]], flush=True
    )
    return dict(
        n=len(i), games=len(set(frame["event"])), tests=tests, average=average, scores=means
    )


if __name__ == "__main__":
    check()
    report = dict(fit=checksum(HERE / "fit.json"))
    for key in PANELS:
        q, _ = sample(key)
        report[key] = {str(h): evaluate(key, h, q) for h in HORIZONS}
    write(ROOT / "sports.json", report)
