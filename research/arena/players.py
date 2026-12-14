"""Portable ridge control, gradient boosting, minutes × rate and distribution forests."""

import gc

import numpy as np
from scipy.special import expit
from sklearn.ensemble import (
    ExtraTreesRegressor,
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
)

from statseye.learn import PLAY, ROLE, STATS, _fit, _pmfs, scores

from .data import require
from .games import no_report
from .metrics import early, fold_indices, intervals, timer

COUNT = STATS[1:]
MODELS = ("ridge", "boost", "rate", "forest", "pool")


def boost(binary=False):
    cls = HistGradientBoostingClassifier if binary else HistGradientBoostingRegressor
    return cls(
        max_iter=80,
        learning_rate=0.075,
        max_leaf_nodes=15,
        min_samples_leaf=120,
        l2_regularization=8,
        early_stopping=False,
        random_state=138,
    )


def probabilities(bins, pred):
    centers = np.array([m for m, _ in bins])
    pmfs = np.array([p for _, p in bins])
    pos = np.interp(pred, centers, np.arange(len(centers)))
    lidx = pos.astype(int)
    ridx = np.minimum(lidx + 1, len(centers) - 1)
    w = (pos - lidx)[:, None]
    return (1 - w) * pmfs[lidx] + w * pmfs[ridx]


def rps(pmf, y):
    # Beyond historical support the terminal CDF is one.
    require(np.all(pmf >= -1e-12) and np.allclose(pmf.sum(axis=1), 1), "bad count distribution")
    hi = pmf.shape[1]
    out = np.zeros(len(y))
    for i in range(0, len(y), 2048):
        ix = slice(i, i + 2048)
        actual = np.arange(hi) >= y[ix, None]
        out[ix] = np.square(pmf[ix].cumsum(1) - actual).sum(1) + np.maximum(0, y[ix] - hi)
    return out


class Forest:
    """One honest-in-time fit. Keep counts by leaf for all five separate marginals."""

    def fit(self, x, y):
        self.trees = ExtraTreesRegressor(
            n_estimators=32,
            min_samples_leaf=120,
            max_depth=14,
            max_features=0.6,
            random_state=711,
            n_jobs=1,
        )
        self.trees.fit(x, y / np.maximum(y.std(0), 0.1))
        leaves = self.trees.apply(x)
        self.tables = []
        for col in y.T.astype(int):
            tables = []
            for leaf in leaves.T:
                width = col.max() + 1
                counts = np.bincount(
                    leaf * width + col, minlength=(leaf.max() + 1) * width
                ).reshape(-1, width)
                tables.append(counts / np.maximum(1, counts.sum(1, keepdims=True)))
            self.tables.append(tables)
        return self

    def pmf(self, leaves, index):
        groups = self.tables[index]
        out = np.zeros((len(leaves), groups[0].shape[1]))
        for leaf, table in zip(leaves.T, groups, strict=True):
            out += table[leaf]
        return out / len(groups)


def minute_models(x, y, z, cost):
    played = y[:, 0] > 0
    out = ROLE.index("out")
    with timer(cost, "play_linear_fit"):
        m = _fit(x[:, : len(PLAY)], played, PLAY, 25, binary=True)[0]
        rate = (played[x[:, out] == 1].sum() + 0.1) / ((x[:, out] == 1).sum() + 100)
    with timer(cost, "play_linear_predict"):
        linear = expit(scores(m, z, ROLE))
        linear[z[:, out] == 1] = rate
    with timer(cost, "play_boost_fit"):
        entry = boost(True).fit(x, played)
    with timer(cost, "play_boost_predict"):
        tree = entry.predict_proba(z)[:, 1]
    with timer(cost, "direct_fit"):
        direct = boost().fit(x, y[:, 0])
    with timer(cost, "direct_predict"):
        minutes = np.maximum(0, direct.predict(z))
    return linear, tree, minutes


