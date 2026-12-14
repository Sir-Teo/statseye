"""W207–208. Autoregressive conditional innovations above a frozen role forecast."""

import numpy as np
from scipy.special import expit

from research.allocation.minutes import reconcile, total
from research.allocation.transfer import protect
from research.arena.data import checksum, require
from research.combinations.source import write
from research.redistribution.fit import rolling
from research.walkforward.clock import monday

from .data import DAY, ROOT, boxes, features, inputs, versions

COMMON = ("context", "errors")
SPECS = {
    "context": ("context",),
    "errors": COMMON,
    "full": (*COMMON, "attempts", "conversion", "misc"),
    "attempts": (*COMMON, "attempts"),
    "conversion": (*COMMON, "conversion"),
}


def adjust(d, base, x, lag=0):
    p = d["15"]
    c = d["club"]
    t = d["cut"] + 900
    pred, windows = rolling(t, d["ready"] + lag, x, base, d["y"])
    target = total(c, p * base[:, 0])
    flex = protect(d["base"][:, 0]) * expit((25 - d["base"][:, 0]) / 4)
    pred[:, 0] = reconcile(c, p, pred[:, 0], flex, target)
    require(np.max(abs(total(c, p * pred[:, 0]) - target)) < 1e-8, "volume drift")
    return pred, windows


def project(d, base, v, specs, lag=0):
    fields = features(d, base, v, lag)
    out = {}
    schedule = None
    for name in specs:
        x = np.column_stack([fields[k] for k in SPECS[name]])
        out[name], log = adjust(d, base, x, lag)
        require(schedule is None or schedule == log, "training sample changed")
        schedule = log
        print(name, lag, x.shape, flush=True)
    return out, schedule


def run():
    ROOT.mkdir(exist_ok=True, parents=True)
    d, _, base = inputs()
    v, audit = boxes(d)
    pred, windows = project(d, base, v, SPECS)
    pivot = np.median(np.unique(d["cut"][d["year"] == 2026] + 900))
    future = d["ready"] > pivot
    fake = dict(d, y=np.where(future[:, None], 0, d["y"]))
    changed, _ = project(fake, base, np.where(future[:, None], 0, v), ["full"])
    early = d["cut"] + 900 <= pivot
    np.testing.assert_array_equal(pred["full"][early], changed["full"][early])
    count = int((pred["full"] != changed["full"]).any(1).sum())
    require(count > 0, "inactive mutation")
    delayed, _ = project(d, base, v, ["full"], lag=2 * DAY)
    audit.update(
        pivot=int(pivot),
        early=int(early.sum()),
        pending=int((early & future).sum()),
        changed=count,
        delay_changes=int((pred["full"] != delayed["full"]).any(1).sum()),
        first_fit=next(v for v in windows if v["train"] >= 5000),
        last_fit=windows[-1],
        windows=len(windows),
    )
    require(all(v["latest"] <= v["week"] for v in windows), "future label")
    require(len(np.unique(monday(d["cut"] + 900))) == len(windows), "missing week")
    means = dict(W166=base, **pred, delayed=delayed["full"])
    path = ROOT / "means.npz"
    np.savez_compressed(path, **{k: d[k] for k in ("event", "pid", "team", "cut")}, **means)
    write(
        ROOT / "fit.json",
        dict(file=checksum(path), versions=versions(), audit=audit, models=list(means)),
    )
    print(audit, flush=True)


if __name__ == "__main__":
    run()
