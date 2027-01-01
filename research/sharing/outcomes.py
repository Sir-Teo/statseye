"""W258. Fit one signed shift per game on delayed settlement residuals."""

import numpy as np

from research.arena.data import require
from research.flow.archive import OFFSETS
from research.flow.features import mid, quotes, width
from statseye.sharing import SharedRidge
from statseye_lab.support import FeatureRange
from statseye_lab.survival import project_survival

from .walk import FREEZE

LEARNED = ("local", "pooled", "shared")
METHODS = ("projected", "continue", *LEARNED)


def panel(d, lead):
    require(lead in (30, 10), "unexpected lead")
    grid = 30 - lead - int(OFFSETS[0])
    # Slice before constructing the decision book. Execution paths stay separate.
    prices, _ = quotes(d["bars"][:, :, : grid + 1])
    usable = np.where(width(prices) <= 0.050000001, mid(prices), np.nan)
    q = usable[:, :, -1]
    game, j = np.nonzero(np.isfinite(q))
    groups, g = np.unique(game, return_inverse=True)
    indices = (game, j)
    count = np.bincount(g)
    q = q[indices]
    shape = 4 * q * (1 - q)
    paid = d["paid"][indices]
    require(np.isfinite(paid).all(), "missing final score")
    x = [np.ones(len(groups))]
    for h in (75 - lead, 15, 5):
        delta = q - usable[game, j, grid - h]
        x.append(np.bincount(g, weights=np.nan_to_num(delta)) / count)
    target = np.bincount(g, weights=shape * (paid - q)) / np.bincount(g, weights=shape**2)
    start = d["cut"][groups] + 1800
    return dict(
        x=np.column_stack(x),
        y=np.clip(target, -1, 1),
        time=start - lead * 60,
        start=start,
        i=game * d["level"].shape[1] + j,
        game=g,
        level=d["level"][indices],
        q=q,
        shape=shape,
        ask=prices[game, j, grid],
        paid=paid,
        grid=grid,
        groups=groups,
    )


def shifts(table, queries, hours):
    """Expand by exact issue time. With a separate query set use one fixed fit."""
    joint, pool = SharedRidge(4), SharedRidge(4)
    horizons = {s: np.minimum(a["time"], FREEZE) for s, a in queries.items()}
    if table is not queries:
        require(all((t == FREEZE).all() for t in horizons.values()), "unexpected later game")
    predicted = {
        s: {k: np.full(len(a["time"]), np.nan) for k in LEARNED} for s, a in queries.items()
    }
    boundary = -1
    support = {}
    for t in np.unique(np.concatenate(list(horizons.values()))):
        changed = False
        for s, a in table.items():
            ready = a["start"] + hours * 3600
            use = (ready <= t) & (ready > boundary)
            if not use.any():
                continue
            changed = True
            x = a["x"][use]
            y = a["y"][use]
            x, y = np.vstack([x, -x]), np.r_[y, -y]
            joint.update(s, x, y)
            pool.update("pool", x, y)
            extra = FeatureRange.fit(x)
            support[s] = extra if s not in support else support[s].merge(extra)
        boundary = t
        if len(joint.counts) < len(table):
            continue
        if changed:
            models = dict(
                local=joint.freeze(penalty=1000, coupling=0),
                shared=joint.freeze(penalty=1000, coupling=3000),
            )
            pooled = pool.freeze(penalty=1000, coupling=0)["pool"]
        for s, a in queries.items():
            use = horizons[s] == t
            if not use.any():
                continue
            x = a["x"][use]
            predicted[s]["pooled"][use] = pooled.predict(x)
            predicted[s]["local"][use] = models["local"][s].predict(x)
            predicted[s]["shared"][use] = models["shared"][s].predict(support[s].transform(x))
    return predicted


def forecast(a, shift, use):
    q = a["q"]
    row = use[a["game"]]
    out = {"midpoint": np.where(row, q, np.nan)}
    candidates = dict(shift, projected=np.zeros(len(use)), **{"continue": 0.25 * a["x"][:, 1]})
    boundaries = np.r_[0, np.cumsum(np.bincount(a["game"]))]
    for k, v in candidates.items():
        p = q + a["shape"] * np.clip(v[a["game"]], -0.08, 0.08)
        result = np.full(len(p), np.nan)
        for i in np.flatnonzero(use):
            ix = slice(boundaries[i], boundaries[i + 1])
            result[ix] = project_survival(a["level"][ix], p[ix])
        require(np.array_equal(np.isfinite(result), row), "missing forecast")
        out[k] = result
    return out
