"""W57–58. Extract matchup uncertainty while preserving the winner probability."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.flow.features import mid, quotes, width
from research.margins.market import DECISION, archive, execution, orders
from research.margins.model import compare

from .replay import HERE, ROOT, density, save, score


def invert(law, w, scale):
    """Vectorized monotone inversion of the tilted discrete margin law."""
    require(np.all((w > 0) & (w < 1)), "invalid winner")
    lo, hi = np.full(len(w), -float(law.bound)), np.full(len(w), float(law.bound))
    for _ in range(46):
        m = (lo + hi) / 2
        p = density(law, m, scale)
        smaller = p[:, law.bound + 1 :].sum(1) < w
        lo, hi = np.where(smaller, m, lo), np.where(smaller, hi, m)
    np.testing.assert_allclose(p[:, law.bound + 1 :].sum(1), w, atol=1e-11, rtol=0)
    return p


def over(p, level):
    idx = p.shape[1] // 2 + 1 + np.floor(level).astype(int)
    require(((idx > 0) & (idx < p.shape[1])).all(), "invalid threshold")
    return np.take_along_axis(np.cumsum(p[:, ::-1], 1)[:, ::-1], idx, axis=1)


def books(d, delay):
    last = DECISION + 1 - delay
    spread, age = quotes(d["spread"][:, :, :last])
    winner, _ = quotes(d["winner"][:, :, :last])
    w = mid(winner[:, :, -1]).mean(1)
    price = spread[:, :, -1]
    valid = np.isfinite(price).all(-1)
    require(
        np.all(width(price)[valid] >= -1e-9) and ((price[valid] > 0) & (price[valid] < 1)).all(),
        "invalid price",
    )
    return w, price, age[:, :, -1]


def infer(law, w, price, level, age):
    current = mid(price)
    valid = np.isfinite(current)
    weights = np.where(valid, 1 / ((1 + age) * np.maximum(1, 100 * width(price)) ** 2), 0.0)
    levels = np.arange(9.0, 19.01, 0.25)
    distances = []
    for scale in levels:
        p = invert(law, w, scale)
        delta = over(p, level) - np.nan_to_num(current)
        distances.append(np.sum(weights * delta**2, axis=1))
    return np.where(valid.sum(1) >= 3, levels[np.argmin(distances, axis=0)], law.scale)


def grade_books(values, y, ref, mask, days, endpoint):
    has = mask.any(1)

    def average(q):
        return np.where(mask, (q - y) ** 2, 0).sum(1)[has] / mask.sum(1)[has]

    scores = {k: average(v) for k, v in dict(values, midpoint=ref).items()}
    return dict(
        games=int(has.sum()),
        books=int(mask.sum()),
        brier={k: float(v.mean()) for k, v in scores.items()},
        pairs={
            k: compare(days[has], scores[k], scores[endpoint], 4) for k in ("anchor", "midpoint")
        }
        if endpoint
        else {},
    )


def evaluate(d, law, w, price, scales, *, entry=False):
    p = {k: invert(law, w, v) for k, v in scales.items()}
    q = {k: over(v, d["level"]) for k, v in p.items()}
    days = d["date"]
    metrics = {k: score(v, d["margin"], False) for k, v in p.items()}
    results = dict(
        scales={
            k: np.quantile(np.broadcast_to(v, w.shape), [0, 0.1, 0.5, 0.9, 1]).tolist()
            for k, v in scales.items()
        },
        scores={k: {s: float(a.mean()) for s, a in v.items()} for k, v in metrics.items()},
        pairs={
            k: {s: compare(days, metrics["anchor"][s], v[s], 4) for s in ("exact", "rps")}
            for k, v in metrics.items()
            if k != "anchor"
        },
    )
    raw = mid(price)
    masks = {
        "all": np.isfinite(raw),
        "cent": width(price) <= 0.01000001,
        "central": np.abs(raw - 0.5) <= 0.10000001,
    }
    results["spreads"] = {
        k: grade_books(q, d["paid"], raw, mask, days, "full" if entry else None)
        for k, mask in masks.items()
    }
    if entry:
        results["entry"] = {
            k: {
                f"{lag}m_vol{volume}": execution(
                    orders(v, price), price, d["spread"], d["paid"], lag, volume, winner_routes=0
                )
                for lag in (1, 3, 5)
                for volume in (0, 1)
            }
            for k, v in q.items()
        }
    return results


def run():
    d, law, _, n = archive()
    earlier = {k: v[:n] for k, v in d.items()}
    pin = json.loads((HERE / "nba.json").read_text())
    path = ROOT / "nba.npz"
    require(checksum(path) == pin["panel"], "scale drift")
    with np.load(path) as f:
        i = f["year"] == 2027
        require(
            all(np.array_equal(earlier[k], f[k][i]) for k in ("cut", "event"))
            and np.array_equal(earlier["margin"], f["y"][i]),
            "wrong games",
        )
        sizes = law.scale * f["full"][i] / f["expanding"][i]
    results = {}
    for delay in (0, 1):
        w, price, _ = books(earlier, delay)
        results[str(delay)] = evaluate(
            earlier, law, w, price, dict(anchor=law.scale, full=sizes), entry=True
        )
        print(
            delay,
            results[str(delay)]["spreads"]["all"],
            results[str(delay)]["entry"]["full"],
            flush=True,
        )
    w, price, age = books(d, 0)
    scales = infer(law, w, price, d["level"], age)
    implied = evaluate(
        d, law, w, price, dict(anchor=law.scale, implied=scales, shrink=(law.scale + scales) / 2)
    )
    implied["boundary"] = int(np.isin(scales, [9.0, 19.0]).sum())
    implied["fallback"] = int((np.isfinite(mid(price)).sum(1) < 3).sum())
    print(implied["pairs"], implied["scales"], flush=True)
    np.savez(
        ROOT / "market.npz",
        event=d["event"],
        cut=d["cut"],
        winner=w,
        implied=scales,
        features=sizes,
    )
    save("market", dict(anchored=results, implied=implied, panel=checksum(ROOT / "market.npz")))


if __name__ == "__main__":
    run()
