"""Build historical threshold forecasts and refit on released errors only."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.players import rps
from research.frontier.counts import STATS5, context, get, threshold
from research.stints.source import ROOT as P12

from .calibration import apply, moments, weekly
from .risk import EXTRA, HERE, ROOT, W12, memory, panel, save

KEYS = ("W12", "global", "role", "risk", "memory", "full", "spread", "delayed")
REGIONS = {"low": (0.05, 0.20), "central": (0.40, 0.60), "high": (0.80, 0.95)}


def load():
    d, a, ix, base = panel()
    pin = json.loads((HERE / "risk.json").read_text())
    require(
        checksum(ROOT / "risk.npz") == pin["file"]
        and checksum(HERE / "plan.md") == pin["plan"]
        and checksum(HERE / "design.md") == pin["design"]
        and checksum(W12 / "scores.json") == pin["baseline"],
        "risk drift",
    )
    risk = dict(np.load(ROOT / "risk.npz"))
    use = d["year"] >= 2024
    return {k: v[use] for k, v in d.items()}, a, ix[use], base, {k: v[use] for k, v in risk.items()}


def original(d, a, ix, base, j, stat, years=(2024, 2025, 2026, 2027)):
    g = a["pg"]
    x, y = a["px"], a["py"]
    year = a["year"][g]
    ready = a["ready"][g]
    parts = {}
    for season in years:
        use = d["year"] == season
        t = d["cut"][use].min()
        train = (year >= 2018) & (year < season) & (y[:, 0] > 0) & (ready < t)
        require(ready[train].max() < t, "unreleased calibration")
        test = ix[use]
        pair = context(x[train], stat), context(x[test], stat)
        parts[season] = threshold(base[train, j], base[test, j], y[train, j], pair)
    # Fixed storage independent of labels in later seasons. Never truncate mass.
    width = dict(pts=128, reb=64, ast=48, fg3m=32, pra=160)[stat]
    require(all(v.shape[1] <= width for v in parts.values()), "expand storage")
    pmf = np.zeros((len(ix), width))
    for season, values in parts.items():
        pmf[d["year"] == season, : values.shape[1]] = values
    return pmf


def design(d, risk, j, stat, pmf, lag=0):
    return inputs(d, risk, j, stat, memory(d, errors(d, j, pmf), lag), lag)


def errors(d, j, pmf):
    m = d["mu"][:, 0]
    z = np.arange(pmf.shape[1])
    center = pmf @ z
    sd = np.sqrt(np.maximum(pmf @ (z * z) - center**2, 0.25))
    y = d["y"][:, j]
    miss = np.clip((y - center) / sd, -4, 4)
    minutes = np.clip((d["y"][:, 0] - m) / 6, -4, 4)
    return np.column_stack(
        (
            miss,
            np.abs(miss) - 0.8,
            miss**2 - 1,
            minutes,
            np.abs(minutes) - 0.8,
            minutes * miss,
            np.ones(len(m)),
        )
    )


def inputs(d, risk, j, stat, prev, lag=0):
    x = d["x"]
    p = d["chance"]
    play = d["play"]
    m = d["mu"][:, 0]
    mu = d["mu"][:, j]
    rate = (mu + 1) / (m + 4)
    role = np.column_stack(
        (
            np.ones(len(x)),
            (m - 22) / 10,
            (m - 22) ** 2 / 100,
            (mu - 6) / (mu + 6),
            rate,
            play - 0.8,
            p - 0.5,
            p * (1 - p),
            (get(x, "role_sd") - 7) / 5,
            get(x, "fraction") - 0.7,
            (get(x, "min_10") - m) / 6,
            get(x, "other_minutes") / 60,
            get(x, "questionable"),
            get(x, "fg3a_30") / 5,
            get(x, "fta_30") / 4,
            get(x, stat + "_rate"),
            d["changed"],
        )
    )
    errors = risk["delayed" if lag else "risk"] - np.array([4.5, 0.08, 0.08])
    features = np.column_stack(
        (role, errors, errors * rate[:, None], errors * ((m - 22) / 10)[:, None], prev)
    )
    context_cols = np.arange(role.shape[1])
    all_cols = np.arange(features.shape[1])
    base = len(all_cols) - prev.shape[1]
    columns = {
        "global": [0],
        "role": context_cols,
        "risk": all_cols[:base],
        "memory": np.r_[context_cols, all_cols[base:]],
        "full": all_cols,
        "spread": all_cols,
    }
    specs = {k: (v, (1,) if k == "spread" else (0, 1, 2)) for k, v in columns.items()}
    return features, specs


def cumulative(pmf):
    # The unused support has exactly zero score gradient, including floating-point tails.
    f = np.clip(pmf.cumsum(axis=1)[:, :-1], 0, 1)
    final = pmf.shape[1] - 1 - np.argmax(pmf[:, ::-1] > 0, axis=1)
    f[np.arange(f.shape[1]) >= final[:, None]] = 1
    return f


def calibrated(d, risk, j, stat, pmf):
    f = cumulative(pmf)
    y = d["y"][:, j]
    g, h = moments(f, y)
    logs = {}
    params = {}
    for lag in (0, EXTRA):
        x, specs = design(d, risk, j, stat, pmf, lag)
        if lag:
            specs = {"delayed": specs["full"]}
        released = np.where(d["y"][:, 0] > 0, d["ready"] + lag, np.inf)
        coefs, log = weekly(d["cut"], released, x, g, h, specs)
        params.update(coefs)
        logs[str(lag)] = log
    return f, params, logs


def bands(f, y, params, m):
    reference = f[m]
    outcomes = y[m, None] <= np.arange(f.shape[1])
    result = {}
    for name, (low, high) in REGIONS.items():
        use = (reference >= low) & (reference <= high)
        v = outcomes[use]
        result[name] = dict(
            n=len(v),
            observed=v.mean(),
            reference=reference[use].mean(),
            full=apply(reference, params["full"][m]).cumsum(1)[:, :-1][use].mean(),
        )
    return result


def run():
    d, a, ix, base, risk = load()
    ref = json.loads((W12 / "scores.json").read_text())
    require(checksum(P12 / "scores.npz") == ref["file"], "invalid reference")
    with np.load(P12 / "scores.npz") as f:
        reference = f["slots"][-len(ix) :]
    main = np.isin(d["year"], [2025, 2026]) & (d["y"][:, 0] > 0)
    partial = d["year"] == 2027
    test = main | (partial & (d["y"][:, 0] > 0))
    scores = {k: np.full((len(ix), 5), np.nan) for k in KEYS}
    tails = {}
    log = None
    for j, stat in enumerate(STATS5, 1):
        pmf = original(d, a, ix, base, j, stat)
        y = d["y"][:, j]
        f, params, windows = calibrated(d, risk, j, stat, pmf)
        require(log is None or log == windows, "different windows")
        log = windows
        tails[stat] = bands(f, y, params, main)
        scores["W12"][test, j - 1] = rps(pmf[test], y[test])
        require(
            np.allclose(scores["W12"][test, j - 1], reference[test, j - 1], atol=1e-10, rtol=0),
            "W12 score mismatch",
        )
        masses = {"W12": pmf[partial]}
        for key, v in params.items():
            for start in range(0, len(ix), 8192):
                b = np.arange(start, min(len(ix), start + 8192))
                sel = b[test[b]]
                if len(sel):
                    scores[key][sel, j - 1] = rps(apply(f[sel], v[sel]), y[sel])
            masses[key] = apply(f[partial], v[partial])
        np.savez(ROOT / (stat + ".npz"), **masses)
        print(stat, flush=True)
    np.savez(ROOT / "scores.npz", **scores)
    save(
        "forecasts",
        dict(
            tails=tails,
            windows=log,
            risk=checksum(HERE / "risk.json"),
            files={k: checksum(ROOT / (k + ".npz")) for k in (*STATS5, "scores")},
        ),
    )


if __name__ == "__main__":
    run()