def season(data, year, tag, folder):
    train, test = fold_indices(data, year)
    a, b = train[data["pg"]], test[data["pg"]]
    x, y = data["px"][a], data["py"][a]
    testx = data["px"][b]
    outage = tag == "nba" and year != 2027
    z = np.vstack([testx, no_report(testx)]) if outage else testx
    n = len(testx)
    cost = {"training_rows": int(len(x)), "prediction_rows": len(z)}
    play, play_tree, direct = minute_models(x, y, z, cost)
    played = y[:, 0] > 0
    x, y = x[played], y[played]
    target = data["py"][b]
    target = np.vstack([target, target]) if outage else target
    out = {"play_linear": play, "play_boost": play_tree, "min_direct": direct}
    with timer(cost, "ridge_fit"):
        linear = _fit(x, y, ROLE, 200)
    with timer(cost, "ridge_predict"):
        linear_minutes = np.maximum(0, scores(linear[0], z, ROLE))
        out["min_linear"] = play * linear_minutes
    with timer(cost, "duration_fit"):
        duration = boost().fit(x, y[:, 0])
        mtrain = duration.predict(x)
    with timer(cost, "duration_predict"):
        mtest = np.maximum(0, duration.predict(z))
        out["min_two_stage"] = play_tree * mtest
        out["min_pool"] = 0.5 * (out["min_two_stage"] + direct)
    with timer(cost, "forest_fit"):
        forest = Forest().fit(x, y[:, 1:])
    with timer(cost, "forest_predict"):
        leaves = forest.trees.apply(z)
    # Each method forecasts all candidates before we restrict scoring to appearances.
    for k in MODELS:
        out["rps_" + k] = np.empty((len(z), len(COUNT)))
        out["mae_" + k] = np.empty_like(out["rps_" + k])
    saved = {}
    for i, stat in enumerate(COUNT):
        values = y[:, i + 1]
        curves, raw = {}, {}
        with timer(cost, "ridge_curve_" + stat):
            curves["ridge"] = _pmfs(values, scores(linear[i + 1], x, ROLE))
        with timer(cost, "ridge_predict_" + stat):
            raw["ridge"] = np.maximum(0, scores(linear[i + 1], z, ROLE))
        with timer(cost, "boost_fit_" + stat):
            model = boost().fit(x, values)
            curves["boost"] = _pmfs(values, model.predict(x))
        with timer(cost, "boost_predict_" + stat):
            raw["boost"] = np.maximum(0, model.predict(z))
        with timer(cost, "rate_fit_" + stat):
            rate = ROLE.index(stat + "_rate")
            curves["rate"] = _pmfs(values, mtrain * x[:, rate])
        with timer(cost, "rate_predict_" + stat):
            raw["rate"] = mtest * z[:, rate]
        # Keep only one chunk of dense probability vectors in memory.
        if year == 2027:
            for k in MODELS:
                saved[k + "_" + stat] = np.empty((n, int(values.max()) + 1), dtype="f4")
        for first in range(0, len(z), 2048):
            ix = slice(first, first + 2048)
            means = {k: v[ix] for k, v in raw.items()}
            pmfs = {}
            for k in curves:
                with timer(cost, k + "_predict_" + stat):
                    pmfs[k] = probabilities(curves[k], means[k])
            with timer(cost, "forest_predict_" + stat):
                pmfs["forest"] = forest.pmf(leaves[ix], i)
                means["forest"] = pmfs["forest"] @ np.arange(pmfs["forest"].shape[1])
            with timer(cost, "pool_predict_" + stat):
                members = ("ridge", "boost", "forest")
                pmfs["pool"] = sum(pmfs[k] for k in members) / len(members)
                means["pool"] = sum(means[k] for k in members) / len(members)
            for k in MODELS:
                out["rps_" + k][ix, i] = rps(pmfs[k], target[ix, i + 1])
                out["mae_" + k][ix, i] = abs(means[k] - target[ix, i + 1])
                if year == 2027:
                    saved[k + "_" + stat][ix] = pmfs[k]
        del model
        gc.collect()
    game = data["pg"][b]
    if saved:
        np.savez(
            folder / "prop-probabilities.npz",
            event=data["event"][game],
            player=data["pids"][b],
            cut=data["cut"][game],
            **saved,
        )
    evidence = {k: v[:n] for k, v in out.items()}
    if outage:
        evidence.update({"missing_" + k: v[n:] for k, v in out.items()})
    evidence.update(
        year=data["year"][game],
        event=data["event"][game],
        player=data["pids"][b],
        cut=data["cut"][game],
        role=testx[:, ROLE.index("role_min")],
        early=early(data)[game],
        minutes=target[:n, 0],
    )
    return evidence, cost


def run(data, years, tag, folder):
    all_results = []
    costs = {}
    for year in years:
        result, cost = season(data, year, tag, folder)
        costs[str(year)] = cost
        all_results.append(result)
        gc.collect()
        print(tag, year, len(result["event"]), flush=True)
    # Store the clean and outage arrays separately. No outage score for a season we did not run.
    combined = {}
    for name in all_results[0]:
        parts = []
        for item in all_results:
            if name in item:
                parts.append(item[name])
            else:
                parts.append(np.full_like(item[name.removeprefix("missing_")], np.nan))
        combined[name] = np.concatenate(parts)
    return combined, MODELS, costs


def report(preds, keys, years):
    whole = np.isin(preds["year"], years)
    active = preds["minutes"] > 0

    def metric(prefix, mask):
        playing = mask & active

        def score(what, k):
            return preds[prefix + what + "_" + k][playing].mean(0)

        base = score("rps", "ridge")
        return {
            "candidates": int(mask.sum()),
            "appearances": int(playing.sum()),
            "minutes": {
                k: float(abs(preds[prefix + "min_" + k][mask] - preds["minutes"][mask]).mean())
                for k in ("linear", "direct", "two_stage", "pool")
            },
            "appearance": {
                k: float(np.square(preds[prefix + "play_" + k][mask] - active[mask]).mean())
                for k in ("linear", "boost")
            },
            "stats": {
                k: {
                    "relative_rps": float(np.mean(score("rps", k) / base - 1)),
                    "rps": dict(zip(COUNT, score("rps", k), strict=True)),
                    "mae": dict(zip(COUNT, score("mae", k), strict=True)),
                }
                for k in keys
            },
        }

    report = {
        "total": metric("", whole),
        "seasons": {str(y): metric("", preds["year"] == y) for y in years},
        "first_month": metric("", whole & preds["early"]),
        "large_role": metric("", whole & (preds["role"] >= 30)),
    }
    if "missing_rps_ridge" in preds and np.isfinite(preds["missing_rps_ridge"][whole]).all():
        report["outage"] = metric("missing_", whole)
    on = whole & active
    report["rps_family"] = intervals(
        preds["year"][on],
        preds["cut"][on],
        preds["rps_ridge"][on],
        {k: preds["rps_" + k][on] for k in keys if k != "ridge"},
        relative=True,
    )
    minutes = preds["minutes"][whole]
    report["minutes_family"] = intervals(
        preds["year"][whole],
        preds["cut"][whole],
        abs(minutes - preds["min_linear"][whole]),
        {k: abs(minutes - preds["min_" + k][whole]) for k in ("direct", "two_stage", "pool")},
    )
    report["appearance_family"] = intervals(
        preds["year"][whole],
        preds["cut"][whole],
        (active[whole] - preds["play_linear"][whole]) ** 2,
        {"boost": (active[whole] - preds["play_boost"][whole]) ** 2},
    )
    return report
