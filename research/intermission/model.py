"""W340–342. Learn conditional remainder distributions, including zero returns."""

import json

import numpy as np
from sklearn.ensemble import ExtraTreesRegressor

from research.arena.data import checksum, require
from research.calibration.props import CACHE, STATS, inputs, mass
from research.combinations.source import write
from research.walkforward.clock import monday
from statseye.remainder import partial_count, replay_remainder

from .archive import HERE, ROOT
from .plays import load

METHOD = "34da16b8921fa89fdea35445f1530423a511c91687ef60e87e4406bb60de8591"
LEARNED = ("history", "minutes", "role")
MODELS = ("prior", "half", "bayes", *LEARNED, "delay")


def designs(d, k, prior):
    grid = np.arange(prior.shape[1])
    mu = prior @ grid
    sd = np.sqrt(np.maximum(prior @ (grid**2) - mu**2, 0))
    history = np.column_stack((mu, sd, d["prior_minutes"], d[k]))
    minutes = np.column_stack(
        (
            history,
            d["minutes"],
            d["q1"],
            d["q2"],
            d["minutes"] - 0.5 * d["prior_minutes"],
            d["first"],
            d["second"],
            d["finish"],
            d["broken"],
            d["lead"],
            abs(d["lead"]),
            d["total"],
            d["foul"],
            d["recent"],
        )
    )
    attempts = d["fga"] + 0.44 * d["fta"]
    role = np.column_stack(
        (
            minutes,
            attempts,
            d["fga"],
            d["fta"],
            d["three"],
            attempts / (2 + d["minutes"]),
            d["pts"],
            d["reb"],
            d["ast"],
            d["fg3m"],
            d[k] - 0.5 * mu,
        )
    )
    return dict(history=history, minutes=minutes, role=role)


def partition(x, counts, truth, warm):
    model = ExtraTreesRegressor(
        n_estimators=48, min_samples_leaf=80, max_features=0.7, n_jobs=1, random_state=338
    )
    model.fit(x[warm], truth[warm] - counts[warm])
    return model


def learn(x, counts, truth, warm):
    return partition(x, counts, truth, warm).apply(x)


def estimate(leaves, count, y, week, ready, test, prior):
    result = replay_remainder(
        leaves,
        count,
        y,
        size=prior.shape[1],
        decision=week,
        released=ready,
        evaluate=test,
        fallback=prior,
    )
    return 0.9 * result + 0.1 * prior


def run():
    require(checksum(HERE / "method.md") == METHOD, "model changed")
    d = load()
    test = d["year"] == 2027
    warm = d["year"] == 2026
    write(ROOT / "model.json", fit(d, warm, test, ROOT))


def fit(d, warm, test, folder):
    """Fit fixed partitions and update released distributions on a specified calendar."""
    require(checksum(HERE / "method.md") == METHOD, "model changed")
    require(warm.any() and test.any() and not (warm & test).any(), "invalid fit split")
    control, pin = inputs()
    for k in control:
        np.testing.assert_array_equal(d[k], control[k][d["index"]])
    ready = d["ready"]
    week = monday(d["at"])
    require(
        ready[warm].max() + 172800 <= week[test].min() and (ready > d["at"]).all(),
        "training release",
    )
    pivot = int(np.median(d["at"][test]))
    early = d["at"][test] <= pivot
    pending = ready > pivot
    require((pending & (d["at"] <= pivot)).any(), "no pending audit")
    audit = {}
    for j, k in enumerate(STATS, 1):
        p = mass(CACHE, pin, k)[d["index"]]
        seen = d[k]
        y = d["y"][:, j].astype(int)
        np.testing.assert_array_equal(y, d["y"][:, j])
        pred = dict(
            prior=p[test],
            half=partial_count(p[test], seen[test], 0.5),
            bayes=partial_count(p[test], seen[test], 0.5, condition=True),
        )
        x = designs(d, k, p)
        for key in LEARNED:
            leaves = learn(x[key], seen, y, warm)
            pred[key] = estimate(leaves, seen, y, week, ready, test, pred["half"])
            if key == "role":
                pred["delay"] = estimate(leaves, seen, y, week, ready + 172800, test, pred["half"])
                other = np.where(pending, (y + 5) % p.shape[1], y)
                # The warm-up fit sees identical inputs, independently verify its labels.
                np.testing.assert_array_equal(y[warm], other[warm])
                z = estimate(leaves, seen, other, week, ready, test, pred["half"])
                np.testing.assert_array_equal(z[early], pred["role"][early])
                require((z[~early] != pred["role"][~early]).any(), "inert label test")
        for key, v in pred.items():
            if key != "prior":
                v = (0.999 * v + 0.001 * pred["prior"]) * (1 - 1e-6) + 1e-6 / p.shape[1]
                pred[key] = v
            require(np.isfinite(v).all() and (v > 0).all(), "zero or missing forecast")
            np.testing.assert_allclose(v.sum(1), 1, atol=1e-12, rtol=0)
        path = folder / (k + ".npz")
        np.savez(path, **pred, index=d["index"][test])
        audit[k] = checksum(path)
        print(k, len(y[test]), flush=True)
    by_week = {
        str(int(t)): dict(
            n=int((ready <= t).sum()),
            last=int(ready[ready <= t].max()),
            delayed=int((ready + 172800 <= t).sum()),
        )
        for t in np.unique(week[test])
    }
    return dict(
        method=METHOD,
        plays=checksum(HERE / "plays.json"),
        models=audit,
        fits=by_week,
        audit=dict(pivot=pivot, early=int(early.sum()), pending=int((pending[test] & early).sum())),
    )


def forecasts(d, stat, *, folder=ROOT, reference=HERE):
    ref = json.loads((reference / "model.json").read_text())
    path = folder / (stat + ".npz")
    require(
        checksum(path) == ref["models"][stat]
        and ref["plays"] == checksum(HERE / "plays.json")
        and ref["method"] == METHOD,
        "model mismatch",
    )
    with np.load(path) as f:
        np.testing.assert_array_equal(f["index"], d["index"])
        return {k: f[k] for k in MODELS}


if __name__ == "__main__":
    run()
