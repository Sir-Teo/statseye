"""Predict minutes forecast risk from earlier years and released surprises."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.arena.players import boost
from research.dynamic.state import histories
from research.frontier.counts import get
from research.redistribution.score import combine, comparison
from research.stints.score import load
from research.stints.source import HERE as W12

HERE = Path(__file__).parent
ROOT = Path(".data/dispersion")
EXTRA = 2 * 86400
ALPHA = (0.20, 0.04)
TARGETS = ("absolute", "short", "long")


def save(name, data):
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / (name + ".json")).write_text(
        json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )


def panel():
    d, means, w4, p = load()
    a, ix, forecasts = combine(d, dict(W4=w4, slots=means["slots"]))
    require(np.all(np.diff(d["year"]) >= 0), "nonchronological seasons")
    d["mu"] = means["slots"]
    d["x"] = a["px"][ix]
    d["chance"] = np.where(d["year"] == 2023, d["role"][:, 0], p["conditional"])
    require(
        np.array_equal(d["y"][:, :6], a["py"][ix, :6]) and np.all(d["ready"] == d["cut"] + 45000),
        "label drift",
    )
    return d, a, ix, forecasts["slots"]


def target(d):
    e = d["y"][:, 0] - d["mu"][:, 0]
    return np.column_stack((np.abs(e), e <= -8, e >= 8))


def memory(d, values, lag=0):
    ready = np.where(d["y"][:, 0] > 0, d["ready"] + lag, np.inf)
    return histories(d["pid"], d["cut"], ready, values, alpha=ALPHA)


def features(d, lag=0):
    return inputs(d, memory(d, errors(d), lag))


def errors(d):
    e = d["y"][:, 0] - d["mu"][:, 0]
    return np.column_stack((e, target(d), np.ones(len(e))))


def inputs(d, mem):
    mu, x, p = d["mu"], d["x"], d["chance"]
    fields = (
        "role_min",
        "role_sd",
        "recent_min",
        "previous_min",
        "min_3",
        "min_10",
        "min_30",
        "fraction",
        "gap",
        "other_minutes",
        "other_max",
        "other_points",
        "career_window",
        "rest",
        "home",
        "questionable",
        "probable",
        "available",
        "doubtful",
    )
    return np.column_stack(
        (mu, d["play"], p, p * (1 - p), d["role"], d["stint"], mem, *[get(x, k) for k in fields])
    )


def train(d, z):
    truth = target(d)
    out = {k: np.zeros_like(truth) for k in ("minutes", "risk", "delayed")}
    log = {}
    for year in (2024, 2025, 2026, 2027):
        use = (d["year"] < year) & (d["y"][:, 0] > 0)
        te = d["year"] == year
        last = d["ready"][use].max()
        start = d["cut"][te].min()
        require(last + EXTRA < start, "annual overlap")
        log[year] = dict(n=int(use.sum()), latest=int(last), first=int(start))
        for j in range(3):
            for name, x in (("minutes", d["mu"][:, :1]), ("risk", z[0])):
                model = boost(j > 0).fit(x[use], truth[use, j])

                def predict(test, model=model, j=j):
                    return (
                        model.predict_proba(test)[:, 1] if j else np.maximum(model.predict(test), 0)
                    )

                out[name][te, j] = predict(x[te])
                if name == "risk":
                    out["delayed"][te, j] = predict(z[1][te])
        print(year, log[year], flush=True)
    return out, log


def run():
    d, *_ = panel()
    result, log = train(d, [features(d), features(d, EXTRA)])
    values = target(d)
    output = {}
    main = np.isin(d["year"], [2025, 2026])
    for key, mask in dict(
        primary=main,
        prior=d["year"] == 2025,
        later=d["year"] == 2026,
        partial=d["year"] == 2027,
        news=main & d["changed"],
        high=main & (result["risk"][:, 0] >= 5.5),
    ).items():
        use = mask & (d["y"][:, 0] > 0)
        detail = dict(
            n=int(use.sum()),
            observed=values[use].mean(0).tolist(),
            forecast=result["risk"][use].mean(0).tolist(),
        )
        for j, name in enumerate(TARGETS):
            loss = {k: (pred[:, j] - values[:, j]) ** 2 for k, pred in result.items()}
            detail[name] = dict(
                scores={k: a[use].mean() for k, a in loss.items()},
                tests=comparison(d, loss, use, "minutes", True),
            )
        output[key] = detail
    np.savez(ROOT / "risk.npz", **result)
    save(
        "risk",
        dict(
            years=log,
            results=output,
            plan=checksum(HERE / "plan.md"),
            design=checksum(HERE / "design.md"),
            baseline=checksum(W12 / "scores.json"),
            file=checksum(ROOT / "risk.npz"),
        ),
    )
    print(output["primary"])


if __name__ == "__main__":
    run()
