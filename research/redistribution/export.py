"""Frozen W11 projection using one weekly ridge and annual count maps."""

import numpy as np

from research.arena.data import checksum, require
from research.frontier.counts import STATS5, context, fit_threshold, predict_threshold
from research.walkforward.clock import Ridge, monday
from statseye.core import instant

from .features import HERE, ROOT, TARGETS, save
from .fit import LIMITS
from .score import combine, load

FREEZE = instant("2026-12-14T00:00:00Z").timestamp()
FILE = ROOT / "pilot.npz"


def fit(z, y, base, m):
    model = Ridge(z.shape[1], len(TARGETS), lam=2000)
    model.add(z[m], y[m] - base[m])
    model.predict(z[:1])
    return model.coef


def project(a, base, z):
    v = np.clip(z @ a["beta"] + a["bias"], -LIMITS, LIMITS)
    result = np.maximum(base + v, 0.0)
    result[:, -1] = np.minimum(1.0, result[:, -1])
    return result


def distributions(a, x, mu):
    out = {}
    for j, name in enumerate(STATS5, 1):
        model = {k: a[name + "_" + k] for k in ("knots", "prior", "center", "scale", "coef")}
        out[name] = predict_threshold(model, mu[:, j], context(x, name))
    return out


def run():
    d, means = load()
    use = (d["ready"] <= FREEZE) & (d["y"][:, 0] > 0)
    require(d["ready"].max() <= FREEZE, "future box")
    with np.load(ROOT / "panel.npz") as f:
        z = np.column_stack([f[k] for k in ("individual", "team", "pairs")])
    # Compare each weekly export on the partial season to the stored walk-forward run.
    periods = monday(d["cut"])
    checked = 0
    for week in np.unique(periods[d["year"] == 2027]):
        train = use & (d["ready"] <= week)
        test = periods == week
        beta, bias = fit(z, d["y"], means["W4"], train)
        pred = project(dict(beta=beta, bias=bias), means["W4"][test], z[test])
        require(np.allclose(pred, means["pairs"][test], rtol=0, atol=1e-8), "weekly drift")
        checked += int(test.sum())
    beta, bias = fit(z, d["y"], means["W4"], use)
    saved = dict(beta=beta, bias=bias)
    a, idx, forecasts = combine(d, {k: means[k] for k in ("W4", "pairs")})
    g = a["pg"]
    year = a["year"][g]
    start = a["cut"][g[year == 2027]].min()
    tr = (year >= 2018) & (year < 2027) & (a["ready"][g] < start) & (a["py"][:, 0] > 0)
    for j, name in enumerate(STATS5, 1):
        model = fit_threshold(forecasts["pairs"][tr, j], a["py"][tr, j], context(a["px"][tr], name))
        saved.update({name + "_" + k: v for k, v in model.items()})
    np.savez(FILE, **saved)
    test = (d["year"] == 2027) & (d["y"][:, 0] > 0)
    from research.arena.players import rps

    pmf = distributions(saved, a["px"][idx[test]], means["pairs"][test])
    with np.load(ROOT / "rps.npz") as f:
        reference = f["pairs"][test]
    scores = np.column_stack([rps(pmf[k], d["y"][test, j]) for j, k in enumerate(STATS5, 1)])
    require(np.allclose(reference, scores, atol=1e-10, rtol=0), "distribution drift")
    info = dict(
        artifact=checksum(FILE),
        fit=checksum(HERE / "fit.json"),
        pilot=checksum(HERE / "pilot.md"),
        through=int(FREEZE),
        latest=int(d["ready"][use].max()),
        train=int(use.sum()),
        forecasts_checked=checked,
        distributions_checked=int(scores.size),
    )
    save("export", info)
    print(info)


if __name__ == "__main__":
    run()
