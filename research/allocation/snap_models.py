"""W165. Annual mean, conditional mean and median models for snap counts."""

import json

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor

from research.arena.data import checksum, require
from research.arena.metrics import binary, weeks
from research.combinations.source import write

from .data import HERE, ROOT
from .minutes import first, reconcile, total
from .nfl import UNITS, load, panel, predict


def design(d):
    c = d["c"]
    p, m = d["p"], d["m"]
    history = np.where(d["lags"] < 0, np.nan, d["lags"])
    return np.column_stack(
        [
            d["lags"],
            d["last"],
            p,
            p * m,
            m,
            d["appearances"],
            d["average"],
            np.nanstd(history, axis=1),
            total(c, p * m)[c],
            d["n"],
            total(c, p)[c],
        ]
    )


def season(d, x, y, year):
    use = d["year"] == year
    train = (d["year"] < year) & (d["ready"] < d["cut"][use].min())
    require(d["ready"][train].max() < d["cut"][use].min(), "label not yet released")
    settings = dict(
        max_iter=64, max_leaf_nodes=12, min_samples_leaf=100, early_stopping=False, random_state=165
    )
    clf = HistGradientBoostingClassifier(**settings)
    p = clf.fit(x[train], y[train] > 0).predict_proba(x[use])[:, 1]

    def model(mask, loss="squared_error"):
        obj = HistGradientBoostingRegressor(loss=loss, **settings)
        return np.clip(obj.fit(x[mask], y[mask]).predict(x[use]), 0, 100)

    return np.column_stack(
        [p, model(train & (y > 0)), model(train), model(train, "absolute_error")]
    )


def forecast(d, ref, stress=False):
    x = design(d)
    y = d["y"]
    c = d["c"]
    pred = np.zeros((len(y), 4))
    for year in range(2022, 2026):
        rows = d["year"] == year
        pred[rows] = season(d, x, y, year)
        if stress and year == 2024:
            altered = np.where(d["year"] >= year, 0, y)
            np.testing.assert_array_equal(season(d, x, altered, year), pred[rows])
    p, m, direct, median = pred.T
    target = total(c, ref["proportional"])
    active = d["year"][first(c)] >= 2022
    cap = 100 * total(c, p * (m > 0))
    clipped = int((active & (target > cap)).sum())
    balanced = reconcile(c, p, m, m, np.minimum(target, cap), cap=100.0)
    return dict(direct=direct, conditional=p * m, allocated=p * balanced, median=median), p, clipped


def grade(d, ref, pred, p):
    test = d["year"] >= 2022
    y = d["y"]
    all_models = dict(proportional=ref["proportional"], last=ref["last"], **pred)
    results = {}
    for name, m in [("primary", test)] + [(str(i), d["year"] == i) for i in range(2022, 2026)]:
        metrics = {
            k: dict(mse=((v[m] - y[m]) ** 2).mean(), mae=abs(v[m] - y[m]).mean())
            for k, v in all_models.items()
        }
        results[name] = dict(
            n=int(m.sum()),
            scores=metrics,
            appearance=dict(
                frequency=binary(d["p"][m], y[m] > 0), classifier=binary(p[m], y[m] > 0)
            ),
        )
    group, w = weeks(d["year"][test], d["cut"][test])
    sizes = w @ np.bincount(group)
    tests = {}
    for k in pred:
        key, baseline, family = ("mae", "last", 2) if k == "median" else ("mse", "proportional", 6)
        power = 1 if k == "median" else 2
        err = abs(pred[k][test] - y[test]) ** power - abs(ref[baseline][test] - y[test]) ** power
        draws = w @ np.bincount(group, weights=err) / sizes
        ci = np.quantile(draws, [0.025 / family, 1 - 0.025 / family])
        tests[k] = dict(
            delta=err.mean(),
            simultaneous=ci.tolist(),
            passed=bool(
                ci[1] < 0
                and all(
                    results[str(year)]["scores"][k][key]
                    < results[str(year)]["scores"][baseline][key]
                    for year in range(2022, 2026)
                )
            ),
        )
    return dict(results=results, tests=tests)


def run():
    data = load()
    pin = json.loads((HERE / "nfl.json").read_text())
    reports = {}
    for u, name in enumerate(UNITS):
        for delay in (48, 96):
            d = panel(data, u, delay)
            ref, _ = predict(d)
            pred, p, short = forecast(d, ref, stress=delay == 48)
            result = grade(d, ref, pred, p)
            control = pin["reports"][name]
            if delay == 96:
                control = control["delay"]
            require(
                result["results"]["primary"]["scores"]["proportional"]["mse"]
                == control["results"]["primary"]["mse"]["proportional"],
                "W164 drift",
            )
            reports[name + str(delay)] = dict(**result, short=short)
            print(name, delay, result["tests"], flush=True)
    write(
        ROOT / "snap_models.json",
        dict(
            plan=checksum(HERE / "snap_models.md"), nfl=checksum(HERE / "nfl.json"), reports=reports
        ),
    )


if __name__ == "__main__":
    run()
