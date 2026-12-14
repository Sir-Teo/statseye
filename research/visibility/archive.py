"""Stress the same chronological forecasts with alternate liquidity measurements."""

import json
import os
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.dispersion.pooled import align
from research.dispersion.risk import HERE as W13
from research.dynamic.market import DELAYS, UNITS
from research.edge.execution import fee
from research.execution.attribution import (
    ABSENT,
    MATCH,
    attach,
    carried,
    classify,
    decompose,
    order,
    profits,
)
from research.prior.pooled import archives, bootstrap, net

HERE = Path(__file__).parent
ROOT = Path(".data/visibility")
MODELS = ("W4_lag", "W12", "risk", "full")
MEASURES = ("close", "worst", "volume", "carry", "common")


def save(name, value):
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / (name + ".json")).write_text(
        json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


def stress(unknown, observed):
    require(np.isfinite(unknown).all() and np.isfinite(observed), "nonfinite amount")
    losses = np.sort(unknown[unknown < 0])
    pos = unknown[unknown > 0]
    risk = -losses.cumsum()
    needed = 0 if observed <= 0 else int(np.searchsorted(risk, observed - 1e-10) + 1)
    # 25% of all absent observations on average in the equal case.
    # In the adverse case losses match at 50% and wins at 25%.
    return dict(
        missing=len(unknown),
        negative=len(losses),
        min_losses=needed if needed <= len(losses) else None,
        extremes=[float(observed + losses.sum()), float(observed + pos.sum())],
        equal=float(observed + 0.25 * unknown.sum()),
        adverse=float(observed + 0.5 * losses.sum() + 0.25 * pos.sum()),
        all_at_limit=float(observed + unknown.sum()),
    )


def measure(o):
    common = o["active"].copy()
    for delay in DELAYS:
        common &= classify(o, o["close"][:, delay - 1]) == MATCH
    for delay in DELAYS:
        j = delay - 1
        close = o["close"][:, j]
        for name, px in zip(
            MEASURES,
            (
                close,
                o["worst"][:, j],
                np.where(o["volume"][:, j] >= 1, close, np.nan),
                carried(o, j),
                np.where(common, close, np.nan),
            ),
            strict=True,
        ):
            values, matches = profits(o, px)
            yield delay, name, values, matches


def one(d, key, unit):
    o = order(d, key, unit)
    out = dict(
        signals=int(o["active"].sum()), to_three=decompose(o, 2), to_five=decompose(o, 4), delays={}
    )
    for delay, name, values, match in measure(o):
        entry = out["delays"].setdefault(str(delay), {})
        entry[name] = dict(matched=int(match.sum()), net=float(values.sum()))
        if name == "close":
            actual, ok = net(d, key, unit, DELAYS.index(delay))
            require(
                np.array_equal(ok, match) and np.allclose(values, actual, atol=1e-10, rtol=0),
                "execution drift",
            )
            absent = o["active"] & (classify(o, o["close"][:, delay - 1]) == ABSENT)
            limit = o["limit"][absent]
            unknown = o["payout"][absent] - limit - fee(limit, unit=unit)
            entry["unknown"] = stress(unknown, values.sum())
    return out


def metrics(d):
    for u in UNITS:
        for _, _, v, _ in measure(order(d, "full", u)):
            yield v


def run():
    os.environ["STATSEYE_OFFLINE"] = "1"
    a, b = archives()
    align(a, True)
    align(b, False)
    both = attach(a, b)
    result = dict(
        plan=checksum(HERE / "plan.md"),
        sources={k: checksum(W13 / (k + ".json")) for k in ("pooled", "transfer", "market")},
    )
    for name, d in (("older", a), ("recent", b), ("combined", both)):
        result[name] = {k: {str(u): one(d, k, u) for u in UNITS} for k in MODELS}
        for u, v in result[name]["full"].items():
            print(
                name,
                u,
                {s: [round(i[s]["net"], 2) for i in v["delays"].values()] for s in MEASURES},
                flush=True,
            )
    for group in ("week", "game"):
        draws, n = bootstrap(a, b, group, metrics)
        require(draws.shape == (20000, 30), "wrong family")
        alpha = 0.025 / draws.shape[1]
        cols = iter(draws.T)
        for u in UNITS:
            for delay in DELAYS:
                for method in MEASURES:
                    row = result["combined"]["full"][str(u)]["delays"][str(delay)][method]
                    dist = next(cols)
                    row[group] = dict(
                        n=n,
                        interval=np.quantile(dist, [0.025, 0.975]).tolist(),
                        simultaneous=np.quantile(dist, [alpha, 1 - alpha]).tolist(),
                    )
    save("archive", result)


if __name__ == "__main__":
    run()
