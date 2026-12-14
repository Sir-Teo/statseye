"""W270. Align the two clocks and hold the history features fixed."""

from pathlib import Path

import numpy as np
from scipy.special import ndtr

from research.arena.data import checksum, require
from research.arena.games import kalman
from research.availability.data import load
from research.availability.models import metadata, replay
from research.availability.propagate import forecasts
from research.frontier.counts import get
from research.participation.fit import panel
from research.walkforward.clock import Ridge, blocks, monday
from statseye.nba_features import STATS

ROOT = Path(".data/ripple")
HERE = Path(__file__).parent
PLAN = "effc22bb655107977f4d33443d8415bf7d003177695e03ab84d998b0f1818feb"
ARMS = ("W9", "sports", "listed", "combined")


def inputs():
    require(checksum(HERE / "plan.md") == PLAN, "plan drift")
    ROOT.mkdir(exist_ok=True, parents=True)
    a = load()
    d = panel()
    pg = d["pg"]
    ix = (d["year"][pg] >= 2026) & np.isfinite(d["ready"][pg])
    ids, g = np.unique(pg[ix], return_inverse=True)
    games = {
        k: d[k][ids] for k in ("cut", "year", "ready", "event", "spread", "released", "margin")
    }
    for k in ("cut", "event", "ready", "year"):
        np.testing.assert_array_equal(a[k], games[k][g])
    np.testing.assert_array_equal(a["pid"], d["pids"][ix])
    require(len(set(zip(a["event"], a["pid"], strict=True))) == len(g), "duplicate player")
    # Only past game results, released lines, home advantage and rest.
    rest = np.clip(d["gx"][:, 3], -3, 3) * 0.3 - 0.55 * d["gx"][:, 4]
    games["anchor"] = (kalman(d, correct=False) + rest)[ids]
    require((games["released"] >= games["cut"] + 45000).all(), "line release")
    x = d["px"][ix]
    a["group"] = 2 * g + (a["team"] == a["away"])
    a["game"] = g
    a["y"] = d["py"][ix]
    a["mu"] = np.column_stack([get(x, k + "_10") for k in STATS])
    np.testing.assert_array_equal(a["mu"][:, 0], a["recent"])
    np.testing.assert_array_equal(a["y"][:, :2], np.column_stack((a["minutes"], a["points"])))
    a["own"] = np.column_stack(
        [
            get(x, k)
            for k in (
                "home",
                "rest",
                "role_min",
                "role_sd",
                "recent_min",
                "fraction",
                "gap",
                "previous_min",
                "last_played_min",
                "career_window",
                "opponent_allowed",
                *(f"{k}_{n}" for k in STATS for n in (3, 10, 30)),
                *(k + "_rate" for k in STATS[1:]),
            )
        ]
    )
    return a, games


def chances(a, h, delay):
    baseline = a["prior" + h]
    if delay:
        p, x, _ = metadata(a, h)
        arms, _ = replay(a, 30, p, x, 28, delay)
    else:
        f = forecasts("listing")
        arms = {k: f[h + "_" + k] for k in ARMS}
    use = np.isfinite(arms["W9"])
    for k in ARMS:
        require(np.array_equal(np.isfinite(arms[k]), use), "different coverage")
        arms[k] = np.where(use, arms[k], baseline)
        require(((arms[k] >= 0) & (arms[k] <= 1)).all(), "invalid chance")
    np.testing.assert_array_equal(arms["W9"], baseline)
    return arms, use


def rolling(cut, release, x, errors, lam, minimum):
    require((release > cut).all() and np.isfinite(x).all(), "invalid clock or inputs")
    model = Ridge(x.shape[1], errors.shape[1], lam=lam)
    result = np.zeros_like(errors, dtype=float)
    for t, rows, train in blocks(monday(cut), release):
        if len(train):
            require(release[train].max() <= t <= cut[rows].min(), "feedback leakage")
            model.add(x[train], errors[train])
        if model.n >= minimum:
            result[rows] = model.predict(x[rows])
    return result


def audit(cut, release, x, y, lam, minimum, reference):
    pivot = np.median(np.unique(monday(cut)))
    early = monday(cut) <= pivot
    flipped = y.copy()
    flipped[release > pivot] += 10
    other = rolling(cut, release, x, flipped, lam, minimum)
    np.testing.assert_array_equal(reference[early], other[early])
    changed = (abs(other - reference) > 1e-9).any(1)
    require(changed.any(), "mutation ineffective")
    return dict(early=int(early.sum()), later_changed=int(changed.sum()), pivot=int(pivot))


def winner(margin):
    return np.clip(ndtr(margin / 13.5), 1e-8, 1 - 1e-8)
