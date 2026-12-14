"""W153–155. Decompose apparent matching skill and challenge stale-price assumptions."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.flow.features import quotes, width
from research.liquidity.availability import stream
from research.liquidity.books import classify
from research.liquidity.warm import HERE as W144
from research.liquidity.warm import sample
from research.signals.payout import paired
from research.uncertainty import execution as prior

from .books import HERE, ROOT
from .limits import alternatives


def compare(days, label, pred, pairs, family):
    loss = {k: (v - label) ** 2 for k, v in pred.items()}
    return dict(
        n=len(label),
        matches=int(label.sum()),
        brier={k: float(v.mean()) for k, v in loss.items()},
        tests=paired(days, loss, pairs, family),
    )


def factor(days, p, y):
    seen = y != 0
    match = np.isin(y, (1, 2))
    visibility = 1 - p[:, :, 0]
    price = p[:, :, 1:3].sum(2) / visibility
    np.testing.assert_allclose(price * visibility, p[:, :, 1:3].sum(2), rtol=0, atol=1e-12)
    return {
        key: compare(
            days[m], target[m], dict(static=x[m, 1], recent=x[m, 2]), [("recent", "static")], 12
        )
        for key, m, x, target in (
            ("visibility", np.ones(len(y), bool), visibility, seen),
            ("conditional", seen, price, match),
        )
    }


def season(earlier):
    cut, days, ref = sample(earlier)
    d, _ = prior.load(earlier)
    book, age = quotes(d["spread"][:, :, :5])
    price = book[:, :, 4]
    i, j = np.nonzero(np.isclose(width(price), 0.01, rtol=0, atol=1e-8))
    np.testing.assert_array_equal(d["cut"][i], cut)
    ask = price[i, j]
    history = {}
    results = {}
    for key, (lag, paths, target, cold) in ref.items():
        side = int(key.startswith("lower/"))
        books = alternatives(ask, age[i, j, 4], d["spread"][i, j, 5:], lag)
        results[key] = {}
        for method, quote in books.items():
            y = classify(ask, quote)[:, side]
            p = stream(cut, paths, y, lag)
            prob = p[:, :, 1:3].sum(2)
            if method == "exact":
                np.testing.assert_array_equal(y, target)
                np.testing.assert_array_equal(prob[:, 2], cold)
                results[key].update(factor(days, p, y))
            results[key][method] = compare(
                days,
                np.isin(y, (1, 2)),
                dict(static=prob[:, 1], recent=prob[:, 2]),
                [("recent", "static")],
                6,
            )
            history[key, method] = (lag, paths, y, prob[:, 2])
    return cut, days, history, results


def transfer(old, new, days, a, b):
    at = min(new)
    require(max(old) + 360 < at, "season leak")
    out = {}
    for (key, k), (lag, path, y, cold) in b.items():
        _, paths, target, ref = a[key, k]
        pred = dict(cold=cold)
        for name, boundary in (("warm", None), ("frozen", at)):
            p = stream(np.r_[old, new], paths + path, np.r_[target, y], lag, freeze=boundary)[
                :, :, 1:3
            ].sum(2)
            np.testing.assert_array_equal(p[: len(old), 2], ref)
            pred[name] = p[len(old) :, 2]
            if boundary is not None:
                pred["static"] = p[len(old) :, 1]
        out.setdefault(key, {})[k] = compare(
            days, np.isin(y, (1, 2)), pred, (("warm", "cold"), ("frozen", "static")), 12
        )
    ref = json.loads((W144 / "warm.json").read_text())["results"]
    for key, v in out.items():
        for k, value in v["exact"]["brier"].items():
            require(abs(value - ref[key]["all"][k]) < 1e-12, "W144 drift")
    return out


def run():
    old, _, a, first = season(True)
    new, days, b, second = season(False)
    results = dict(prior=first, recent=second, transfer=transfer(old, new, days, a, b))
    write(
        ROOT / "transfer.json",
        dict(
            source=checksum(W144 / "warm.json"),
            plan=checksum(HERE / "transfer.md"),
            rules=checksum(HERE / "limits.md"),
            results=results,
        ),
    )
    for name, r in results.items():
        for k in next(iter(r.values())):
            rows = [v[k] for v in r.values()]
            for pair in rows[0]["tests"]:
                model, base = pair.split("_vs_")
                reductions = [100 * (1 - v["brier"][model] / v["brier"][base]) for v in rows]
                passed = sum(v["tests"][pair]["interval"][1] < 0 for v in rows)
                print(name, k, pair, round(min(reductions), 3), round(max(reductions), 3), passed)


if __name__ == "__main__":
    run()
