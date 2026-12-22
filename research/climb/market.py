"""W606: baseball against ten seasons of prices.

The filter that ships for baseball, taught past closing prices as well, beside the opening and
the closing price of the same games. Two questions: does it bring an opening price up to date,
and does it know anything the closing price does not.

The prices are for research only, see ``books.py``. No setting that ships is fitted on them.
"""

import json
import sys
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

import numpy as np

from statseye.presets import preset
from statseye.refresh import edge

from . import data, diamond
from .blend import interval
from .books import match

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen15.json", HERE / "results17.json"
FITTED = range(2015, 2022)
HELD = (2008, range(2011, 2015)), (2020, range(2025, 2026))
"""Seasons the search for the settings did not score, each with where its history starts."""
SHIPPED = json.loads((HERE / "frozen12.json").read_text())["all"] | {"home": 0.09}


def games(first, seasons, line=None):
    """Each priced game of ``seasons``: the filter, the opening and closing edge, what came."""
    rows = diamond.games(range(first, seasons[-1] + 1), data.KEY)
    known = match(rows)
    if seasons[-1] == 2025:
        known = {e: (r["early"][1], r["close"][1]) for e, r in diamond.priced(rows).items()}
    lines = {e: edge((1 - c, c)) * SHIPPED["out"] * diamond.SCALE for e, (_, c) in known.items()}
    kept = diamond.settings
    if line:
        diamond.settings = lambda v: replace(kept(v), line=line)
    try:
        told = diamond.run(rows, SHIPPED, lines if line != 0 else None)
    finally:
        diamond.settings = kept
    out = [(edge(f.chances), edge((1 - known[g["event"]][0], known[g["event"]][0])),
            edge((1 - known[g["event"]][1], known[g["event"]][1])), float(g["margin"] > 0),
            int(g["season"]), int((g["at"] / 86400 + 3) // 7))
           for g, f in zip(rows, told, strict=True)
           if int(g["season"]) in seasons and g["event"] in known]
    return np.array(out)


def loss(z, y):
    p = np.clip([data.norm.cdf(v) for v in z], 1e-9, 1 - 1e-9)
    return -np.log(np.where(y > 0, p, 1 - p))


def fit(x, y, rounds=30):
    """Probit weights by Newton's method, with no constant. Also their standard errors."""
    w = np.zeros(x.shape[1])
    for _ in range(rounds):
        z = x @ w
        p = np.clip([data.norm.cdf(v) for v in z], 1e-9, 1 - 1e-9)
        d = np.exp(-(z**2) / 2) / np.sqrt(2 * np.pi)
        info = (x * (d**2 / (p * (1 - p)))[:, None]).T @ x
        w = w + np.linalg.solve(info, x.T @ (d * (y - p) / (p * (1 - p))))
    return w, np.sqrt(np.diag(np.linalg.inv(info)))


def measure():
    g = np.concatenate([games(*h) for h in HELD])
    v, (f, o, c, y, season, week) = json.loads(FROZEN.read_text()), g.T
    told = {"filter": f, "open": v["open"][0] * o, "close": v["close"][0] * c, "open as it is": o,
            "close as it is": c, "refreshed": np.c_[o, f - o] @ v["refreshed"],
            "mixed": np.c_[c, f - c] @ v["mixed"]}
    lost = {k: loss(z, y) for k, z in told.items()}
    lost["plain"] = loss(np.full(len(y), data.norm.inv_cdf(0.5324)), y)  # Home wins, 2014 to 2024.
    weeks = [(None, None, None, ("mlb", int(a), int(b))) for a, b in zip(season, week, strict=True)]
    tell = lambda a, b: dict(delta=float((lost[a] - lost[b]).mean()),  # noqa: E731
                             interval=interval(weeks, lost[a] - lost[b]))
    # What the filter adds to the closing price, fitted on these games. Whole weeks resampled.
    rng, x = np.random.default_rng(606), np.c_[c, f - c]
    blocks = defaultdict(list)
    for i, w in enumerate(week):
        blocks[w].append(i)
    blocks = [np.array(b) for b in blocks.values()]
    drawn = []
    for _ in range(400):
        i = np.concatenate([blocks[j] for j in rng.integers(len(blocks), size=len(blocks))])
        drawn.append(fit(x[i], y[i], 8)[0][1])
    return dict(
        games=len(y), loss={k: float(z.mean()) for k, z in lost.items()},
        refreshed_vs_open=tell("refreshed", "open"), mixed_vs_close=tell("mixed", "close"),
        filter_vs_open=tell("filter", "open as it is"),
        filter_vs_close=tell("filter", "close as it is"),
        refreshed_vs_close=tell("refreshed", "close"),
        weight_beside_close=dict(value=float(fit(x, y)[0][1]),
                                 interval=np.quantile(drawn, (0.025, 0.975)).tolist()),
        move_told=float(1 - np.mean((c - told["refreshed"]) ** 2) / np.mean((c - told["open"]) ** 2)),
        seasons={str(int(s)): {k: float(lost[k][season == s].mean()) for k in (
            "filter", "open as it is", "close as it is")} for s in sorted(set(season))})


if __name__ == "__main__":
    assert preset("mlb") == diamond.settings(SHIPPED)
    if sys.argv[1] == "tune":
        for line in (None,):
            g = games(2012, FITTED, line)
            f, o, c, y = g[:, 0], g[:, 1], g[:, 2], g[:, 3]
            print("line", line or 0.155, len(g), {k: round(loss(z, y).mean(), 5) for k, z in (
                ("filter", f), ("open", o), ("close", c))}, "rms from close",
                round(float(np.sqrt(((f - c) ** 2).mean())), 4), "open", round(
                    float(np.sqrt(((o - c) ** 2).mean())), 4))
            w, se = fit(np.c_[c, f - c], y)
            print("   close and filter", w.round(3), "se", se.round(3))
            w, se = fit(np.c_[o, f - o], y)
            print("   open and filter", w.round(3), "se", se.round(3), "share of the move",
                  round(float(((c - o) @ (f - o)) / ((f - o) @ (f - o))), 3))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        f, o, c, y = games(2012, FITTED)[:, :4].T
        FROZEN.write_text(json.dumps(dict(
            refreshed=fit(np.c_[o, f - o], y)[0].tolist(), open=fit(o[:, None], y)[0].tolist(),
            mixed=fit(np.c_[c, f - c], y)[0].tolist(), close=fit(c[:, None], y)[0].tolist()),
            indent=1) + "\n")
        print(FROZEN.read_text())
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W606")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print(json.dumps(body, indent=1))
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W606 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W606 count is not reproduced")
