"""Weekly walk-forward regression for five-minute price changes or outcomes."""

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from research.arena.data import require
from research.walkforward.clock import Ridge, monday


def train(d, settlement=False, trees=True, warmup=100):
    weeks = monday(d["time"])
    base = d["mean"][:, None]
    y = d["paid"][:, None] if settlement else d["future"]
    selected = d["lead"] == 30 if settlement else np.ones(len(weeks), bool)
    valid = selected & np.isfinite(y).all(axis=1)
    models = ("movement", "pressure", "interactions")
    pred = {k: np.full_like(y, np.nan) for k in models}
    if trees and not settlement:
        pred["tree"] = np.full_like(y, np.nan)
    trained = np.zeros(len(weeks), int)
    for t in np.unique(weeks[selected]):
        use = valid & (d["release"] <= t)
        n = len(np.unique(d["game"][use]))
        if n < warmup:
            continue
        test = selected & (weeks == t)
        require(not np.intersect1d(d["game"][use], d["game"][test]).size, "same game trained")
        trained[test] = n
        change = y[use] - base[use]
        for k in models:
            x = d[k]
            model = Ridge(x.shape[1], y.shape[1], lam=500)
            model.add(x[use], change)
            pred[k][test] = model.predict(x[test])
        if "tree" in pred:
            x = d["pressure"]
            for j in range(y.shape[1]):
                model = HistGradientBoostingRegressor(
                    max_iter=32,
                    max_leaf_nodes=7,
                    learning_rate=0.08,
                    min_samples_leaf=100,
                    l2_regularization=10,
                    random_state=713,
                    early_stopping=False,
                )
                model.fit(x[use], change[:, j])
                pred["tree"][test, j] = model.predict(x[test])
    keep = trained > 0
    forecasts = {k: np.clip(base + np.clip(z, -0.05, 0.05), 0.001, 0.999) for k, z in pred.items()}
    forecasts.update(
        {
            k: np.broadcast_to(a[:, None], y.shape)
            for k, a in (("home", d["m"][:, 0]), ("away", d["m"][:, 1]), ("average", d["mean"]))
        }
    )
    require(all(np.isfinite(v[keep]).all() for v in forecasts.values()), "missing predictions")
    return forecasts, trained
