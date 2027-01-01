"""Counterfactuals for individual box scores and team strength."""

import numpy as np

from research.arena.data import require
from research.lateprops.grade import paired
from statseye_lab.peers import peer_totals

from .data import ARMS, audit, rolling


def workloads(a, p):
    minutes = a["recent"]
    change = minutes * p - a["role"]
    scoring = a["mu"][:, 1]
    return np.column_stack(
        (
            change,
            p * scoring - a["fraction"] * scoring,
            change * minutes / 30,
            change * (scoring - 0.46 * minutes) / 10,
            p * minutes,
            p * (1 - p) * minutes**2,
            p * (minutes >= 24),
        )
    )


def peer_features(a, p):
    totals = peer_totals(a["group"], workloads(a, p))
    return np.column_stack(
        [
            totals,
            *(
                totals[:, :4] * v[:, None]
                for v in (a["recent"] / 30, a["fraction"], a["mu"][:, 1] / 20)
            ),
        ]
    )


def rotations(a, p, n):
    home = a["team"] == a["home"]
    sign = np.where(home, 1, -1)
    return np.column_stack(
        [np.bincount(a["game"], weights=sign * v, minlength=n) for v in workloads(a, p).T]
    )


def players(a, h, arms, delay):
    own = np.column_stack((a["own"], arms["W9"], a["status" + h]))
    release = np.where(a["minutes"] > 0, a["ready"] + delay * 3600, np.inf)
    errors = a["y"] - a["mu"]
    means = {}
    for k in ("individual", *ARMS):
        x = own if k == "individual" else np.column_stack((own, peer_features(a, arms[k])))
        args = a["cut"], release, x, errors, 2000, 1000
        delta = rolling(*args)
        if k == "combined":
            check = audit(*args, delta)
        means[k] = np.maximum(0, a["mu"] + delta)
    return means, check


def games(a, g, arms, delay):
    base = g["anchor"]
    release = g["released"] + delay * 3600
    errors = (g["spread"] - base)[:, None]
    forecasts = {"anchor": base}
    for k in ("individual", *ARMS):
        x = base[:, None]
        if k != "individual":
            x = np.column_stack((x, rotations(a, arms[k], len(base))))
        args = g["cut"], release, x, errors, 200, 100
        delta = rolling(*args)
        if k == "combined":
            check = audit(*args, delta)
        forecasts[k] = base + delta[:, 0]
    return forecasts, check


def score(frame, loss, use):
    """Resample all reported endpoints together within scenario and season."""
    pairs = []
    flat = {}
    rows = {}
    for name, values in loss.items():
        m = use.copy()
        if name.startswith("conditional"):
            m &= frame["minutes"] > 0
        rows[name] = dict(n=int(m.sum()), means={k: float(v[m].mean()) for k, v in values.items()})
        for k, v in values.items():
            require(np.isfinite(v[m]).all(), "non-finite predictions")
            flat[name + "_" + k] = np.where(m, v, np.nan)[use]
        for ref in ("W9", "sports", "individual"):
            pairs.append((name + "_combined", name + "_" + ref))
    d = {k: frame[k][use] for k in ("event", "cut")}
    tests = paired(d, flat, pairs)
    for name, r in rows.items():
        r["tests"] = {
            k: tests[f"{name}_combined_vs_{name}_{k}"] for k in ("W9", "sports", "individual")
        }
        r["passed"] = all(
            r["tests"][k][group]["interval"][1] < 0
            for k in ("W9", "sports")
            for group in ("game", "week")
        )
    return dict(games=len(set(d["event"])), rows=rows)
