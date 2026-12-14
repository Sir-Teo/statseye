"""W141–143. Estimate both the chance and the potential cost of a simulated fill."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.flow.features import mid
from research.linked.data import interval
from research.signals.payout import paired

from .availability import groupings, stream
from .hurdle import forecasts
from .resting import match, position
from .source import HERE, ROOT
from .tape import load

CLASSES = ("miss", "missing", "loss", "other")
LEVELS = ("global", "static", "recent", "entry")
PAIRS = tuple(zip(LEVELS[1:], LEVELS[:-1], strict=True))


def states(entry):
    return np.where(
        ~entry["fill"], 0, np.where(~entry["observed"], 1, np.where(entry["mark"] < -1e-10, 2, 3))
    )


def contexts(d, history, lag, selected, side, bids):
    move = (mid(d["future"][:, lag - 1]) - d["midpoint"]) * (1 - 2 * side)
    traded = d["volume"][:, lag - 1] > 0
    out = []
    for j in selected:
        s = side[j]
        band = min(4, int(5 * bids[j, s] + 1e-9))
        step = int(np.sign(round(float(move[j]), 8)))
        out.append((f"{s}/{d['stat'][j]}/{band}", history[s][j][1], f"{step}/{int(traded[j])}"))
    return out


def predict(cut, paths, y, lag):
    # A delayed issue at lag minutes still learns exactly six minutes after T−30.
    return stream(cut + lag * 60, paths, y, 5 - lag, classes=CLASSES)


def scores(cut, paths, y, lag, dates):
    prob = predict(cut, paths, y, lag)
    late = cut > np.median(cut)
    stress = predict(cut, paths, np.where(late, (y + 1) % 4, y), lag)
    np.testing.assert_array_equal(prob[~late], stress[~late])
    require((prob[late] != stress[late]).any(), "ineffective mutation")
    risk = prob[:, :, 2] / prob[:, :, 2:].sum(2)
    results = {}
    for name, p, label in (
        ("fill", 1 - prob[:, :, 0], y > 0),
        ("negative", prob[:, :, 2], y == 2),
        ("conditional", risk, y == 2),
    ):
        loss = (p - label[:, None]) ** 2
        if name == "conditional":
            loss[y < 2] = np.nan
        values = dict(zip(LEVELS, loss.T, strict=True))
        results[name] = dict(
            brier={k: float(np.nanmean(v)) for k, v in values.items()},
            comparisons=paired(dates, values, PAIRS, 18),
        )
    return results, risk[:, -1]


def low_half(cut, ticker, risk):
    require(len(cut) == len(ticker) == len(risk) and np.isfinite(risk).all(), "invalid rank data")
    low = np.zeros(len(risk), bool)
    for t in np.unique(cut):
        ix = np.flatnonzero(cut == t)
        order = np.lexsort((ticker[ix], risk[ix]))
        low[ix[order[: len(ix) // 2]]] = True
    return low


def diagnostic(d, ix, low, a, primary):
    days, idx = np.unique(d["date"], return_inverse=True)
    m = len(days)
    draws = np.random.default_rng(20261214).multinomial(m, np.full(m, 1 / m), size=20000)
    y = states(a)
    out = {}
    reps = {}
    for name, group in (("low", low), ("high", ~low)):
        chosen = ix[group]
        marked = chosen[y[chosen] >= 2]
        missed = chosen[a["observed"][chosen] & ~a["fill"][chosen]]
        negatives = y[marked] == 2
        net = a["net"][chosen]
        out[name] = dict(
            bids=len(chosen),
            fills=int(a["fill"][chosen].sum()),
            observed=len(marked),
            negative=int(negatives.sum()),
            net=float(net.sum()),
            mark=float(a["mark"][marked].sum()),
            rate=float(negatives.mean()) if len(marked) else None,
            unfilled_move=float(a["move"][missed].mean()) if len(missed) else None,
            filled_move=float(a["move"][marked].mean()) if len(marked) else None,
        )
        if primary:
            reps[name] = {}
            for key, where, values in (("net", chosen, net), ("rate", marked, negatives)):
                n = draws @ np.bincount(idx[where], minlength=m)
                require((n > 0).all(), "empty resampled group")
                sums = draws @ np.bincount(idx[where], weights=values, minlength=m)
                reps[name][key] = sums / n
    if primary:
        out["low_minus_high"] = {
            k: interval(reps["low"][k] - reps["high"][k], 4) for k in ("net", "rate")
        }
    return out


def run():
    d = load()
    history = groupings(d)
    shift = forecasts(d)["sports"] - d["midpoint"]
    side = (shift < 0).astype(int)
    results = {}
    ref = json.loads((HERE / "resting.json").read_text())["results"]
    for lag in (1, 3):
        valid, bids, hits = match(d, lag, 0)
        use = valid & (abs(shift) > 1e-12)
        ix = np.flatnonzero(use)
        paths = contexts(d, history, lag, ix, side, bids)
        entry = position(d, lag, use, side, bids, hits["main"])
        metrics, risk = scores(d["cut"][ix], paths, states(entry)[ix], lag, d["date"][ix])
        low = low_half(d["cut"][ix], d["ticker"][ix], risk)
        groups = {}
        for queue, latency in (("main", 0), ("main", 5), ("through", 0)):
            book = hits if not latency else match(d, lag, latency)[2]
            a = position(d, lag, use, side, bids, book[queue])
            key = f"{latency}/{queue}"
            groups[key] = diagnostic(d, ix, low, a, key == "0/main")
            r = ref[f"all/{lag}/{key}"]
            for metric, total in (
                ("bids", "eligible"),
                ("fills", "matched"),
                ("net", "net"),
                ("mark", "mark"),
            ):
                require(
                    abs(sum(groups[key][k][metric] for k in ("low", "high")) - r[total]) < 1e-9,
                    "W118 drift",
                )
        results[str(lag)] = dict(metrics=metrics, groups=groups)
        print(lag, groups["0/main"])
    write(
        ROOT / "risk.json",
        dict(
            plan=checksum(HERE / "risk.md"), source=checksum(HERE / "resting.json"), results=results
        ),
    )


if __name__ == "__main__":
    run()
