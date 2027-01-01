"""W375. Change the halftime forecast without revealing future workload."""

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS, score
from research.combinations.source import write
from statseye_lab.exposure import ExposureBridge

from .calendar import HERE, PANELS, ROOT
from .predict import ARMS, PAIRS, read
from .study import UNITS, contrast, passes


def update(d, k, role, work):
    out = {name: np.empty_like(role) for name in ARMS}
    for start in range(0, len(role), 128):
        ix = slice(start, start + 128)
        coupling = ExposureBridge(work["base"][ix], role[ix], d[k][ix], unit=UNITS.get(k, 1))
        np.testing.assert_allclose(coupling.change(work["base"][ix]), role[ix], atol=2e-11, rtol=0)
        for name in ARMS:
            out[name][ix] = coupling.change(work[name][ix])
    return out


def evaluate(key):
    d, reader, work = read(key)
    tests = {}
    panel = {}
    for j, k in enumerate(STATS, 1):
        role = reader(d, k)["role"]
        forecasts = update(d, k, role, work)
        y = d["y"][:, j].astype(int)
        losses = {}
        for name, p in dict(base=role, **forecasts).items():
            require((p > 0).all(), "invalid count")
            np.testing.assert_allclose(p.sum(1), 1, atol=1e-10, rtol=0)
            v = score(p, y)
            losses[name] = dict(log=v["exact"], rps=v["rps"])
        tests[k] = losses
        panel[k] = forecasts["ensemble"]
    path = ROOT / (key + "-counts.npz")
    np.savez_compressed(path, index=d["index"], **panel)
    extra = dict(missing=d["missing"], foul=d["foul"] >= 3, small=d["minutes"] < 6)
    checks = {
        m: contrast(d, tests, np.ones_like(d["early"]), PAIRS, m, extra) for m in ("log", "rps")
    }
    passed = {arm: all(passes(r, arm + "_vs_base") for r in checks.values()) for arm in ARMS}
    for m, v in checks.items():
        print(key, m, {k: round(r["delta"], 7) for k, r in v["all"]["changes"].items()})
    print(passed)
    return dict(file=checksum(path), checks=checks, passed=passed)


def run():
    result = {key: evaluate(key) for key in PANELS}
    write(ROOT / "counts.json", dict(source=checksum(HERE / "predict.json"), **result))


if __name__ == "__main__":
    run()
