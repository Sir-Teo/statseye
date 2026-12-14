"""W144. Compare seasonal reset, locked prior years and continued updating."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.flow.features import mid, quotes, width
from research.signals.payout import paired
from research.uncertainty import execution as prior

from .availability import groupings, stream
from .books import classify
from .source import HERE, ROOT
from .transfer import LAGS

PAIRS = (("warm", "cold"), ("frozen", "cold"), ("frozen", "static"))


def sample(earlier):
    d, _ = prior.load(earlier)
    book, age = quotes(d["spread"][:, :, :5])
    price = book[:, :, 4]
    i, j = np.nonzero(np.isclose(width(price), 0.01, rtol=0, atol=1e-8))
    ask = price[i, j]
    q = dict(
        stat=np.repeat("margin", len(i)),
        age=age[i, j, 4],
        ask=ask,
        midpoint=mid(ask),
        sports=mid(ask),
    )
    paths = groupings(q, bars=d["spread"][i, j, :5])
    data = {}
    pin = HERE / ("prior.json" if earlier else "current.json")
    ref = json.loads(pin.read_text())["scores"]
    cut = d["cut"][i]
    for lag in LAGS:
        y = classify(ask, d["spread"][i, j, lag + 4, :2])
        for s, name in enumerate(("higher", "lower")):
            key = f"{name}/{lag}"
            path = [a[:2] for a in paths[s]]
            target = y[:, s]
            p = stream(cut, path, target, lag)[:, :, 1:3].sum(2)
            label = np.isin(target, (1, 2))
            losses = ((p - label[:, None]) ** 2).mean(0)
            require(len(i) == ref[key]["n"], "wrong population")
            np.testing.assert_allclose(
                losses,
                [ref[key]["brier"][k] for k in ("global", "static", "recent")],
                rtol=0,
                atol=1e-12,
            )
            data[key] = (lag, path, target, p[:, 2])
    return cut, d["date"][i], data


def run():
    old, _, a = sample(True)
    new, days, b = sample(False)
    cut = np.r_[old, new]
    boundary = min(new)
    require(max(old) + 360 < boundary, "overlapping seasons")
    early = days <= sorted(set(days))[6]
    results = {}
    for key, (lag, path, y, cold) in b.items():
        _, prior_path, prior_y, prior_cold = a[key]
        targets = np.r_[prior_y, y]
        label = np.isin(y, (1, 2))
        pred = dict(cold=cold)
        for name, freeze in (("warm", None), ("frozen", boundary)):
            p = stream(cut, prior_path + path, targets, lag, freeze=freeze)[:, :, 1:3].sum(2)
            np.testing.assert_array_equal(p[: len(old), 2], prior_cold)
            pred[name] = p[len(old) :, 2]
            if freeze is not None:
                pred["static"] = p[len(old) :, 1]
                pred["global"] = p[len(old) :, 0]
        first = new == boundary
        np.testing.assert_array_equal(pred["warm"][first], pred["frozen"][first])
        loss = {k: (v - label) ** 2 for k, v in pred.items()}
        out = dict(scores=paired(days, loss, PAIRS, 18))
        for k, m in (("all", np.ones(len(new), bool)), ("first", early), ("later", ~early)):
            out[k] = {s: float(v[m].mean()) for s, v in loss.items()}
        results[key] = out
        print(key, out["all"])
    write(
        ROOT / "warm.json",
        dict(
            plan=checksum(HERE / "warm.md"),
            prior=checksum(HERE / "prior.json"),
            current=checksum(HERE / "current.json"),
            n=len(new),
            first=int(early.sum()),
            history=len(old),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
