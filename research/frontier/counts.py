"""Cheap simultaneous threshold regression for discrete player outcomes."""

import json
import time
from pathlib import Path

import numpy as np
from scipy.interpolate import BSpline

from research.arena.data import checksum, load, require
from research.arena.metrics import fold_indices, intervals, peak_mib
from research.arena.players import probabilities, rps
from statseye.learn import ROLE, STATS, _fit, _pmfs, scores

from .archive import PLAN, ROOT, check

BASE = Path(".data/arena")
STATS5 = STATS[1:]
MODELS = ("ridge", "smooth", "context", "opportunity", "pool")


def get(x, k):
    return x[:, ROLE.index(k)]


def design(x):
    minutes = get(x, "role_min")
    exposure = get(x, "min_10")
    lost = get(x, "other_minutes")
    usage = get(x, "other_points")
    rates = x[:, [ROLE.index(k + "_rate") for k in STATS5]]
    return np.column_stack(
        (
            x,
            rates * minutes[:, None],
            rates * exposure[:, None],
            rates * get(x, "recent_min")[:, None],
            rates * np.minimum(lost, 100)[:, None],
            rates * np.minimum(usage, 75)[:, None],
            minutes * lost,
            minutes**2 * lost,
            minutes**2,
            exposure**2,
            get(x, "fraction") * exposure,
            get(x, "fraction") * get(x, "recent_min"),
            get(x, "role_sd") * minutes,
            np.log1p(get(x, "gap")),
            np.sqrt(get(x, "career_window")),
            np.clip((usage - lost * 0.45), -25, 25) * minutes,
        )
    )


def context(x, stat):
    return np.column_stack(
        [
            get(x, k)
            for k in (
                "role_min",
                "min_10",
                "role_sd",
                "fraction",
                "career_window",
                "other_minutes",
                "other_points",
                "questionable",
                "fg3a_30",
                "fta_30",
                stat + "_rate",
            )
        ]
    )


def distribution(cdf):
    # Rearrangement along thresholds, then add boundary mass.
    require(np.isfinite(cdf).all(), "non-finite CDF")
    return np.diff(np.sort(np.clip(cdf, 0, 1), axis=1), axis=1, prepend=0.0, append=1.0)


def basis(mu, knots, context_values=None, center=None, scale=None):
    lo, hi = knots[0], knots[-1]
    a = BSpline.design_matrix(np.clip(mu, lo, hi), knots, 3).toarray()
    if context_values is None:
        return a
    norm = np.clip((context_values - center) / scale, -3, 3)
    w = np.clip((mu - lo) / (hi - lo), 0, 1)
    local = np.maximum(0, 1 - np.abs(4 * w[:, None] - np.arange(5)))
    return np.column_stack((a, (local[:, :, None] * norm[:, None, :]).reshape(len(mu), -1)))


def fit_threshold(train, y, x=None):
    # Local cubic splines, with stronger penalties for role interactions.
    knots = np.quantile(
        train, [0.001, 0.04, 0.12, 0.24, 0.4, 0.56, 0.72, 0.84, 0.92, 0.97, 0.99, 0.999]
    )
    lo, hi = knots[0], knots[-1]
    require(hi > lo and y.min() >= 0 and (y == np.floor(y)).all(), "invalid threshold input")
    knots = np.r_[[lo] * 3, np.unique(knots), [hi] * 3]
    reg = np.full(len(knots) - 4, 5.0)
    center = scale = np.array([])
    if x is not None:
        center, scale = x.mean(0), np.maximum(x.std(0), 1e-6)
        reg = np.r_[reg, np.full(5 * x.shape[1], 1600.0)]
    # Accumulate the shared Gram matrix in bounded batches. Shrink toward the
    # empirical CDF so the upper tail is not pulled toward zero.
    width = int(y.max())
    prior = np.bincount(y.astype(int)).cumsum()[:-1] / len(y)
    gram = np.diag(reg)
    rhs = np.zeros((len(reg), width))
    for start in range(0, len(y), 4096):
        ix = slice(start, start + 4096)
        a = basis(train[ix], knots, None if x is None else x[ix], center, scale)
        gram += a.T @ a
        rhs += a.T @ ((y[ix, None] <= np.arange(width)) - prior)
    return dict(
        knots=knots, center=center, scale=scale, prior=prior, coef=np.linalg.solve(gram, rhs)
    )


def predict_threshold(model, test, z=None):
    b = basis(test, model["knots"], z, model["center"], model["scale"])
    return distribution(model["prior"] + b @ model["coef"])


def threshold(train, test, y, context_pair=None):
    x, z = (None, None) if context_pair is None else context_pair
    return predict_threshold(fit_threshold(train, y, x), test, z)


def fit_mean(x, y, z, expanded):
    if expanded:
        x, z = design(x), design(z)
    names = range(x.shape[1]) if expanded else ROLE
    fitted = _fit(x, y, names, 200)
    return [(scores(m, x, names), np.maximum(0, scores(m, z, names))) for m in fitted]


