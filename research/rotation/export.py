"""Export a data-only, single-slate model. Validate equivalence before use."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.dynamic.later import extend
from research.dynamic.players import mean_forecasts
from research.dynamic.state import DAY, PRIOR, histories, latent, regime
from research.frontier.counts import STATS5, context, design, fit_threshold, get, predict_threshold
from research.next.joint import dependence
from research.next.joint import design as adjustment
from research.walkforward.clock import Ridge
from research.walkforward.longrun import sample
from research.walkforward.props import imply, panel, player_lags
from statseye.core import instant

from .forecast import HERE, ROOT, estimator, inputs
from .market import align

FREEZE = instant("2026-12-13T17:30:00Z").timestamp()
ARTIFACT = ROOT / "pilot.npz"


def tree_data(model):
    trees = []
    for group in model._predictors:
        nodes = group[0].nodes
        require(not nodes["is_categorical"].any(), "unsupported feature")
        trees.append(
            np.column_stack(
                [
                    nodes[k]
                    for k in ("feature_idx", "num_threshold", "left", "right", "value", "is_leaf")
                ]
            )
        )
    return np.vstack(trees), np.cumsum([0] + [len(v) for v in trees[:-1]])


def forest(x, arrays):
    require(np.isfinite(x).all(), "missing input")
    out = np.empty((len(x), 6))
    for j in range(6):
        nodes = arrays[f"tree{j}"]
        start = arrays[f"start{j}"]
        index = np.tile(start, (len(x), 1))
        examples = np.arange(len(x))[:, None]
        for _ in range(16):
            row = nodes[index]
            terminal = row[:, :, 5] > 0
            if terminal.all():
                break
            left = x[examples, row[:, :, 0].astype(int)] <= row[:, :, 1]
            target = np.where(left, row[:, :, 2], row[:, :, 3]).astype(int)
            index = np.where(terminal, index, target + start)
        require(terminal.all(), "tree depth")
        out[:, j] = arrays["intercept"][j] + row[:, :, 4].sum(axis=1)
    return out


def estimate(arrays, g, x, base, flags):
    direct = forest(inputs(dict(px=x, pg=g), base, flags), arrays)
    rates = (np.maximum(base[:, 1:], 0) + 5 * PRIOR) / (np.maximum(base[:, :1], 0) + 5)
    stage = np.column_stack((direct[:, 0], direct[:, :1] * rates))
    weights = arrays["weights"]
    mu = np.maximum(base + stage * weights[:, 0] + direct * weights[:, 1], 0)
    result = {}
    for j, s in enumerate(STATS5, 1):
        model = {k: arrays[s + "_" + k] for k in ("knots", "prior", "center", "scale", "coef")}
        result[s] = predict_threshold(model, mu[:, j], context(x, s))
    return mu, result


def linear(arrays, players, team, cut, x):
    require((cut >= FREEZE).all(), "prediction before model")
    ids = np.searchsorted(arrays["players"], players)
    known = (ids < len(arrays["players"])) & (
        arrays["players"][np.minimum(ids, len(arrays["players"]) - 1)] == players
    )
    ix = np.where(known, ids, 0)
    gap = cut - arrays["previous"][ix]
    lost = get(x, "other_minutes")
    flags = np.column_stack(
        (
            known & (team != arrays["club"][ix]),
            known & (gap >= 14 * DAY),
            known & (np.abs(lost - arrays["lost"][ix]) >= 25),
            np.abs(get(x, "min_3") - get(x, "min_10")) >= 5,
        )
    )
    role = get(x, "min_10")
    core = arrays["core"][ix].copy()
    core[~known] = np.r_[0, 9, np.log(75.0), PRIOR]
    minutes = np.where(known, core[:, 0], role)
    rate = core[:, 3:]
    state = np.column_stack(
        (
            minutes,
            core[:, 1:3],
            minutes - role,
            rate,
            rate * minutes[:, None],
            rate * role[:, None],
            minutes * lost,
            minutes**2,
        )
    )
    history = np.where((known & (gap <= 90 * DAY))[:, None], arrays["history"][ix], 0)
    z = np.column_stack((design(x), state, regime(x, state, flags), history))
    return z @ arrays["beta"] + arrays["bias"], flags


def team_state(d, means, ready):
    g = d["pg"]
    key = d["pids"]
    t = d["cut"][g]
    x, y = d["px"], d["py"]
    team = np.where(get(x, "home"), d["home"][g], d["away"][g])
    train = ready <= FREEZE
    keep = np.flatnonzero(train)
    unique, rev = np.unique(key[keep[::-1]], return_index=True)
    last = keep[::-1][rev]
    n = len(unique)
    require(np.all(t[train] < FREEZE) and (np.diff(t[train]) >= 0).all(), "bad freeze")
    future = np.full(n, np.inf)
    # One dummy decision per player flushes released state without a label.
    a = np.r_[key, unique]
    time = np.r_[t, np.full(n, FREEZE)]
    release = np.r_[ready, future]
    state, flags = latent(
        a,
        np.r_[team, team[last]],
        np.vstack((x, x[last])),
        time,
        release,
        np.vstack((y, np.zeros((n, 6)))),
        True,
    )
    error = y - means["opportunity"]
    hist = histories(
        a,
        time,
        np.r_[np.where(np.isfinite(error[:, 0]), ready, np.inf), future],
        np.vstack((error, np.zeros((n, 6)))),
    )
    z = np.column_stack(
        (
            design(x[train]),
            state[:-n][train],
            regime(x[train], state[:-n][train], flags[:-n][train]),
            hist[:-n][train],
        )
    )
    model = Ridge(z.shape[1], 6)
    model.add(z, y[train])
    model.predict(z[:1])
    beta, bias = model.coef
    return dict(
        players=unique,
        club=team[last],
        previous=t[last],
        lost=get(x, "other_minutes")[last],
        core=state[-n:][:, [0, 1, 2, 4, 5, 6, 7, 8]],
        history=hist[-n:],
        beta=beta,
        bias=bias,
    )


def prices():
    rows, d, idx, pmfs, cut, y = panel()
    sig = imply(rows, idx, pmfs, cut, y)
    ind = align(d)[0]["stack"]
    q, t = d["midpoint"], d["cut"]
    known = np.isfinite(d["y"])
    release = np.where(known, t + 45000, np.inf)
    require(np.max(release[known]) <= FREEZE, "price label overlap")
    key = np.char.add(np.char.add(d["pid"], ":"), d["stat"])
    keys = np.unique(key)
    extended = {
        k: np.r_[d[k], d[k][np.unique(key, return_index=True)[1]]]
        for k in ("pid", "stat", "y", "midpoint")
    }
    extended["cut"] = np.r_[t, np.full(len(keys), FREEZE)]
    lag = player_lags(extended, np.r_[release, np.full(len(keys), np.inf)])
    z = adjustment(q, ind, sig, d["news"], d["stat"])["revision"]
    x = np.column_stack((z, lag[: len(rows)]))[known]
    coef = np.linalg.solve(x.T @ x + 10 * np.eye(x.shape[1]), x.T @ (d["y"] - q)[known])
    return dict(
        market_coef=coef,
        keys=keys,
        lags=lag[len(rows) :],
        corr=dependence(pmfs, y, cut, 1797062400),
    )


def run():
    d = extend(sample())
    means, flags, release = mean_forecasts(d)
    g = d["pg"]
    year = d["year"][g]
    cut = d["cut"][g]
    x, y = d["px"], d["py"]
    validation = cut > FREEZE
    require(np.unique(g[validation]).size == 4, "wrong validation set")
    base = means["combined"]
    a = team_state(d, means, release)
    ix = np.flatnonzero(validation)
    team = np.where(get(x, "home"), d["home"][g], d["away"][g])
    approx, changes = linear(a, d["pids"][ix], team[ix], cut[ix], x[ix])
    error = float(np.max(np.abs(approx - base[ix])))
    require(error < 1e-7 and np.array_equal(changes, flags[ix]), f"linear export error {error}")
    train = (year >= 2018) & (year < 2027) & (release <= cut[year == 2027].min())
    test = (year == 2027) & (cut < FREEZE)
    fit = json.loads((HERE / "fit.json").read_text())
    require(checksum(ROOT / "means.npz") == fit["means"], "different rotation fit")
    a.update(weights=np.array(fit["fit"][-1]["weights"]), intercept=np.zeros(6))
    z = inputs(d, np.nan_to_num(base), flags)
    for j in range(6):
        model = estimator().fit(z[train], y[train, j] - base[train, j])
        a[f"tree{j}"], a[f"start{j}"] = tree_data(model)
        a["intercept"][j] = model._baseline_prediction.item()
    with np.load(ROOT / "means.npz") as f:
        stack = f["stack"]
    for j, s in enumerate(STATS5, 1):
        mapping = fit_threshold(stack[train[: len(stack)], j], y[train, j], context(x[train], s))
        a.update({s + "_" + k: v for k, v in mapping.items()})
    indices = np.flatnonzero(test)
    pred = []
    for games in np.array_split(np.unique(g[indices]), 25):
        batch = indices[np.isin(g[indices], games)]
        p, _ = estimate(a, g[batch], x[batch], base[batch], flags[batch])
        pred.append(p)
    stack_error = float(np.max(np.abs(np.vstack(pred) - stack[indices])))
    require(stack_error < 1e-7, f"boosted export error {stack_error}")
    a.update(prices())
    np.savez(ARTIFACT, **a)
    report = dict(
        pilot=checksum(HERE / "pilot.md"),
        artifact=checksum(ARTIFACT),
        freeze=FREEZE,
        players=len(a["players"]),
        calibration=int(train.sum()),
        validation=int(validation.sum()),
        linear_error=error,
        checked=len(indices),
        stack_error=stack_error,
    )
    (ROOT / "export.json").write_text(
        json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    print(report)


if __name__ == "__main__":
    run()
