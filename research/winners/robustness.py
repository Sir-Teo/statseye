"""Sensitivity of expanding spread estimates to target, latency, and memory."""

import json
from collections import deque

import numpy as np
from scipy.special import ndtr

from research.arena.data import checksum, require
from research.arena.metrics import binary, intervals, losses
from research.walkforward.clock import Ridge, blocks
from research.walkforward.longrun import lagged, predict, sample

from .archive import HERE, ROOT
from .strength import spread_release


def rolling(x, y, cut, release, window=1230, warmup=100):
    recent = deque(maxlen=window)
    out = np.full(len(cut), np.nan)
    model = None
    for _, ix, added in blocks(cut, release):
        if len(added):
            recent.extend(added)
            if len(recent) >= warmup:
                model = Ridge(x.shape[1], 1)
                idx = list(recent)
                model.add(x[idx], y[idx])
        if model:
            out[ix] = model.predict(x[ix])[:, 0]
    return out


def run():
    d = sample()
    forecasts = dict(np.load(ROOT / "strength.npz"))
    require(np.array_equal(forecasts["event"], d["event"]), "wrong events")
    x = np.column_stack((d["gx"], d["bonus"], d["strength"][:, 1:]))
    t = d["cut"]
    release = spread_release(d)
    y = d["spread"][:, None]
    base = forecasts["spread_ridge"]
    error = y - base[:, None]
    valid = np.isfinite(error[:, 0])
    histories = lagged(
        np.column_stack((d["home"], d["away"])),
        t,
        np.where(valid, release, np.inf),
        np.where(valid[:, None], error, 0),
    )
    p = dict(spread_ridge=base, rolling=rolling(x, y, t, release))
    for name, design, target, ready in [
        ("margin", x, d["margin"][:, None], release),
        ("omit_rating", np.delete(x, d["gx"].shape[1] - 1, axis=1), y, release),
        ("weekly", x, y, release),
        ("delay_48h", x, y, release + 48 * 3600),
        ("lagged", np.column_stack((x, histories)), y, release),
    ]:
        v, last = predict(design, target, t, ready, weekly=name == "weekly")
        require((last <= t).all(), "leakage")
        p[name] = v[:, 0]
    result = dict(plan=checksum(HERE / "robustness.md"), reports={})
    use = (d["year"] >= 2018) & np.isfinite(d["ready"])
    for key, m in (
        ("all", use),
        ("older", use & (d["year"] <= 2021)),
        ("recent", use & (d["year"] >= 2022)),
    ):
        actual = d["margin"][m] > 0
        probabilities = {k: ndtr(v[m] / 13) for k, v in p.items()}
        table = {k: binary(v, actual) for k, v in probabilities.items()}
        print(key, len(actual), {k: round(v["brier"], 6) for k, v in table.items()})
        report = dict(n=len(actual), scores=table)
        for label, metric in (("brier", lambda a, b: (a - b) ** 2), ("log_loss", losses)):
            v = {k: metric(a, actual) for k, a in probabilities.items()}
            report[label] = intervals(d["year"][m], t[m], v.pop("spread_ridge"), v)
        result["reports"][key] = report
    (ROOT / "robustness.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
