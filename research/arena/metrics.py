"""Paired weekly resampling. Predictions for one week stay together within each season."""

import resource
import sys
import time
from contextlib import contextmanager

import numpy as np

from .data import require


def peak_mib():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        2**20 if sys.platform == "darwin" else 1024
    )


@contextmanager
def timer(record, key):
    t = time.perf_counter()
    yield
    record[key] = record.get(key, 0.0) + time.perf_counter() - t


def losses(p, y):
    p = np.clip(p, 1e-12, 1 - 1e-12)
    return -np.where(y > 0, np.log(p), np.log1p(-p))


def binary(p, y):
    require(np.isfinite(p).all() and np.all((p >= 0) & (p <= 1)), "illegal probabilities")
    b = np.minimum(9, (10 * p).astype(int))
    return dict(
        log_loss=losses(p, y).mean(),
        brier=np.mean((p - y) ** 2),
        accuracy=np.mean((p >= 0.5) == y),
        calibration_gap=np.abs(np.bincount(b, weights=p - y)).sum() / len(y),
    )


def weeks(year, cut):
    # Unix epoch was Thursday. Week starts Monday at 00:00 UTC.
    week = ((cut + 1800 + 3 * 86400) // (7 * 86400)).astype(int)
    labels, group = np.unique(year.astype(np.int64) * 100000 + week, return_inverse=True)
    rng = np.random.default_rng(20261213)
    draws = np.zeros((4000, len(labels)), dtype=np.float64)
    for s in np.unique(year):
        m = labels // 100000 == s
        n = int(m.sum())
        draws[:, m] = rng.multinomial(n, np.full(n, 1 / n), size=len(draws))
    return group, draws


def intervals(year, cut, baseline, models, *, relative=False):
    group, W = weeks(year, cut)
    n = np.bincount(group)
    rows = {}

    def sums(v):
        return np.stack(
            [np.bincount(group, weights=a) for a in np.asarray(v).reshape(len(year), -1).T], axis=1
        )

    base = sums(baseline)
    denom = base if relative else n[:, None]
    weighted = W @ denom
    require(np.all(weighted > 0), "undefined paired comparison")
    tail = 0.025 / len(models)
    for k, value in models.items():
        delta = sums(value) - base
        boot = (W @ delta / weighted).mean(axis=1)
        rows[k] = {
            "delta": float(np.mean(delta.sum(axis=0) / denom.sum(axis=0))),
            "interval95": np.quantile(boot, [0.025, 0.975]).tolist(),
            "simultaneous": np.quantile(boot, [tail, 1 - tail]).tolist(),
        }
    return {"weeks": len(n), "family_size": len(rows), "pairs": rows}


def fold_indices(data, target):
    earlier = data["year"] < target
    valid = np.isfinite(data["margin"]) & (data["margin"] != 0)
    test = data["year"] == target
    require(
        earlier.any()
        and test.any()
        and np.max(data["freeze"][earlier]) < np.min(data["cut"][test]),
        "training freeze overlaps test",
    )
    require(np.all(data["ready"][earlier] <= data["freeze"][earlier]), "unavailable training label")
    return earlier & valid, test & valid


def early(data):
    y = data["year"]
    mask = np.zeros(len(y), bool)
    for s in np.unique(y):
        flag = y == s
        mask[flag] = data["cut"][flag] < data["cut"][flag].min() + 30 * 86400
    return mask


def ordered_inputs(data):
    require((np.diff(data["cut"]) >= 0).all(), "decisions must be chronological")
    require(
        (data["ready"] > data["cut"]).all() and (data["released"] > data["cut"]).all(),
        "current outcome or price arrived before forecast",
    )
