"""Transfer pregame calibration to the original older, fixed W3 contract selection."""

import json
import os

import numpy as np

from research.arena.data import checksum, require
from research.arena.players import rps
from research.dynamic.market import execution, price_models
from research.dynamic.state import DAY
from research.edge.models import week_start
from research.frontier.counts import STATS5
from research.prior.archive import HERE as W3
from research.prior.archive import ROOT as P3
from research.prior.evaluate import panel
from research.tight.analysis import paired

from .calibration import apply
from .forecasts import calibrated, load, original
from .risk import HERE, ROOT, save

MODELS = ("W12", "risk", "full")


def sports():
    d, a, index, base, risk = load()
    ref = json.loads((W3 / "selection.json").read_text())
    require(checksum(P3 / "selected.json") == ref["strikes"], "selection drift")
    selected = json.loads((P3 / "selected.json").read_text())
    rows = {k: np.array([r[k] for r in selected]) for k in selected[0]}
    yr = d["year"] == 2026
    ids = {index[i]: i for i in np.flatnonzero(yr)}
    pos = np.array([ids[i] for i in rows["index"]])
    require(
        all(np.array_equal(rows[k], d[k][pos]) for k in ("event", "pid", "cut")),
        "earlier population drift",
    )
    keep = d["year"] <= 2026
    earlier = {k: v[keep] for k, v in d.items()}
    prior = {k: v[keep] for k, v in risk.items()}
    pin = json.loads((HERE / "forecasts.json").read_text())
    require(checksum(ROOT / "scores.npz") == pin["files"]["scores"], "score drift")
    scores = dict(np.load(ROOT / "scores.npz"))
    probs = {k: np.full(len(pos), np.nan) for k in MODELS}
    actual = np.full(len(pos), np.nan)
    for j, stat in enumerate(STATS5, 1):
        m = rows["stat"] == stat
        if not m.any():
            continue
        # Fit annual distributions on the original pregame means through the earlier year.
        full = original(d, a, index, base, j, stat, years=(2024, 2025, 2026))
        pmf = full[keep]
        f, coef, _ = calibrated(earlier, prior, j, stat, pmf)
        valid = np.flatnonzero(yr & (d["y"][:, 0] > 0))
        seen = pos[m]
        strike = rows["threshold"][m]
        actual[m] = np.where(d["y"][seen, 0] > 0, d["y"][seen, j] >= strike, np.nan)
        for name in MODELS:
            mass = pmf[valid] if name == "W12" else apply(f[valid], coef[name][valid])
            require(
                np.allclose(
                    scores[name][valid, j - 1], rps(mass, d["y"][valid, j]), atol=1e-10, rtol=0
                ),
                "earlier RPS drift",
            )
            offered = pmf[seen] if name == "W12" else apply(f[seen], coef[name][seen])
            probs[name][m] = np.clip(
                offered[:, ::-1].cumsum(1)[:, ::-1][np.arange(len(seen)), strike], 0, 1
            )
        print(stat, int(m.sum()), flush=True)
    require(all(np.isfinite(p).all() for p in probs.values()), "missing forecasts")
    return rows["ticker"], actual, probs


def run():
    os.environ["STATSEYE_OFFLINE"] = "1"
    tickers, actual, forecasts = sports()
    d = panel()
    mapping = {k: i for i, k in enumerate(tickers)}
    ix = np.array([mapping[k] for k in d["ticker"]])
    require(np.array_equal(actual[ix], d["y"], equal_nan=True), "outcome drift")
    frozen = json.loads((W3 / "results.json").read_text())
    require(checksum(P3 / "market.npz") == frozen["evidence"]["market.npz"], "W3 drift")
    signal = np.full(len(ix), np.nan)
    with np.load(P3 / "market.npz") as ref:
        w4 = price_models(d, signal, d["rotation"], d["flags"])[0]["dynamic_lag"]
        require(
            np.array_equal(d["ticker"], ref["ticker"])
            and np.array_equal(w4, ref["W4_lag"], equal_nan=True),
            "W4 price drift",
        )
    corrected = dict(midpoint=d["midpoint"])
    raw = dict(midpoint=d["midpoint"])
    for k, p in forecasts.items():
        raw[k] = p[ix]
        corrected[k] = price_models(d, signal, p[ix], d["flags"])[0]["dynamic_lag"]
    t = d["cut"]
    use = (week_start(t) >= t.min() + 21 * DAY) & (d["width"] <= 0.01 + 1e-10)
    good = use & np.isfinite(d["y"])
    require(use.sum() == 1213 and good.sum() == 1209, "earlier coverage")
    out = {}
    for name, values in (("sports", raw), ("corrected", corrected)):
        out[name] = paired(
            d["event"][good],
            t[good],
            d["y"][good],
            {k: v[good] for k, v in values.items()},
            detail=True,
        )
        print(name, out[name]["brier"])
    q, w = d["midpoint"], d["width"]
    asks = np.column_stack((q + w / 2, 1 - q + w / 2))
    net = execution(
        d, corrected, np.zeros(len(t)), np.flatnonzero(use), asks, d["future"], d["paid"][use]
    )
    for k, v in net.items():
        print(k, [round(a["net"], 3) for a in v.values()])
    np.savez(
        ROOT / "earlier.npz",
        ticker=d["ticker"],
        **corrected,
        **{"sports_" + k: raw[k] for k in MODELS},
    )
    save(
        "transfer",
        dict(
            plan=checksum(HERE / "transfer.md"),
            file=checksum(ROOT / "earlier.npz"),
            n=int(use.sum()),
            scores=out,
            execution=net,
        ),
    )


if __name__ == "__main__":
    run()
