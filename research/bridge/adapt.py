"""Use only out-of-sample forecasts to learn local weights after outcomes arrive."""

import json

import numpy as np
from scipy.optimize import minimize

from research.arena.data import checksum, require
from research.walkforward.clock import blocks, monday
from statseye_lab.blend import Blend, Candidates

from .meta import HERE, save
from .transfer import build, economic, features, instant_pivot, timestamp, train


def replay(q, test, a, b, delay=0, corrupt=False):
    indices = np.flatnonzero(test)
    obj = Blend()
    weights = np.zeros((len(a), 4))
    targets = q["future"][:, 0]
    release = q["release"] + delay
    valid = np.isfinite(targets)
    groups = np.char.add(q["stat"], np.where(q["width"] <= 0.01000001, "-tight", "-wide"))
    candidates = {
        i: Candidates(
            timestamp(q["time"][i]), str(groups[i]), float(q["base"][i]), float(a[i]), float(b[i])
        )
        for i in indices
    }
    for t, subset, feedback in blocks(q["time"][indices], release[indices]):
        for i in indices[feedback]:
            if valid[i]:
                y = 1.0 if corrupt and release[i] > instant_pivot() else float(targets[i])
                obj.learn(candidates[i], y, available_at=timestamp(release[i]))
        at = timestamp(t)
        rows = indices[subset]
        common = obj.weights(at)
        for key in np.unique(groups[rows]):
            sub = rows[groups[rows] == key]
            weights[sub] = (*common, *obj.weights(at, str(key)))
    return weights


def check():
    from statseye_lab.blend import _Fit

    rng = np.random.default_rng(217)
    worst = 0.0
    for _ in range(100):
        x = rng.normal(size=(24, 2))
        y = x @ rng.normal(size=2) + rng.normal(size=24)
        fit = _Fit()
        for (a, b), v in zip(x, y, strict=True):
            fit.add(a, b, v)
        opt = fit.solve(0.02, (0.4, 0.5))

        def loss(w, x=x, y=y):
            return np.sum((y - x @ w) ** 2) + 0.02 * np.sum((np.array(w) - [0.4, 0.5]) ** 2)

        alt = minimize(
            loss,
            [0.3, 0.3],
            method="SLSQP",
            bounds=[(0, 1)] * 2,
            constraints=[dict(type="ineq", fun=lambda w: 1 - w.sum())],
            tol=1e-10,
        )
        worst = max(worst, abs(loss(opt) - alt.fun))
        require(min(opt) >= 0 and sum(opt) <= 1 and np.isfinite(alt.fun), "invalid weights")
    require(worst < 1e-6, "incorrect minimum")
    return float(worst)


def scores(q, test, p, w):
    mask = test & np.isfinite(q["future"][:, 0])
    dates, g = np.unique(q["date"][mask], return_inverse=True)
    week = monday(q["time"][mask])
    weights = np.random.default_rng(20261214).multinomial(
        len(dates), np.full(len(dates), 1 / len(dates)), size=10000
    )
    n = np.bincount(g)
    losses = {k: ((v[mask] - q["future"][mask, 0]) * 100) ** 2 for k, v in p.items()}
    result = dict(
        n=int(mask.sum()),
        missing=int(test.sum() - mask.sum()),
        weeks=len(np.unique(week)),
        weights=w[test, 2:].mean(0).tolist(),
        mse={k: float(v.mean()) for k, v in losses.items()},
    )
    for k in ("carry", "native"):
        delta = losses["group"] - losses[k]
        boot = weights @ np.bincount(g, weights=delta) / (weights @ n)
        result[k] = dict(
            delta=float(delta.mean()),
            bounds=np.quantile(boot, [0.025 / 16, 1 - 0.025 / 16]).tolist(),
            improved=sum(int(delta[week == t].mean() < 0) for t in np.unique(week)),
        )
    return result


def run(d, q, other, pin):
    native, test, _ = train(q, q)
    transfer, _, _ = train(other, q)
    base = q["base"]
    a, b = native["linked"], transfer["linked"]
    w = replay(q, test, a, b)
    late = replay(q, test, a, b, delay=48 * 3600)
    perturbed = replay(q, test, a, b, corrupt=True)
    earlier = test & (q["time"] <= instant_pivot())
    changed = int((np.max(abs(w - perturbed), axis=1) > 1e-9).sum())
    require(changed and np.array_equal(w[earlier], perturbed[earlier]), "weight leakage")

    def blend(pair):
        return base + pair[:, 0] * (a - base) + pair[:, 1] * (b - base)

    p = dict(
        carry=base,
        native=a,
        transfer=b,
        group=blend(w[:, 2:]),
        pooled=blend(w[:, :2]),
        delayed=blend(late[:, 2:]),
    )
    all_scores = scores(q, test, p, w)
    require(abs(all_scores["mse"]["transfer"] - pin["mse"]["linked"]) < 1e-12, "W42 drift")
    return dict(
        all=all_scores,
        tight=scores(q, test & (q["width"] <= 0.01000001), p, w),
        prior=int(earlier.sum()),
        changed=changed,
        execution=economic(d, q, dict(linked=p["group"])),
    )


def main():
    pin = json.loads((HERE / "transfer.json").read_text())
    result = dict(
        check=check(),
        reference=checksum(HERE / "transfer.json"),
        plan=checksum(HERE / "adapt.md"),
        results={},
        gate={},
    )
    data = {k: build(k == "props") for k in ("props", "game")}
    for key in data:
        result["results"][key] = {}
    for lag in (0, 1):
        q = {k: features(d, lag) for k, d in data.items()}
        for k, j in (("props", "game"), ("game", "props")):
            row = run(data[k], q[k], q[j], pin["results"][j + "_to_" + k][str(lag)]["all"])
            result["results"][k][str(lag)] = row
            print(k, lag, row["all"], row["tight"], flush=True)
    for k, rows in result["results"].items():
        result["gate"][k] = {
            subset: all(
                r[subset][ref]["bounds"][1] < 0
                and r[subset]["mse"]["delayed"] < r[subset]["mse"][ref]
                for r in rows.values()
                for ref in ("carry", "native")
            )
            for subset in ("all", "tight")
        }
    save("adapt", result)


if __name__ == "__main__":
    main()
