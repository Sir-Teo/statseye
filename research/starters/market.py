"""W52. Reprice both earlier and recent archived contracts with W51."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.dispersion.pooled import align
from research.dynamic.market import price_models
from research.dynamic.transfer import probability
from research.execution.attribution import attach, order
from research.prior.evaluate import panel as prior
from research.prior.pooled import archives
from research.redistribution.market import W2
from research.redistribution.score import combine
from research.stints.score import load
from research.visibility.archive import measure
from research.walkforward.clock import monday
from research.walkforward.props import imply, panel

from .audit import HERE, ROOT, compare, save
from .roles import FIXED


def predictions():
    d, _, w4, _ = load()
    path = ROOT / "means.npz"
    require(checksum(path) == json.loads((ROOT / "counts.json").read_text())["panel"], "mean drift")
    with np.load(path) as f:
        a, ix, forecasts = combine(d, dict(W4=w4, W12=f["slots"], **{k: f[k] for k in FIXED}))
    keys = {(e, p): i for i, e, p in zip(ix, d["event"], d["pid"], strict=True)}
    require(len(keys) == len(ix), "duplicate roles")
    for yr in (2026, 2027):
        if yr == 2026:
            data = prior()
            signal = np.full(len(data["event"]), np.nan)
            flags = data["flags"]
        else:
            rows, data, index, pmfs, cut, actual = panel()
            signal = imply(rows, index, pmfs, cut, actual)
        pos = np.array([keys[k] for k in zip(data["event"], data["pid"], strict=True)])
        require(np.array_equal(data["cut"], a["cut"][a["pg"][pos]]), "deadline mismatch")
        if yr == 2027:
            with np.load(W2 / "means.npz") as f:
                flags = f["flags"][pos]
        results = {}
        for k in ("W12", *FIXED):
            raw = probability(a, forecasts[k], yr, pos, data["stat"], data["threshold"])
            results["sports_" + k] = raw
            results[k] = price_models(data, signal, raw, flags)[0]["dynamic_lag"]
        yield data["ticker"], results


def grade(d):
    mask = np.isfinite(d["y"])
    keys = ["midpoint", "full", "W12", *FIXED, *("sports_" + k for k in ("W12", *FIXED))]
    brier = {k: (d[k][mask] - d["y"][mask]) ** 2 for k in keys}
    execution = {}
    for k in ("W12", "full", *FIXED):
        o = order(d, k, 100)
        execution[k] = dict(
            signals=int(o["active"].sum()),
            results={
                f"{delay}_{mode}": dict(contracts=int(match.sum()), net=float(net.sum()))
                for delay, mode, net, match in measure(o)
                if mode in ("close", "volume", "common")
            },
        )
    return dict(
        n=len(mask),
        graded=int(mask.sum()),
        events=len(set(d["event"])),
        brier={k: float(v.mean()) for k, v in brier.items()},
        execution=execution,
        paired={
            k + "_vs_" + ref: compare(
                monday(d["cut"][mask]), brier[ref], brier[k], 4, d["season"][mask]
            )
            for k in FIXED
            for ref in ("midpoint", "W12")
        },
    )


def run():
    parts = archives()
    for i, (d, (tickers, forecasts)) in enumerate(zip(parts, predictions(), strict=True)):
        align(d, i == 0)
        mapping = {t: j for j, t in enumerate(tickers)}
        require(len(mapping) == len(tickers), "duplicate tickers")
        ix = np.array([mapping[k] for k in d["ticker"]])
        for k, v in forecasts.items():
            if k in ("W12", "sports_W12"):
                np.testing.assert_allclose(d[k], v[ix], atol=1e-10, rtol=0)
            else:
                d[k] = v[ix]
        d["season"] = np.full(len(ix), 2026 + i)
    pooled = attach(*parts)
    result = {}
    for d, name in zip((*parts, pooled), ("prior", "recent", "pooled"), strict=True):
        result[name] = grade(d)
        print(name, result[name]["brier"], flush=True)
    print(result["pooled"]["paired"], flush=True)
    save("market", dict(reports=result, plan=checksum(HERE / "market.md")))


if __name__ == "__main__":
    run()
