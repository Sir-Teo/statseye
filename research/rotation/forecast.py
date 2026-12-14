"""Annual nonlinear corrections to W2's strictly prequential opportunity forecasts."""

import json
from pathlib import Path

import numpy as np
from scipy.optimize import nnls
from sklearn.ensemble import HistGradientBoostingRegressor

from research.arena.data import checksum, require
from research.dynamic.state import PRIOR
from research.dynamic.state import ROOT as W2
from research.frontier.counts import STATS5, get
from research.walkforward.longrun import sample
from statseye.learn import ROLE
from statseye.nba_features import ABSENCE

HERE = Path(__file__).parent
ROOT = Path(".data/rotation")
OPTIONS = ("minutes", "direct", "stack")


def inputs(d, base, flags):
    x = d["px"]
    club = 2 * d["pg"] + get(x, "home").astype(int)
    chance = (0.15 + 0.85 * get(x, "fraction")) * (
        1 - sum(w * get(x, k.lower()) for k, w in ABSENCE.items())
    )
    duration = np.clip(base[:, 0], 0, 44)

    def others(values):
        return np.bincount(club, weights=values)[club] - values

    vacancy = 240 - others(chance * duration) - duration
    rates = x[:, [ROLE.index(k + "_rate") for k in STATS5]]
    z = np.column_stack(
        (
            x,
            base,
            flags,
            base[:, 1:] - rates * duration[:, None],
            chance,
            vacancy,
            others(chance),
            others(chance * (duration >= 24)),
            others(chance * (duration >= 12)),
            others(chance * duration * duration),
            others(chance * (1 - chance) * duration**2),
            others(chance * get(x, "role_sd")),
            others(chance * get(x, "recent_min")),
            others(chance * get(x, "previous_min")),
            *[others(chance * np.maximum(base[:, j], 0)) for j in range(1, 6)],
            np.minimum(240 / np.maximum(240 - vacancy, 120), 1.25) * duration,
            get(x, "gap") - get(x, "rest"),
        )
    )
    return z


def fit_weights(errors, first, second):
    # Nonnegative adjustments with leftover weight on the original W2 prediction.
    weights = []
    for j in range(errors.shape[1]):
        x = np.column_stack((first[:, j], second[:, j]))
        if j == 0:
            w = np.array([1.0, 0.0])
        else:
            w = nnls(x, errors[:, j])[0]
            if w.sum() > 1:
                # Project onto the linear blend segment by least squares.
                delta = x[:, 0] - x[:, 1]
                a = np.clip(delta @ (errors[:, j] - x[:, 1]) / max(delta @ delta, 1e-9), 0, 1)
                w = np.array([a, 1 - a])
        weights.append(w)
    return np.array(weights)


def estimator():
    return HistGradientBoostingRegressor(
        max_iter=110,
        max_leaf_nodes=15,
        min_samples_leaf=100,
        l2_regularization=20.0,
        learning_rate=0.06,
        early_stopping=False,
        random_state=20261213,
        max_bins=127,
    )


def rolling(x, year, t, ready, y, base):
    stage = np.zeros_like(base)
    direct = np.zeros_like(base)
    stack = np.zeros_like(base)
    log = []
    good = np.isfinite(ready) & (y[:, 0] > 0) & (year >= 2018)
    errors = y - base
    for season in np.unique(year[year >= 2019]):
        test = year == season
        start = t[test].min()
        fit = good & (year < season) & (ready <= start)
        val = fit & (year >= 2019)
        require(
            fit.any()
            and (t[fit] < start).all()
            and np.isfinite(x[fit | test]).all()
            and np.isfinite(errors[fit]).all(),
            "invalid training",
        )
        weights = (
            fit_weights(errors[val], stage[val], direct[val])
            if val.any()
            else np.tile([0.5, 0.5], (6, 1))
        )
        train = x[fit]
        pred = x[test]
        for j in range(6):
            model = estimator()
            model.fit(train, errors[fit, j])
            direct[test, j] = model.predict(pred)
        rates = (np.maximum(base[test, 1:], 0) + PRIOR * 5) / (np.maximum(base[test, 0:1], 0) + 5)
        stage[test, 0] = direct[test, 0]
        stage[test, 1:] = rates * direct[test, :1]
        stack[test] = stage[test] * weights[:, 0] + direct[test] * weights[:, 1]
        rec = dict(
            year=int(season),
            start=int(start),
            latest=int(ready[fit].max()),
            train=int(fit.sum()),
            inner=int(val.sum()),
            weights=weights.tolist(),
        )
        print(rec, flush=True)
        log.append(rec)
    return {
        k: np.maximum(0.0, base + v) for k, v in zip(OPTIONS, (stage, direct, stack), strict=True)
    }, log


def run():
    ROOT.mkdir(parents=True, exist_ok=True)
    d = sample()
    g = d["pg"]
    ref = json.loads((W2 / "players.json").read_text())
    require(checksum(W2 / "means.npz") == ref["means"], "different baseline")
    with np.load(W2 / "means.npz") as f:
        base, flags = f["combined"], f["flags"]
    x = inputs(d, np.nan_to_num(base), flags)
    year, t, ready = d["year"][g], d["cut"][g], d["ready"][g]
    require(np.isfinite(base[year >= 2018]).all(), "no anchor")
    candidates, log = rolling(x, year, t, ready, d["py"], base)
    np.savez(ROOT / "means.npz", **candidates)
    output = dict(plan=checksum(HERE / "plan.md"), fit=log, means=checksum(ROOT / "means.npz"))
    (ROOT / "fit.json").write_text(
        json.dumps(output, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
