"""Sequential multi-output corrections on released pregame errors."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.walkforward.clock import Ridge, blocks, monday

from .features import HERE, ROOT, TARGETS, save

LIMITS = np.array([5.0, 5.0, 2.0, 2.0, 1.0, 7.0, 4.0, 5.0, 0.05])
SPECS = dict(
    player=("individual",),
    team=("individual", "team"),
    pairs=("individual", "team", "pairs"),
    rule=("individual", "rule_team", "rule_pairs"),
)


def validate():
    pin = json.loads((HERE / "features.json").read_text())
    require(
        checksum(ROOT / "panel.npz") == pin["file"]
        and checksum(HERE / "plan.md") == pin["plan"]
        and checksum(HERE / "design.md") == pin["design"],
        "feature drift",
    )
    return pin


def rolling(cut, ready, x, base, y, minimum=5000):
    require(x.shape[0] == len(base) == len(y) == len(cut) and (cut < ready).all(), "invalid clock")
    release = np.where(y[:, 0] > 0, ready, np.inf)
    ridge = Ridge(x.shape[1], len(TARGETS), lam=2000.0)
    prediction = base.copy()
    log = []
    latest = -1
    for t, rows, added in blocks(monday(cut), release):
        if len(added):
            latest = ready[added].max()
            ridge.add(x[added], y[added] - base[added])
        require((ridge.n == 0 or latest <= t) and t <= cut[rows].min(), "label leakage")
        if ridge.n >= minimum:
            delta = np.clip(ridge.predict(x[rows]), -LIMITS, LIMITS)
            prediction[rows] = np.maximum(0, base[rows] + delta)
            prediction[rows, -1] = np.minimum(1.0, prediction[rows, -1])
        log.append(dict(week=int(t), latest=int(latest), train=int(ridge.n), rows=len(rows)))
    require(np.isfinite(prediction).all(), "invalid forecast")
    return prediction, log


def run():
    pin = validate()
    with np.load(ROOT / "panel.npz") as f:
        base, y, cut, ready = (f[k] for k in ("base", "y", "cut", "ready"))
        results = dict(W4=base)
        dates = None
        for key, fields in SPECS.items():
            x = np.column_stack([f[k] for k in fields])
            results[key], log = rolling(cut, ready, x, base, y)
            require(dates is None or log == dates, "different training windows")
            dates = log
            print(key, x.shape, flush=True)
            del x
    np.savez(ROOT / "means.npz", **results)
    save(
        "fit",
        dict(panel=pin["file"], means=checksum(ROOT / "means.npz"), targets=TARGETS, windows=dates),
    )


if __name__ == "__main__":
    run()
