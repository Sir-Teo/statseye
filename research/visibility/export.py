"""Export numerical state only. Verify historical parity before prospective use."""

import json

import numpy as np
from scipy.special import expit

from research.arena.data import checksum, require
from research.arena.followup import portable
from research.arena.players import boost
from research.arena.rotation import raw
from research.dispersion import forecasts as dist
from research.dispersion import risk
from research.dispersion.calibration import Update, apply, moments
from research.dynamic.state import histories
from research.frontier.counts import STATS5
from research.next.joint import design, predict
from research.redistribution.export import FREEZE
from research.rotation.pilot import load as baseline
from research.walkforward.clock import monday
from research.walkforward.props import imply, panel, player_lags

from .archive import HERE, ROOT, save

FILE = ROOT / "model.npz"
MODES = ("W12", "risk", "full")


def seed(d, values, ids):
    n = len(ids)
    t = d["cut"]
    ready = d["ready"]
    require(ready.max() <= FREEZE and t.max() < FREEZE, "unreleased seed")
    key = np.r_[d["pid"], ids]
    release = np.where(d["y"][:, 0] > 0, ready, np.inf)
    a = histories(
        key,
        np.r_[t, np.full(n, FREEZE)],
        np.r_[release, np.full(n, np.inf)],
        np.vstack((values, np.zeros((n, values.shape[1])))),
        alpha=risk.ALPHA,
    )
    return a[-n:]


def estimate(trees, x):
    raw_values = np.array([[raw(tr, z) for tr in trees] for z in x])
    raw_values[:, 0] = np.maximum(raw_values[:, 0], 0)
    raw_values[:, 1:] = expit(raw_values[:, 1:])
    return raw_values


def trees():
    d, *_ = risk.panel()
    x = risk.features(d)
    y = risk.target(d)
    tr = (d["year"] < 2027) & (d["y"][:, 0] > 0)
    te = d["year"] == 2027
    require(d["ready"][tr].max() < d["cut"][te].min(), "overlap")
    models = [portable(boost(j > 0).fit(x[tr], y[tr, j])) for j in range(3)]
    with np.load(risk.ROOT / "risk.npz") as f:
        p = estimate(models, x[te])
        require(np.allclose(p, f["risk"][te], atol=1e-10, rtol=0), "tree parity")
    save("trees", models)
    ids = np.unique(d["pid"])
    return dict(ids=ids, minutes=seed(d, risk.errors(d), ids))


def fit_price(d, signal, sports, lag):
    q = d["midpoint"]
    x = np.column_stack((design(q, sports, signal, d["news"], d["stat"])["revision"], lag))
    y = d["y"] - q
    known = np.isfinite(y)
    z = x[known]
    return np.linalg.solve(z.T @ z + 10 * np.eye(x.shape[1]), z.T @ y[known])


def prices():
    arrays, version = baseline()
    rows, d, idx, pmfs, cut, y = panel()
    signal = imply(rows, idx, pmfs, cut, y)
    t = d["cut"]
    ready = np.where(np.isfinite(d["y"]), t + 45000, np.inf)
    require(np.max(ready[np.isfinite(ready)]) <= FREEZE, "price leak")
    lag = player_lags(d, ready)
    ref = json.loads((risk.HERE / "market.json").read_text())
    require(checksum(risk.ROOT / "prices.npz") == ref["prices"], "price drift")
    result = {}
    with np.load(risk.ROOT / "prices.npz") as f:
        require(np.array_equal(f["ticker"], d["ticker"]), "quote mismatch")
        for key in MODES:
            sport = f["sports_" + key]
            result["price_" + key] = fit_price(d, signal, sport, lag)
            # Sample the first and last forecast cutoffs for each evaluation week.
            ok = np.isfinite(f[key])
            for w in np.unique(monday(t[ok])):
                dates = t[ok & (monday(t) == w)]
                for ts in (dates.min(), dates.max()):
                    point = t == ts
                    fit = fit_price(
                        dict(d, y=np.where(ready <= ts, d["y"], np.nan)), signal, sport, lag
                    )
                    z = design(
                        d["midpoint"][point],
                        sport[point],
                        signal[point],
                        d["news"][point],
                        d["stat"][point],
                    )["revision"]
                    expected = predict(np.column_stack((z, lag[point])), d["midpoint"][point], fit)
                    require(
                        np.allclose(expected, f[key][point], rtol=0, atol=1e-10),
                        "price replay drift",
                    )
    from research.rotation.market import align

    require(
        np.allclose(
            fit_price(d, signal, align(d)[0]["stack"], lag),
            arrays["market_coef"],
            rtol=0,
            atol=1e-10,
        ),
        "W4 price drift",
    )
    return result, version


def run():
    saved = trees()
    d, a, ix, base, r = dist.load()
    mask = d["y"][:, 0] > 0
    require(d["ready"].max() <= FREEZE, "unreleased calibration")
    test = d["year"] == 2027
    weeks = monday(d["cut"])
    checks = 0
    for j, s in enumerate(STATS5, 1):
        pmf = dist.original(d, a, ix, base, j, s)
        x, specs = dist.design(d, r, j, s, pmf)
        saved["mem_" + s] = seed(d, dist.errors(d, j, pmf), saved["ids"])
        f = dist.cumulative(pmf)
        g, h = moments(f, d["y"][:, j])
        fit = Update(x.shape[1])
        used = np.zeros(len(x), bool)
        with np.load(risk.ROOT / (s + ".npz")) as ref:
            expected = {k: ref[k] for k in MODES}
        for w in [*np.unique(weeks[test]), FREEZE]:
            add = mask & ~used & (d["ready"] <= w)
            fit.add(x[add], g[add], h[add])
            used |= add
            for k in MODES[1:]:
                z, axes = specs[k]
                beta = fit.fit(z, axes)
                if w == FREEZE:
                    saved[k + "_" + s] = beta
                    continue
                te = test & (weeks == w)
                new = apply(f[te], x[te][:, z] @ beta)
                require(
                    np.allclose(new, expected[k][weeks[test] == w], rtol=0, atol=1e-10),
                    "distribution drift",
                )
                checks += len(new)
        require(np.array_equal(used, mask), "history mismatch")
        print(s, checks, flush=True)
    coeff, w4 = prices()
    np.savez(FILE, **saved, **coeff)
    info = dict(
        freeze=int(FREEZE),
        trees=checksum(ROOT / "trees.json"),
        artifact=checksum(FILE),
        W4=w4,
        pilot=checksum(HERE / "pilot.md"),
        checks=checks,
        candidates=int(test.sum()),
        fit=int(mask.sum()),
        reference=checksum(risk.HERE / "forecasts.json"),
    )
    save("export", info)
    print(info)


if __name__ == "__main__":
    run()