def fold(d, year):
    train, test = fold_indices(d, year)
    a = train[d["pg"]] & (d["py"][:, 0] > 0)
    b = test[d["pg"]]
    x, y, z = d["px"][a], d["py"][a, 1:], d["px"][b]
    game = d["pg"][b]
    result = dict(
        year=d["year"][game],
        cut=d["cut"][game],
        event=d["event"][game],
        player=d["pids"][b],
        reported=get(z, "team_report") > 0,
        rotation=get(z, "role_min") >= 25,
    )
    plain = fit_mean(x, y, z, False)
    plus = fit_mean(x, y, z, True)
    saved = {}
    losses = {k: [] for k in MODELS}
    for i, stat in enumerate(STATS5):
        mu, p = plain[i]
        pair = context(x, stat), context(z, stat)
        v = y[:, i]
        pmf = dict(
            ridge=probabilities(_pmfs(v, mu), p),
            smooth=threshold(mu, p, v),
            context=threshold(mu, p, v, pair),
            opportunity=threshold(*plus[i], v, pair),
        )
        pmf["pool"] = 0.5 * (pmf["ridge"] + pmf["opportunity"])
        for k, q in pmf.items():
            losses[k].append(rps(q, d["py"][b, i + 1]))
            if year == 2027:
                saved[k + "_" + stat] = q.astype("f4")
    result.update({k: np.column_stack(v) for k, v in losses.items()})
    if saved:
        with np.load(BASE / "prop-probabilities.npz") as reference:
            for k in ("event", "player", "cut"):
                require(np.array_equal(reference[k], result[k]), "probability alignment")
            for stat in STATS5:
                k = "ridge_" + stat
                require(np.allclose(reference[k], saved[k], atol=1e-7, rtol=0), "changed control")
        np.savez(
            ROOT / "pmf.npz",
            **saved,
            event=result["event"],
            player=result["player"],
            cut=result["cut"],
            outcomes=d["py"][b],
        )
    result["played"] = d["py"][b, 0] > 0
    return result


def summary(e, mask, boot=True):
    mask = mask & e["played"]
    if not mask.any():
        return {"n": 0}
    scores = {k: e[k][mask] for k in MODELS}
    base = scores.pop("ridge")
    out = dict(
        n=int(mask.sum()),
        games=len(np.unique(e["event"][mask])),
        ridge=base.mean(0).tolist(),
        delta={k: float((v.mean(0) / base.mean(0) - 1).mean()) for k, v in scores.items()},
        by_stat={k: (v.mean(0) / base.mean(0) - 1).tolist() for k, v in scores.items()},
    )
    if boot:
        out["paired"] = intervals(e["year"][mask], e["cut"][mask], base, scores, relative=True)
    return out


def run(tag, years):
    d = load(BASE, tag)
    results = []
    timing = {}
    for year in years:
        start = time.monotonic()
        results.append(fold(d, year))
        timing[year] = time.monotonic() - start
        print(tag, year, timing[year], peak_mib(), flush=True)
    e = {k: np.concatenate([v[k] for v in results]) for k in results[0]}
    with np.load(BASE / f"players-{tag}.npz") as a:
        for k in ("event", "player", "cut", "year"):
            require(np.array_equal(e[k], a[k]), "A1 key mismatch")
        residual = float(np.max(abs(e["ridge"] - a["rps_ridge"])))
        require(residual < 1e-9, "RPS control mismatch")
    np.savez(ROOT / f"counts-{tag}.npz", **e)
    full = e["year"] < 2027
    out = dict(
        seconds=timing,
        control_max_error=residual,
        full=summary(e, full),
        seasons={y: summary(e, e["year"] == y, False) for y in years},
    )
    if tag == "nba":
        for name, mask in [
            ("reported", e["reported"]),
            ("missing", ~e["reported"]),
            ("rotation", e["rotation"]),
        ]:
            out[name] = summary(e, full & mask, False)
        out["flags"] = {
            k: bool(
                row["delta"] <= -0.005
                and row["simultaneous"][1] < 0
                and all(out["seasons"][y]["delta"][k] < 0 for y in (2025, 2026))
                and out["seasons"][2027]["delta"][k] <= 0.005
            )
            for k, row in out["full"]["paired"]["pairs"].items()
        }
    print(out["full"]["paired"])
    return out


if __name__ == "__main__":
    check()
    report = dict(
        plan=PLAN,
        stats=STATS5,
        nba=run("nba", [2025, 2026, 2027]),
        older=run("older", [2020, 2021]),
        peak_mib=peak_mib(),
        pmf=checksum(ROOT / "pmf.npz"),
    )
    (ROOT / "counts.json").write_text(json.dumps(report, indent=2, allow_nan=False))
