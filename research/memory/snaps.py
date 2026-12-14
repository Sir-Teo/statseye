"""W210. Apply exposure-weighted memory to offense and defense in the NFL."""

import json

import numpy as np

from research.allocation import nfl, snap_models
from research.allocation.minutes import reconcile, total
from research.arena.data import require
from research.arena.metrics import weeks
from research.combinations.source import write

from .data import DAY, HERE, ROOT, flatten, history, versions


def signals(d):
    y = d["y"]
    active = (y > 0).astype(float)
    x = np.column_stack([active, y, y - active * d["m"], y - d["p"] * d["m"], y])
    exposure = np.column_stack([np.ones_like(y), active, active, np.ones_like(y), d["volume"] / 11])
    keys = [d["pid"], np.char.add(np.char.add(d["team"], "/"), d["pid"])]
    features = []
    for key in keys:
        h = history(
            key, d["cut"], d["ready"], d["cut"] + 1800, x, exposure, np.array([14, 90, 365]) * DAY
        )
        features.extend(
            [flatten(h.rate([0.8, 40, 0, 0, 0.5], [2, 2, 2, 2, 100])), h.exposure[:, :, 0]]
        )
    return np.column_stack(features)


def adjusted(d, ref, history_features):
    x = np.column_stack([snap_models.design(d), history_features])
    mask = d["year"] >= 2022
    estimates = np.zeros((len(x), 2))
    for year in range(2022, 2026):
        estimates[d["year"] == year] = snap_models.season(d, x, d["y"], year)[:, :2]
    p, m = estimates.T
    target = total(d["c"], ref["proportional"])
    cap = 100 * total(d["c"], p * (m > 0))
    result = p * reconcile(d["c"], p, m, m, np.minimum(target, cap), cap=100.0)
    require(np.isfinite(result[mask]).all(), "missing prediction")
    return result


def grade(d, baseline, prediction):
    use = d["year"] >= 2022
    reference = (baseline - d["y"]) ** 2
    loss = (prediction - d["y"]) ** 2

    def summary(m):
        return dict(
            n=int(m.sum()),
            base=reference[m].mean(),
            model=loss[m].mean(),
            delta=(loss[m] - reference[m]).mean(),
        )

    years = {str(y): summary(d["year"] == y) for y in range(2022, 2026)}
    group, w = weeks(d["year"][use], d["cut"][use])
    draws = (w @ np.bincount(group, weights=(loss - reference)[use])) / (w @ np.bincount(group))
    interval = np.quantile(draws, [0.025 / 4, 1 - 0.025 / 4]).tolist()
    return dict(
        primary=summary(use),
        years=years,
        weeks=w.shape[1],
        interval=interval,
        passed=bool(interval[1] < 0 and all(r["delta"] < 0 for r in years.values())),
    )


def run():
    records = nfl.load()
    pin = json.loads((HERE.parent / "allocation/snap_models.json").read_text())
    results = {}
    for unit, name in enumerate(nfl.UNITS):
        for lag in (48, 96):
            d = nfl.panel(records, unit, lag)
            ref, _ = nfl.predict(d)
            baseline = snap_models.forecast(d, ref)[0]["allocated"]
            x = signals(d)
            boundary = np.median(d["cut"][d["year"] == 2024])
            later = d["ready"] > boundary
            altered = signals(
                dict(d, y=np.where(later, 0, d["y"]), volume=np.where(later, 1, d["volume"]))
            )
            np.testing.assert_array_equal(x[d["cut"] <= boundary], altered[d["cut"] <= boundary])
            changed = int((x != altered).any(1).sum())
            require(changed > 0, "no changes after perturbation")
            pred = adjusted(d, ref, x)
            r = grade(d, baseline, pred)
            r.update(changed=changed, early=int((d["cut"] <= boundary).sum()))
            key = name + str(lag)
            original = pin["reports"][key]["results"]["primary"]["scores"]["allocated"]["mse"]
            require(r["primary"]["base"] == original, "W165 drift")
            results[key] = r
            print(key, r["primary"], r["interval"], flush=True)
    ROOT.mkdir(parents=True, exist_ok=True)
    write(
        ROOT / "snaps.json",
        dict(
            versions=versions(), results=results, passed=all(r["passed"] for r in results.values())
        ),
    )


if __name__ == "__main__":
    run()
