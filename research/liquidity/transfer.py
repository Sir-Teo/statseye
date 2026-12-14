"""W132–135. Transfer a price-availability forecaster to a separate family of questions."""

import argparse
import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.flow.features import mid, quotes, width
from research.linked.data import interval
from research.signals.payout import paired
from research.uncertainty import execution as prior

from .availability import LEVELS, groupings, stream
from .books import classify
from .source import HERE, ROOT

LAGS = (1, 3, 5)
PAIRS = (("recent", "static"), ("recent", "global"), ("sports", "recent"))


def forecasts(d, price, sports, tight):
    book, age = quotes(d["spread"][:, :, :5])
    np.testing.assert_array_equal(book[:, :, 4], price)
    use = np.isfinite(price).all(2)
    cent = np.isclose(width(price), 0.01, rtol=0, atol=1e-8)
    if tight:
        use &= cent
    i, j = np.nonzero(use)
    ask = price[i, j]
    stat = np.repeat("margin", len(i)) if tight else np.where(cent[i, j], "cent", "other")
    q = dict(stat=stat, ask=ask, age=age[i, j, 4], midpoint=mid(ask), sports=sports[i, j])
    paths = groupings(q, bars=d["spread"][i, j, :5])
    schedule = np.full((*price.shape, 3), np.nan)
    results = {}
    for slot, lag in enumerate(LAGS):
        y = classify(ask, d["spread"][i, j, lag + 4, :2])
        for side, name in enumerate(("higher", "lower")):
            p = stream(d["cut"][i], paths[side], y[:, side], lag)
            prob = p[:, :, 1:3].sum(2)
            schedule[i, j, side, slot] = prob[:, LEVELS.index("recent")]
            if tight:
                label = np.isin(y[:, side], (1, 2))
                late = stream(d["cut"][i], paths[side], y[:, side], lag, 48 * 3600)
                delayed = late[:, LEVELS.index("recent"), 1:3].sum(1)
                loss = {k: (v - label) ** 2 for k, v in zip(LEVELS, prob.T, strict=True)}
                results[f"{name}/{lag}"] = dict(
                    n=len(i),
                    games=len(set(d["event"][i])),
                    match=float(label.mean()),
                    scores=paired(d["date"][i], loss, PAIRS, 18),
                    brier={k: float(v.mean()) for k, v in loss.items()},
                    delayed=float(np.mean((delayed - label) ** 2)),
                )
    return schedule, results


def timing(dates, chance, ok, profit):
    require(
        chance.shape == ok.shape == (len(profit), 3) and np.isfinite(chance).all(),
        "invalid schedule",
    )
    labels, idx = np.unique(dates, return_inverse=True)
    n = len(labels)
    draws = np.random.default_rng(20261214).multinomial(n, np.full(n, 1 / n), size=20000)
    table = {}
    for name, policy in (
        ("first", np.zeros(len(profit), int)),
        ("max", chance.argmax(1)),
        ("min", chance.argmin(1)),
    ):
        keep = ok[np.arange(len(profit)), policy]
        out = dict(
            counts=np.bincount(policy, minlength=3).tolist(),
            matches=int(keep.sum()),
            net_cents=int(profit[keep].sum()),
        )
        if name != "first":
            diff = keep.astype(int) - ok[:, 0].astype(int)
            for k, v in (("matched", diff), ("net", diff * profit)):
                out[k] = dict(
                    change=int(v.sum()), interval=interval(draws @ np.bincount(idx, weights=v), 4)
                )
        table[name] = out
    return table


def economic(d, price, pred, schedule, ref):
    signal, route, side, _, profit, match, volume = prior.paths(d, price, pred)
    i = np.flatnonzero(signal)
    j = route[i]
    chance = schedule[i, j, side[i]]
    dates = d["date"][i]
    p = pred[i, j]
    q = mid(price[i, j])
    paid = d["paid"][i, j]
    amount = profit[i]
    require(ref["signals"] == dict(n=len(i), net_cents=int(amount.sum())), "W60 signal drift")
    result = dict(signals=len(i))
    for name, source in (("observed", match), ("volume", volume)):
        ok = np.column_stack([source[lag][i] for lag in LAGS])
        for lag, v in zip(LAGS, ok.T, strict=True):
            require(
                ref["delays"][str(lag)][name]
                == dict(n=int(v.sum()), net_cents=int(amount[v].sum())),
                "W60 match drift",
            )
        result[name] = timing(dates, chance, ok, amount)

    def explain(mask):
        out = dict(n=int(mask.sum()), net_cents=int(amount[mask].sum()))
        if mask.any():
            out.update(
                mean_cents=float(amount[mask].mean()),
                price=float(((q - paid)[mask] ** 2).mean()),
                sports=float(((p - paid)[mask] ** 2).mean()),
            )
        return out

    result["coverage"] = {}
    for lag in LAGS:
        seen = match[lag][i]
        result["coverage"][str(lag)] = dict(
            matched=explain(seen),
            missed=explain(~seen),
            net_per_signal=float((seen * amount).mean()),
            at_limit_per_signal=float(amount.mean()),
            difference=float(((seen.astype(float) - 1) * amount).mean()),
        )
    return result


def run(earlier):
    filename = "prior" if earlier else "current"
    pin = prior.HERE / ("earlier.json" if earlier else "stress.json")
    reference = json.loads(pin.read_text())
    d, law = prior.load(earlier)
    price, q = prior.forecast(d, law, prior.scales(d, law), 0)
    _, metrics = forecasts(d, price, q["full"], True)
    schedule, _ = forecasts(d, price, q["full"], False)
    money = economic(d, price, q["full"], schedule, reference["results"]["0"]["pnl"])
    write(
        ROOT / (filename + ".json"),
        dict(
            plan=checksum(HERE / "transfer.md"),
            source=checksum(pin),
            scores=metrics,
            economic=money,
        ),
    )
    print(filename, money["observed"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--earlier", action="store_true")
    run(parser.parse_args().earlier)
