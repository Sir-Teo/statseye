"""W139–140. Does conditioning the training target on a tight book help?"""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.flow.features import mid, width
from research.linked.data import interval
from research.signals.increment import predict
from research.signals.payout import paired

from .availability import groupings, stream
from .drift import models
from .exit import close
from .hurdle import margins
from .resting import match, position
from .source import HERE, ROOT
from .tape import load


def train(cut, book, paths, x, current):
    tight = width(book) <= 0.01000001
    ready = np.where(tight, cut + 360, np.inf)
    y = np.where(tight, mid(book), np.nan)
    p = predict(x, cut, ready, current, y, (0, 1))
    prob = stream(cut, paths, tight.astype(int), 5, classes=("other", "tight"))
    return p, prob[:, :, 1], y


def study(d, forecasts):
    cut = d["cut"]
    book = d["future"][:, 4]
    paths = [v[:2] for v in groupings(d)[0]]
    x = models(d)["full"]
    current = d["midpoint"]
    p, prob, y = train(cut, book, paths, x, current)
    pivot = np.median(cut)
    replaced = book.copy()
    replaced[cut > pivot] = [0.81, 0.20]
    q, altered, _ = train(cut, replaced, paths, x, current)
    for a, b in ((p, q), (prob, altered)):
        np.testing.assert_array_equal(a[cut <= pivot], b[cut <= pivot])
        require((a != b).any(), "weak mutation")
    use = np.isfinite(y)
    loss = {k: (v - use) ** 2 for k, v in zip(("global", "static", "recent"), prob.T, strict=True)}
    error = {
        k: (v - y) ** 2 for k, v in dict(carry=current, full=forecasts["full"], tight=p).items()
    }
    return p, dict(
        n=len(y),
        observed=int(use.sum()),
        past=int((cut <= pivot).sum()),
        mse={k: float(np.nanmean(v)) for k, v in error.items()},
        per_issue={k: float(np.nansum(v) / len(y)) for k, v in error.items()},
        brier={k: float(v.mean()) for k, v in loss.items()},
        availability=paired(d["date"], loss, (("recent", "global"), ("recent", "static")), 4),
        price=paired(d["date"], error, (("tight", "carry"), ("tight", "full")), 4),
    )


def orders(d, forecasts):
    days, index = np.unique(d["date"], return_inverse=True)
    m = len(days)
    draws = np.random.default_rng(20261214).multinomial(m, np.full(m, 1 / m), size=20000)
    exit_book = match(d, 5, 0, end=25)
    results = {}
    for lag in (1, 3):
        valid, bids, hits = match(d, lag, 0)
        net = {"zero": np.zeros(len(valid))}
        policies = {}
        for k, p in forecasts.items():
            shift = p - d["midpoint"]
            side = (shift < 0).astype(int)
            active = valid & (abs(shift) > 1e-12)
            entry = position(d, lag, active, side, bids, hits["main"])
            net[k] = entry["net"]
            _, policies[k] = close(entry, side, bids, exit_book, "main")
        contrasts = {}
        for ref in ("zero", "sports", "full"):
            delta = net["tight"] - net[ref]
            contrasts[ref] = dict(
                total=float(delta.sum()),
                interval=interval(draws @ np.bincount(index, weights=delta), 6),
            )
        results[str(lag)] = dict(policies=policies, contrasts=contrasts)
    return results


def run():
    d = load()
    file = ROOT / "drift.npz"
    require(checksum(file) == json.loads((HERE / "drift.json").read_text())["file"], "W126 drift")
    with np.load(file) as f:
        np.testing.assert_array_equal(f["ticker"], d["ticker"])
        forecasts = {k: f[k] for k in ("sports", "full")}
    forecasts["tight"], scores = study(d, forecasts)
    results = orders(d, forecasts)
    baseline = json.loads((HERE / "exit.json").read_text())["results"]
    for lag in results:
        require(
            results[lag]["policies"]["sports"]
            == {
                k: v
                for k, v in baseline[f"all/{lag}/25/0/main"].items()
                if not k.endswith("interval")
            },
            "W136 drift",
        )
    write(
        ROOT / "tight.json",
        dict(
            plan=checksum(HERE / "tight.md"),
            model=checksum(HERE / "drift.json"),
            fills=checksum(HERE / "exit.json"),
            scores=scores,
            execution=results,
            hurdles={k: margins(d["midpoint"], p) for k, p in forecasts.items()},
        ),
    )
    print(scores)


if __name__ == "__main__":
    run()
