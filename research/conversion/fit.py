"""W391. Public as-of histories and two direct count distributions."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.intermission.model import learn
from research.walkforward.clock import monday
from statseye.conversion import ConversionHistory
from statseye.remainder import replay_remainder

from .data import HERE, PANELS, ROOT, load


def history(d, ready):
    week = monday(d["cut"])
    h = ConversionHistory(d["who"], d["a"], d["b"], ready)
    features = [d["x"], h.summary(d["who"], week)]
    if "opponent" in d:
        features.append(h.summary(d["opponent"], week))
    return np.column_stack(features), features[1][:, -1], h.pooled(week)


def predict(d, size, lag=0):
    test = d["test"]
    ready = d["ready"] + lag
    x, rate, pooled = history(d, ready)
    require((ready[d["warm"]] <= monday(d["cut"][test]).min()).all(), "later label in fit")
    out = dict(primary=rate[test], pooled=pooled[test])
    for name in ("a", "b"):
        y = d[name]
        zero = np.zeros_like(y)
        cells = learn(x, zero, y, d["warm"])
        p = replay_remainder(
            cells, zero, y, size=size, decision=monday(d["cut"]), released=ready, evaluate=test
        )
        out[name] = 0.999 * p + 0.001 / size
    require(all(np.isfinite(v).all() for v in out.values()), "nonfinite forecast")
    return out


def run_panel(name, d, size):
    p = predict(d, size)
    weeks = monday(d["cut"][d["test"]])
    unique = np.unique(weeks)
    pivot = unique[len(unique) // 2]
    early = weeks < pivot
    pending = d["ready"] >= pivot
    changed = dict(d, a=np.where(pending, 2, d["a"]), b=np.where(pending, 1, d["b"]))
    other = predict(changed, size)
    for k in p:
        np.testing.assert_array_equal(p[k][early], other[k][early])
        require((p[k][~early] != other[k][~early]).any(), "inert perturbation")
    delayed = predict(d, size, 172800)
    path = ROOT / (name + "-fit.npz")
    np.savez_compressed(path, early=early, **p, **{"lag_" + k: v for k, v in delayed.items()})
    return dict(
        file=checksum(path),
        early=int(early.sum()),
        pivot=int(pivot),
        pending=int(pending.sum()),
    )


def run():
    report = {}
    for name in PANELS:
        report[name] = run_panel(name, *load(name))
        print(name, report[name], flush=True)
    write(ROOT / "fit.json", dict(source=checksum(HERE / "data.json"), **report))


if __name__ == "__main__":
    run()
