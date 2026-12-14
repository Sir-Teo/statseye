"""As-of quotes and rolling forecast corrections at an injury report."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.flow.features import mid, width
from research.walkforward.clock import Ridge, blocks, monday

from .archive import TIMES
from .select import HERE, ROOT

PRIMARY = "half"


def load():
    for name, file, key in (("projection", "projections", "file"), ("archive", "bars", "bars")):
        require(
            json.loads((HERE / (name + ".json")).read_text())[key]
            == checksum(ROOT / (file + ".npz")),
            "input drift",
        )
    d = dict(np.load(ROOT / "projections.npz"))
    bars = dict(np.load(ROOT / "bars.npz"))
    require(
        np.array_equal(d["ticker"], bars["ticker"]) and np.all(np.diff(d["ts"]) >= 0),
        "quote identity",
    )
    require(np.all((d["paid"] >= 0) & (d["paid"] <= 1)), "settlement coverage")
    prices, age = carry(bars["prices"], bars["seen"])
    d.update(asks=prices, age=age, mid=mid(prices), width=width(prices), bars=bars["prices"])
    return d


def carry(prices, seen):
    grid = np.arange(len(TIMES))
    ix = np.maximum.accumulate(np.where(seen, grid, -1), axis=1)
    old = np.take_along_axis(prices, np.maximum(ix, 0)[..., None], axis=1)
    age = grid - ix
    ok = (ix >= 0) & (age <= 2) & np.isfinite(old).all(axis=-1)
    return np.where(ok[..., None], old, np.nan), np.where(ok, age, np.nan)


def pos(minute):
    require(TIMES[0] <= minute <= TIMES[-1], "outside window")
    return int(minute - TIMES[0])


def eligible(d, minute=0, width_limit=0.05):
    return d["width"][:, pos(minute)] <= width_limit + 1e-10


def first(ticker, ts, mask):
    ix = np.flatnonzero(mask)
    ix = ix[np.argsort(ts[ix], kind="stable")]
    _, indices = np.unique(ticker[ix], return_index=True)
    keep = np.zeros(len(mask), bool)
    keep[ix[indices]] = True
    return keep


def adjust(q, shift):
    return np.clip(q + np.clip(shift, -0.08, 0.08), 0.001, 0.999)


def fixed(d, q):
    diff = d["new"] - d["old"]
    return dict(
        midpoint=q,
        half=adjust(q, 0.5 * diff),
        full=adjust(q, diff),
        blend=adjust(q, 0.1 * (d["new"] - q)),
    )


def memory(d, selected, q, decision):
    """Player-stat histories are shared across teams. Only settled past basketball labels update them."""
    output = np.zeros(len(q))
    ready = np.where(selected & np.isfinite(d["y"]), d["ready"], np.inf)
    keys = list(zip(d["pid"], d["stat"], strict=True))
    state = {}
    for _, ix, added in blocks(decision, ready, weekly=True):
        for i in added:
            k = keys[i]
            state[k] = 0.75 * state.get(k, 0.0) + 0.25 * (d["y"][i] - q[i])
        for i in ix:
            output[i] = state.get(keys[i], 0.0)
    return output


def expanding(d, x, target, selected, decision, q):
    model = Ridge(x.shape[1], 1, lam=500)
    games = set()
    pred = np.full(len(q), np.nan)
    release = np.where(selected & np.isfinite(target), d["ready"], np.inf)
    for t, ix, added in blocks(decision, release, weekly=True):
        if len(added):
            require(np.max(release[added]) <= monday(t), "unreleased feedback")
            games.update(d["event"][added])
            model.add(x[added], (target[added] - q[added])[:, None])
        use = ix[selected[ix]]
        if len(use) and model.n >= 50 and len(games) >= 10:
            require(games.isdisjoint(d["event"][use]), "same-game training")
            pred[use] = adjust(q[use], model.predict(x[use])[:, 0])
    return pred


def fit(d, universe, delay):
    j = pos(delay)
    q = d["mid"][:, j]
    decision = d["ts"] + delay * 60
    use = first(d["ticker"], decision, universe & eligible(d, delay))
    lag = memory(d, use, q, decision)
    earlier = d["mid"][:, [pos(-10), pos(-5), pos(-1)]]
    shift = d["new"] - d["old"]
    baseline = np.column_stack(
        (
            q - 0.5,
            d["age"][:, j],
            d["width"][:, j],
            d["lead"],
            d["old"] - q,
            lag,
            np.nan_to_num(q[:, None] - earlier),
            ~np.isfinite(earlier),
        )
    )
    updated = np.column_stack((baseline, d["delta"], shift, shift * (d["lead"] <= 30)))
    future = np.where(eligible(d, 10), d["mid"][:, pos(10)], np.nan)
    online = dict(
        prior=expanding(d, baseline, d["y"], use, decision, q),
        revised=expanding(d, updated, d["y"], use, decision, q),
        mark=expanding(d, updated, future, use, decision, q),
    )
    coverage = use & np.isfinite(np.column_stack(list(online.values()))).all(1)
    return use, fixed(d, q), coverage, online
