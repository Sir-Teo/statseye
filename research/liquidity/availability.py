"""W129–130. Forecast delayed ask states before considering a strategy."""

import numpy as np

from research.arena.data import checksum, require
from research.bridge.transfer import build
from research.combinations.extend import eastern
from research.combinations.source import write
from research.flow.features import mid
from research.linked.data import load as previous
from research.linked.data import subset
from research.linked.ladder import features
from research.signals.payout import paired
from research.walkforward.clock import blocks
from statseye.backoff import Backoff

from .books import CLASSES, classify
from .sequence import clock
from .source import HERE, ROOT, panel

LEVELS = ("global", "static", "recent", "sports")
PAIRS = list(zip(LEVELS[1:], LEVELS[:-1], strict=True))


def groupings(d, reduced=False, bars=None):
    if not reduced and bars is None:
        a = build(True)
        q, _, i, j = features(a, 10, a["cut"])
        np.testing.assert_array_equal(q["midpoint"], d["midpoint"])
        bars = a["bars"][i, j, 6:11]
    if not reduced:
        observed = np.digitize(bars[:, :, 4].sum(1), [3, 5])
        volume = (bars[:, :, 3] > 0).any(1)
        move = (abs(np.diff(mid(bars), axis=1)) > 1e-9).any(1)
    contexts = []
    for side in (0, 1):
        band = np.minimum(4, np.floor(5 * d["ask"][:, side] + 1e-9).astype(int))
        sign = np.sign((1 - 2 * side) * (d["sports"] - d["midpoint"])).astype(int)
        paths = []
        for k, s in enumerate(d["stat"]):
            tag = str(int(d["age"][k]))
            if not reduced:
                tag += f"/{observed[k]}/{int(volume[k])}/{int(move[k])}"
            paths.append((f"{s}/{band[k]}", tag, str(sign[k])))
        contexts.append(paths)
    return contexts


def stream(cut, paths, y, lag, delay=0, *, classes=CLASSES, freeze=None):
    ready = cut + (lag + 1) * 60 + delay
    model = Backoff(classes)
    require(
        len(paths) and np.issubdtype(y.dtype, np.integer) and ((y >= 0) & (y < len(classes))).all(),
        "invalid outcomes",
    )
    depth = len(paths[0])
    require(
        len(cut) == len(paths) == len(y) and all(len(path) == depth for path in paths),
        "context shape",
    )
    pred = np.empty((len(cut), depth + 1, len(classes)))
    t0 = {v: clock(v) for v in np.unique(cut)}
    t1 = {v: clock(v) for v in np.unique(ready)}
    for t, ix, past in blocks(cut, ready):
        for j in past:
            if freeze is not None and ready[j] > freeze:
                continue
            model.observe(paths[j], classes[y[j]], issued_at=t0[cut[j]], available_at=t1[ready[j]])
        for j in ix:
            pred[j] = model.forecast(paths[j], at=t0[t])
    require((pred > 0).all() and np.allclose(pred.sum(2), 1), "invalid probabilities")
    return pred


def scores(y, p, days, reduced):
    actual = np.eye(4)[y]
    binary = actual[:, 1:3].sum(1)
    state = 0.5 * ((p - actual[:, None, :]) ** 2).sum(2)
    match = p[:, :, 1:3].sum(2)
    loss = (binary[:, None] - match) ** 2
    log = -np.log(p[np.arange(len(y))[:, None], np.arange(4), y[:, None]])
    report = {}
    for label, values in (("state", state), ("match", loss), ("log", log)):
        data = dict(zip(LEVELS, values.T, strict=True))
        report[label] = {k: float(v.mean()) for k, v in data.items()}
        if label == "match" or (label == "state" and not reduced):
            report[label + "_tests"] = paired(
                days, data, PAIRS[1:] if reduced else PAIRS, 12 if reduced else 36
            )
    report["calibration"] = {
        k: dict(
            predicted=float(v.mean()),
            observed=float(binary.mean()),
            bins=[
                dict(
                    n=int(use.sum()),
                    estimate=float(v[use].mean()),
                    frequency=float(binary[use].mean()),
                )
                for b in range(10)
                if (use := (v * 10).astype(int) == b).any()
            ],
        )
        for k, v in zip(LEVELS, match.T, strict=True)
    }
    return report


def replay(d, reduced):
    contexts = groupings(d, reduced)
    result = {}
    arrays = {}
    for lag in (1, 3, 5):
        y = classify(d["ask"], d["future"][:, lag - 1])
        for side, name in enumerate(("yes", "no")):
            path = contexts[side]
            k = f"{name}/{lag}"
            p = stream(d["cut"], path, y[:, side], lag)
            detail = scores(y[:, side], p, d["date"], reduced)
            if not reduced:
                delay = stream(d["cut"], path, y[:, side], lag, 48 * 3600)
                detail["delayed_match"] = scores(y[:, side], delay, d["date"], True)["match"]
                arrays[name + str(lag)] = p
            result[k] = detail
            print(k, detail["match"], flush=True)
    return result, arrays


def earlier(d):
    old = previous()
    old["ask"] = np.column_stack((old["midpoint"], 1 - old["midpoint"])) + old["width"][:, None] / 2
    old["future"] = old["close"]
    old["age"] = old["age"] / 60
    old["date"] = np.array([eastern(t) for t in old["cut"]])
    later = subset(old, old["archive"])
    index = {k: i for i, k in enumerate(d["ticker"])}
    loc = np.array([index[k] for k in later["ticker"]])
    for k in ("ask", "future", "age", "cut", "midpoint", "sports"):
        np.testing.assert_allclose(later[k], d[k][loc], rtol=0, atol=1e-12)
    for j in (0, 2, 4):
        np.testing.assert_array_equal(
            classify(later["ask"], later["future"][:, j]),
            classify(d["ask"][loc], d["future"][loc, j]),
        )
    return subset(old, ~old["archive"]), later


def run():
    d = panel()
    old, later = earlier(d)
    current, arrays = replay(d, False)
    file = ROOT / "availability.npz"
    np.savez_compressed(file, ticker=d["ticker"], **arrays)
    out = dict(
        source=checksum(HERE / "books.json"),
        plan=checksum(HERE / "availability.md"),
        file=checksum(file),
        n=len(d["cut"]),
        current=current,
    )
    for name, source in (("prior", old), ("recent", later)):
        out[name] = dict(
            n=len(source["cut"]), dates=len(set(source["date"])), results=replay(source, True)[0]
        )
    write(ROOT / "availability.json", out)


if __name__ == "__main__":
    run()
