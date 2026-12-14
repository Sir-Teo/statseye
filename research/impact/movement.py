"""Can forecasts derived from rotations anticipate the next 25 minutes of prices?"""

import json

import numpy as np
from scipy.special import ndtr

from research.arena.data import checksum, require
from research.arena.metrics import intervals
from research.edge.execution import fee, intents
from research.stints.score import load
from research.tight.analysis import fresh_cent
from research.walkforward.clock import blocks

from .data import HERE, P6, ROOT, W6, save


def infer(cut, ready, q, later, x, minimum=100):
    gram = 0.1 * np.eye(x.shape[1])
    rhs = np.zeros(x.shape[1])
    n = 0
    out = q.copy()
    require(np.isfinite(x).all() and np.isfinite(q).all(), "missing predictors")
    for _, rows, added in blocks(cut, np.where(np.isfinite(later), ready, np.inf)):
        if len(added):
            z = x[added]
            gram += z.T @ z
            rhs += z.T @ (later[added] - q[added])
            n += len(added)
        if n >= minimum:
            shift = np.clip(x[rows] @ np.linalg.solve(gram, rhs), -0.08, 0.08)
            out[rows] = np.clip(q[rows] + shift, 0.01, 0.99)
    return out


def mark(d, p, mask):
    q, width, _ = d["lead"][:, 2].T
    later = d["lead"][:, 3, 0]
    asks = np.column_stack((q, 1 - q)) + width[:, None] / 2
    side = (p < q).astype(int)
    hurdle = intents(p, asks, mask)[0]
    i = np.flatnonzero(mask & (np.abs(p - q) > 1e-9))
    s = side[i]
    out = dict(signals=int(hurdle.sum()), directions=len(i), delays={})
    for j in (1, 3, 5):
        price = d["prices"][i, j - 1, s]
        possible = (price > 0) & (price < 1) & (price <= asks[i, s] + 1e-9)
        value = np.where(s, 1 - later[i], later[i])
        scored = possible & np.isfinite(value)
        delta = (value - price - fee(price))[scored]
        out["delays"][str(j)] = dict(
            matches=int(possible.sum()),
            scored=len(delta),
            mean=delta.mean() if len(delta) else None,
        )
    return out


def score(d, p, mask):
    later = d["lead"][:, 3, 0]
    use = mask & np.isfinite(later)
    q = d["lead"][:, 2, 0]
    move = later - q
    table = {}
    errors = {}
    for name, v in p.items():
        errors[name] = (v[use] - later[use]) ** 2
        active = use & (np.abs(move) > 1e-9) & (np.abs(v - q) > 1e-9)
        table[name] = dict(
            mse=errors[name].mean(),
            directions=int(active.sum()),
            accuracy=np.mean((v[active] - q[active]) * move[active] > 0) if active.any() else None,
        )
    paired = intervals(d["year"][use], d["cut"][use], errors.pop("carry"), errors)
    return dict(
        panel=int(mask.sum()),
        observed=int(use.sum()),
        scores=table,
        paired=paired,
        mark=mark(d, p["full"], mask),
    )


def panel():
    pin = json.loads((HERE / "results.json").read_text())["predictions"]
    quotes = json.loads((W6 / "archive.json").read_text())["quotes"]
    require(
        checksum(ROOT / "forecasts.npz") == pin and checksum(P6 / "quotes.npz") == quotes,
        "input drift",
    )
    a = dict(np.load(ROOT / "forecasts.npz"))
    raw = dict(np.load(P6 / "quotes.npz"))
    eligible = np.isfinite(raw["lead"][:, 2, 0])
    d = {k: v[eligible] for k, v in raw.items()}
    with np.load(ROOT / "market.npz") as f:
        require(
            checksum(ROOT / "market.npz")
            == json.loads((HERE / "market.json").read_text())["predictions"],
            "market drift",
        )
        use = np.isin(d["event"], f["event"])
        require(
            np.array_equal(d["event"][use], f["event"]) and np.array_equal(d["cut"][use], f["cut"]),
            "market mismatch",
        )
    mapping = {k: i for i, k in enumerate(a["event"])}
    ix = np.array([mapping[k] for k in d["event"]])
    require(np.array_equal(a["cut"][ix], d["cut"]), "wrong cutoff")
    profile, *_ = load()
    news = np.isin(d["event"], profile["event"][profile["changed"]])
    full = ndtr(a["full"][ix] / 13)
    change = full - ndtr(a["lagged"][ix] / 13)
    return d, use, news, full, change, pin, quotes


def run():
    d, use, news, full, change, pin, quotes = panel()
    q, width, age = d["lead"][:, 2].T
    later = d["lead"][:, 3, 0]
    recent = np.nan_to_num(q[:, None] - d["lead"][:, :2, 0])
    design = dict(
        recent=recent,
        gap=np.column_stack((recent, full - q)),
        full=np.column_stack((recent, full - q, change, change * news)),
        rotation=change[:, None],
    )
    p = dict(carry=q)
    for name, x in design.items():
        p[name] = infer(d["cut"], d["cut"] + 45000, q, later, x)
    tight = use & fresh_cent(width, age)
    masks = dict(all=use, tight=tight, news=tight & news, partial=use & (d["year"] == 2027))
    reports = {k: score(d, p, m) for k, m in masks.items()}
    save(
        "movement",
        dict(plan=checksum(HERE / "movement.md"), quotes=quotes, predictions=pin, reports=reports),
    )
    for k, r in reports.items():
        print(
            k,
            r["observed"],
            {n: round(s["mse"] * 1e6, 3) for n, s in r["scores"].items()},
            r["mark"],
        )


if __name__ == "__main__":
    run()
