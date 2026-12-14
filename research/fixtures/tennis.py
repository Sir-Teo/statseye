"""Two seasons of tennis, four-week blocks and synthetic execution stress."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.trust.transfer import normalize
from research.universal.tour import TOURS, read

from .archive import HERE, save
from .driver import movements
from .teams import DAY


def pair(p):
    return (np.nan, np.nan) if p is None else (1 - p, p)


def season(tour):
    rows = [row for row in read(tour) if row[2] is not None]
    d = dict(
        league=[tour] * len(rows),
        cut=np.array([q.at.timestamp() for q, *_ in rows]),
        ready=np.array([r.at.timestamp() for _, r, *_ in rows]),
        keys=np.array([q.data["participants"] for q, *_ in rows]),
        year=np.array([int(q.key.scope.season) for q, *_ in rows]),
        market=np.array([pair(o) for _, _, o, _, _ in rows]),
        close=np.array([pair(c) for _, _, _, c, _ in rows]),
        target=np.array(
            [pair(None if r.outcome is None else int(r.outcome == "home")) for _, r, *_ in rows]
        ),
        retired=np.array([v[-1] for v in rows]),
    )
    offset = np.clip(movements(d, 7)[:, None] * np.array([-0.05, 0.05]), -0.05, 0.05)
    d["forecast"] = normalize(np.maximum(1e-6, d["market"] + offset))
    return d


def blocks(cuts):
    week = ((cuts + 1800 + 3 * DAY) // (7 * DAY)).astype(int)
    g = week - week.min()
    n = int(g.max() + 1)
    rng = np.random.default_rng(20261214)
    start = rng.integers(n, size=(10000, (n + 3) // 4))
    ids = ((start[:, :, None] + np.arange(4)) % n).reshape(len(start), -1)[:, :n]
    weights = np.zeros((len(start), n), float)
    np.add.at(weights, (np.arange(len(start))[:, None], ids), 1)
    return g, weights


def describe(values, g, w, family):
    valid = np.isfinite(values)
    if not valid.any():
        return dict(n=0)
    den = w @ np.bincount(g[valid], minlength=w.shape[1])
    num = w @ np.bincount(g[valid], weights=values[valid], minlength=w.shape[1])
    alpha = 0.025 / family
    bounds = np.quantile(num / den, [alpha, 1 - alpha]).tolist() if den.min() > 0 else None
    return dict(n=int(valid.sum()), mean=float(values[valid].mean()), interval=bounds)


def returns(p, q, c, y, fee=0.0, cost=0.0, delay=0.0):
    # Execution prices affect the fill and payoff only, never the initial direction.
    side = np.sign(p - q)
    fill = q if delay == 0 else q + delay * (c - q)
    paid = np.where(side > 0, fill, 1 - fill) + cost
    trade = (side != 0) & (paid > 0) & (paid < 1)
    win = (side > 0) == (y == 1)
    result = np.full(len(p), np.nan)
    result[trade] = np.where(win[trade], (1 / paid[trade] - 1) * (1 - fee), -1.0)
    return result


def analyze(d, mask):
    g, w = blocks(d["cut"][mask])
    p, q, c, y = [d[k][mask, 1] for k in ("forecast", "market", "close", "target")]
    delta = dict(
        brier=(p - y) ** 2 - (q - y) ** 2,
        close=(p - c) ** 2 - (q - c) ** 2,
        log_loss=np.where(y == 1, np.log(q / p), np.log((1 - q) / (1 - p))),
    )
    players = d["keys"][mask].ravel()
    _, idx = np.unique(players, return_inverse=True)
    n = np.bincount(idx)
    metrics = {}
    for k, values in delta.items():
        row = describe(values, g, w, 16)
        require(row["n"] == len(p), "incomplete grading")
        removed = np.bincount(idx, weights=np.repeat(values, 2))
        row["worst_omit_player"] = float(((values.sum() - removed) / (len(p) - n)).max())
        row["without_retirements"] = describe(
            np.where(d["retired"][mask], np.nan, values), g, w, 16
        )
        metrics[k] = row
    execution = {}
    for name, args in (
        ("fair", {}),
        ("fee", dict(fee=0.02)),
        ("cost", dict(fee=0.02, cost=0.005)),
        ("delay", dict(fee=0.02, cost=0.005, delay=0.5)),
    ):
        execution[name] = describe(returns(p, q, c, y, **args), g, w, 32)
    return dict(n=len(y), weeks=w.shape[1], metrics=metrics, execution=execution)


def main():
    pin = json.loads((HERE / "driver.json").read_text())
    result = dict(
        plan=checksum(HERE / "tennis.md"),
        source=checksum(HERE.parent / "universal" / "tour.json"),
        reference=checksum(HERE / "driver.json"),
        results={},
        gate={},
    )
    for tour in TOURS:
        d = season(tour)
        report = {}
        for year in (2025, 2026):
            use = (d["year"] == year) & np.isfinite(d["target"][:, 1])
            tight = (d["market"][:, 1] >= 0.4) & (d["market"][:, 1] <= 0.6)
            for name, mask in (("all", use), ("tight", use & tight)):
                r = analyze(d, mask)
                report[f"{year}_{name}"] = r
                print(
                    tour,
                    year,
                    name,
                    r["n"],
                    {k: round(v["mean"], 7) for k, v in r["metrics"].items()},
                    {k: round(v["mean"], 4) for k, v in r["execution"].items()},
                )
        ref = pin["transfer"][tour]["outcome"]
        main = report["2026_all"]
        require(
            main["n"] == ref["n"]
            and abs(main["metrics"]["brier"]["mean"] - ref["movement"]["delta"]) < 1e-12,
            "W33 drift",
        )
        result["results"][tour] = report
        result["gate"][tour] = all(
            r["metrics"][k]["interval"][1] < 0
            for r in report.values()
            for k in ("brier", "log_loss")
        )
    save("tennis", result)


if __name__ == "__main__":
    main()
