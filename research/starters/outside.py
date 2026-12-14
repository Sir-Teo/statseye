"""W54. Estimate how many starting slots need an unlisted player."""

import json

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logit

from research.arena.data import checksum, require
from research.arena.metrics import losses
from research.stints.score import load
from research.walkforward.clock import monday

from .audit import HERE, ROOT, compare, save
from .roles import calibrate


def allocation(group, play, conditional, missing):
    """Resolve a target missing count with a common team intercept."""
    require(
        (play >= 0).all()
        and (play <= 1).all()
        and np.all((conditional > 0) & (conditional < 1))
        and np.all((missing >= 0) & (missing <= 5)),
        "invalid count prior",
    )
    capacity = np.bincount(group, weights=play)
    require(len(capacity) == len(missing) and (np.bincount(group) > 0).all(), "team mismatch")
    target = np.minimum(5 - missing, capacity)
    z = logit(conditional)
    hi = np.full(len(target), 800.0)
    lo = -hi
    for _ in range(64):
        m = (lo + hi) / 2
        q = expit(z + m[group])
        under = np.bincount(group, weights=play * q) < target
        lo = np.where(under, m, lo)
        hi = np.where(under, hi, m)
    q = np.where((target == capacity)[group], 1.0, np.where(target[group] == 0, 0.0, q))
    covered = np.bincount(group, weights=play * q)
    require(np.allclose(covered, target, atol=1e-10, rtol=0), "infeasible target")
    return play * q, 5 - covered


def estimate(x, y, z):
    shift = x.mean(0)
    scale = np.maximum(x.std(0), 1e-6)
    train = np.column_stack((np.ones(len(x)), (x - shift) / scale))
    test = np.column_stack((np.ones(len(z)), (z - shift) / scale))
    prior = (y.sum() + 1) / (len(y) + 40)

    def objective(beta):
        log_rate = train @ beta + np.log(prior)
        rate = np.exp(log_rate)
        return (rate - y * log_rate).sum() + 5 * beta @ beta, train.T @ (rate - y) + 10 * beta

    fit = minimize(objective, np.zeros(train.shape[1]), jac=True, method="L-BFGS-B")
    require(fit.success, "fit failed")
    return np.clip(prior * np.exp(test @ fit.x), 0, 5)


def predict(x, y, year, ready, cut):
    forecasts = {k: np.zeros(len(year)) for k in ("pooled", "poisson")}
    for season in (2025, 2026, 2027):
        test = year == season
        tr = (year < season) & (ready < cut[test].min())
        forecasts["pooled"][test] = y[tr].mean()
        forecasts["poisson"][test] = estimate(x[tr], y[tr], x[test])
    return forecasts


def run():
    d, means, _, p = load()
    raw, _ = calibrate(d, p)
    sel = d["year"] >= 2024
    _, i, g = np.unique(d["club"][sel], return_index=True, return_inverse=True)
    year, cut, ready = (d[k][sel][i] for k in ("year", "cut", "ready"))
    require(
        all(
            np.array_equal(d[k][sel], v[g])
            for k, v in zip(("year", "cut", "ready"), (year, cut, ready), strict=True)
        ),
        "team timing",
    )
    b = d["play"][sel]
    q = p["raw_conditional"][sel] * b
    role = d["role"][sel]

    def total(v):
        return np.bincount(g, weights=v)

    x = np.column_stack(
        [
            np.bincount(g),
            total(b),
            total(q),
            total(q * (1 - q)),
            total(b * means["W11"][sel, 0]),
            total(role[:, 4]),
            total(role[:, 9]),
            total(role[:, 8]),
        ]
    )
    starter = d["starter"][sel].astype(float)
    truth = 5 - total(starter)
    forecasts = predict(x, truth, year, ready, cut)
    later = ready > min(cut[year == 2026])
    counter = predict(x, np.where(later, 1, truth), year, ready, cut)
    for k, v in forecasts.items():
        require(
            np.all(v[year <= 2026] == counter[k][year <= 2026]) and np.any(v != counter[k]),
            "timing audit",
        )
    panel = ROOT / "roles.npz"
    require(checksum(panel) == json.loads((HERE / "roles.json").read_text())["panel"], "W50 drift")
    with np.load(panel) as f:
        old = f["calibrated"][sel, 0]
    base = 5 - total(old)
    models = {k: allocation(g, b, raw[sel], v) for k, v in forecasts.items()}
    results = {}
    for name, mask in {
        "main": np.isin(year, [2025, 2026]),
        **{str(y): year == y for y in (2025, 2026, 2027)},
    }.items():
        individuals = mask[g]
        r = dict(
            teams=int(mask.sum()), actual=float(truth[mask].sum()), baseline=float(base[mask].sum())
        )
        for k, (prob, unlisted) in models.items():
            a = old[individuals]
            pred = prob[individuals]
            y = starter[individuals]
            w = monday(cut[g][individuals])
            t = year[g][individuals]
            r[k] = dict(
                expected=float(unlisted[mask].sum()),
                brier=compare(w, (a - y) ** 2, (pred - y) ** 2, 6, t),
                log=compare(w, losses(a, y), losses(pred, y), 6, t),
                count=compare(
                    monday(cut[mask]),
                    (base[mask] - truth[mask]) ** 2,
                    (unlisted[mask] - truth[mask]) ** 2,
                    6,
                    year[mask],
                ),
            )
        results[name] = r
        print(
            name,
            r
            if name == "main"
            else [(k, r[k]["brier"]["delta"], r[k]["count"]["delta"]) for k in models],
        )
    save("outside", dict(plan=checksum(HERE / "outside.md"), reports=results))


if __name__ == "__main__":
    run()
