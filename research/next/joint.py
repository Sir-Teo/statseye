"""Discrete joint player forecasts with prior-game dependence and held-out thresholds."""

from collections import defaultdict

import numpy as np
from scipy.special import ndtr, ndtri
from scipy.stats import qmc

from research.arena.data import require
from research.edge.models import STATS, week_start

CELLS = ((np.arange(16)[:, None] >> np.arange(4)) & 1).astype(float)
DRAWS = ndtri(qmc.Sobol(3, scramble=True, seed=20261213).random_base2(11))


def distribution(pmfs, corr, thresholds):
    # Tie points, rebounds and assists together. Each draw has an exact PRA sum.
    u = ndtr(DRAWS @ np.linalg.cholesky(corr).T)
    samples = []
    for j, p in enumerate(pmfs):
        require(np.isfinite(p).all() and (p >= 0).all() and abs(p.sum() - 1) < 1e-5, "bad marginal")
        cdf = np.cumsum(p.astype(float))
        samples.append(np.searchsorted(cdf / cdf[-1], u[:, j], side="right"))
    x = np.column_stack(samples)
    hits = np.column_stack((x, x.sum(axis=1))) >= thresholds
    cell = hits.astype(int) @ np.array([1, 2, 4, 8])
    return np.bincount(cell, minlength=16) / len(u)


def conditional(dist, quotes):
    """Each implied price uses only the other three thresholds on the same player."""
    out = []
    for hold in range(4):
        prob = dist.copy()
        for _ in range(6):
            for j in range(4):
                if j == hold:
                    continue
                x = CELLS[:, j]
                old = prob @ x
                if 1e-8 < old < 1 - 1e-8:
                    target = quotes[j]
                    prob *= np.where(x, target / old, (1 - target) / (1 - old))
        out.append(prob @ CELLS[:, hold])
    return np.array(out)


def dependence(pmfs, y, cut, start):
    valid = (cut + 45000 <= start) & (y[:, 0] > 0)
    if valid.sum() < 100:
        return np.eye(3)
    z = []
    for i, s in enumerate(STATS[:3]):
        p = pmfs[s][valid].astype(float)
        p /= p.sum(axis=1, keepdims=True)
        x = np.arange(p.shape[1])
        mu = p @ x
        z.append((y[valid, i + 1] - mu) / np.sqrt(np.maximum(p @ (x * x) - mu**2, 0.25)))
    return 0.9 * np.corrcoef(z) + 0.1 * np.eye(3)


def features(rows, idx, pmfs, corr):
    groups = defaultdict(dict)
    for i, r in enumerate(rows):
        key = (r["event"], r["pid"])
        if (
            key in idx
            and r["stat"] in STATS
            and 0 <= r["age"] <= 120
            and r["width"] <= 0.05 + 1e-10
        ):
            require(r["stat"] not in groups[key], "duplicate statistic")
            groups[key][r["stat"]] = i
    signal = {}
    for key, g in groups.items():
        if len(g) != 4:
            continue
        ids = [g[s] for s in STATS]
        ts = {rows[i]["cut"] for i in ids}
        require(len(ts) == 1, "asynchronous questions")
        strikes = np.array([rows[i]["threshold"] for i in ids])
        quotes = np.array([rows[i]["midpoint"] for i in ids])
        dist = distribution([pmfs[s][idx[key]] for s in STATS[:3]], corr, strikes)
        p = conditional(dist, quotes)
        for i, v in zip(ids, p, strict=True):
            signal[rows[i]["ticker"]] = float(v)
    return signal


def design(q, ind, implied, news, stat):
    require(len(q) == len(ind) == len(implied) == len(news) == len(stat), "inconsistent design")
    gap = ind - q
    joint = np.where(np.isfinite(implied), implied - q, 0.0)
    mask = np.isfinite(implied).astype(float)
    by_stat = np.column_stack([stat == s for s in STATS])
    base = np.column_stack((gap, joint, mask * gap, joint[:, None] * by_stat))
    conditioned = np.column_stack((base, gap[:, None] * news, joint[:, None] * news))
    return {"discrete": base, "revision": conditioned}


def predict(x, q, coef):
    return np.clip(q + np.clip(x @ np.asarray(coef), -0.08, 0.08), 0.01, 0.99)


def fit(features, q, y, t, start):
    valid = t + 45000 <= start
    require(valid.any(), "no prior labels")
    models = {}
    for k, x in features.items():
        z = x[valid]
        models[k] = np.linalg.solve(
            z.T @ z + 10 * np.eye(z.shape[1]), z.T @ (y[valid] - q[valid])
        ).tolist()
    return dict(
        start=int(start), released=int(t[valid].max() + 45000), n=int(valid.sum()), models=models
    )


def rolling(x, q, y, t):
    tests = week_start(t)
    preds = {k: np.full(len(t), np.nan) for k in x}
    log = []
    for start in np.unique(tests):
        if start < t.min() + 21 * 86400:
            continue
        tr = fit(x, q, y, t, start)
        log.append(tr)
        b = tests == start
        for k, f in x.items():
            preds[k][b] = predict(f[b], q[b], tr["models"][k])
    return preds, log
