"""W218. Translate projected starter revisions into pregame distribution changes."""

import json
from pathlib import Path

import numpy as np
from scipy.special import expit, logit

from research.allocation.minutes import subsets, total
from research.arena.data import checksum, require
from research.combinations.source import write
from research.memory.data import load
from research.memory.personal import saved
from research.redistribution.fit import LIMITS
from research.redistribution.score import comparison, distributions
from research.starters import roles
from research.stints import score
from research.walkforward.clock import blocks

HERE = Path(__file__).parent
ROOT = Path(".data/teammates")


def fixed(club, p, prior):
    """Batched W50 shift preserving participation, with five unlisted candidates."""
    logits = logit(prior)
    n = club.max() + 1
    low = np.full(n, -80.0)
    high = -low
    for _ in range(60):
        z = (low + high) / 2
        listed = total(club, p * expit(logits + z[club]))
        too_few = listed + 5 * expit(logit(0.02) + z) < 5
        low = np.where(too_few, z, low)
        high = np.where(too_few, high, z)
    result = expit(logits + z[club])
    np.testing.assert_allclose(
        total(club, p * result) + 5 * expit(logit(0.02) + z), 5, atol=1e-10, rtol=0
    )
    return result


def starter_probs(d):
    prior, _, _, p = score.load()
    for k in ("event", "pid", "team", "cut", "year", "starter", "play", "club"):
        np.testing.assert_array_equal(prior[k], d[k])
    calibrated = roles.calibrate(prior, p)[0]
    valid = d["year"] >= 2024
    path = roles.ROOT / "roles.npz"
    require(
        checksum(path) == json.loads((HERE.parent / "starters/roles.json").read_text())["panel"],
        "starter drift",
    )
    with np.load(path) as data:
        early = data["calibrated"][:, 2]
    club = np.unique(d["club"][valid], return_inverse=True)[1]
    np.testing.assert_allclose(
        fixed(club, d["30"][valid], calibrated[valid]), early[valid], atol=1e-11, rtol=0
    )
    late = early.copy()
    late[valid] = fixed(club, d["15"][valid], calibrated[valid])
    return early, late


def forecast(d, base, early, late, lag=0):
    # A zero revision cannot change the forecast. Train the slope using
    # observed deviations from T−30, keeping the same expected baseline.
    m = base[:, 0]
    x = np.column_stack([np.ones(len(m)), (m - 20) / 10, early - 0.5, d["15"] - 0.5])
    slope = np.zeros_like(base)
    y = d["y"]
    error = y - base
    gram = np.eye(x.shape[1]) * 100.0
    rhs = np.zeros((x.shape[1], error.shape[1]))
    used = 0
    for _, ix, past in blocks(d["cut"] + 900, d["ready"] + lag, weekly=True):
        rows = past[(d["year"][past] >= 2024) & (y[past, 0] > 0)]
        design = x[rows] * (d["starter"][rows] - early[rows])[:, None]
        gram += design.T @ design
        rhs += design.T @ error[rows]
        used += len(rows)
        if used >= 5000:
            slope[ix] = x[ix] @ np.linalg.solve(gram, rhs)

    def apply(q):
        v = np.maximum(0, base + np.clip((q - early)[:, None] * slope, -LIMITS, LIMITS))
        v[:, 0] = np.minimum(48, v[:, 0])
        v[:, -1] = np.minimum(1, v[:, -1])
        return v

    return apply(late), apply(d["starter"])


def run():
    ROOT.mkdir(parents=True, exist_ok=True)
    d, w4, _ = load()
    base = saved(d)["personal"]
    early, late = starter_probs(d)
    projected, oracle = forecast(d, base, early, late)
    delayed = forecast(d, base, early, late, 48 * 3600)[0]
    boundary = np.median(np.unique(d["cut"][d["year"] == 2026] + 900))
    safe = d["cut"] + 900 <= boundary
    fake = dict(d, starter=np.where(d["ready"] > boundary, ~d["starter"], d["starter"]))
    altered = forecast(fake, base, early, late)[0]
    np.testing.assert_array_equal(altered[safe], projected[safe])
    changes = int((altered != projected).any(1).sum())
    require(changes > 0, "inactive label audit")
    path = ROOT / "lineup.npz"
    np.savez_compressed(
        path, projected=projected, early=early, late=late, event=d["event"], pid=d["pid"]
    )
    means = dict(personal=base, projected=projected, delayed=delayed, hindsight=oracle)
    loss = distributions(d, dict(W4=w4, **means))
    del loss["W4"]
    starts = dict(early=d["30"] * early, refresh=d["15"] * early, projected=d["15"] * late)
    scores = {k: (v - d["starter"]) ** 2 for k, v in starts.items()}
    ref = json.loads((HERE.parent / "memory/personal.json").read_text())["results"]
    groups = subsets(d)
    results = {}
    for k in ("primary", "2025", "2026", "2027", "mate15", "own15"):
        mask = groups[k]
        played = mask & (d["y"][:, 0] > 0)
        np.testing.assert_array_equal(
            loss["personal"][played].mean(0), ref[k]["models"]["personal"]["rps"]
        )
        results[k] = dict(
            n=int(mask.sum()),
            played=int(played.sum()),
            revised=int((mask & (abs(late - early) > 1e-8)).sum()),
            starter={k: v[mask].mean() for k, v in scores.items()},
            tests=comparison(d, scores, mask, "refresh"),
            rps=comparison(d, loss, played, "personal", True),
        )
    print(results["primary"], flush=True)
    write(
        ROOT / "roles.json",
        dict(
            plan=checksum(HERE / "plan.md"),
            memory=checksum(HERE.parent / "memory/personal.json"),
            starter=checksum(HERE.parent / "starters/roles.json"),
            file=checksum(path),
            early=int(safe.sum()),
            changes=changes,
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
