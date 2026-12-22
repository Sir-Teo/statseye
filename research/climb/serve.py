"""W610: an opening tennis price moved towards the shipped filter."""

import json
import sys
from pathlib import Path

import numpy as np

from statseye.refresh import edge

from . import data
from .blend import interval
from .market import fit, loss
from .model import forecasts, prepared

HERE = Path(__file__).parent


def games(tour, key=None):
    """Priced matches: the filter, the opening and closing edge, what came, and the week."""
    v = json.loads((HERE / "frozen2.json").read_text())["settings"]["tennis"]
    rows = data.tennis(tour, key is not None, key)
    out = []
    for m, f in zip(rows, forecasts(prepared(rows), v), strict=True):
        if "open" in m.measures and m.close is not None:
            out.append((edge(f.chances), m.measures["open"], edge(m.close), float(m.margin > 0),
                        m.tip, int((m.tip / 86400 + 3) // 7)))
    return np.array(out)


if __name__ == "__main__":
    if sys.argv[1] == "tune":
        g = games("atp")
        g = g[g[:, 4] >= data.HALF]
        half = np.median(g[:, 4])
        parts = g[:, 4] < half
        for name, a, b in (("fitted early, used late", parts, ~parts),
                           ("fitted late, used early", ~parts, parts)):
            f, o, _, y, *_ = g[a].T
            both, one = fit(np.c_[o, f - o], y), fit(o[:, None], y)
            f, o, c, y, _, w = g[b].T
            lost = {"moved": loss(np.c_[o, f - o] @ both[0], y), "open": loss(o * one[0][0], y),
                    "open as it is": loss(o, y), "filter": loss(f, y), "close": loss(c, y)}
            d = lost["moved"] - lost["open"]
            week = [(None, None, None, ("atp", 2025, x)) for x in w]
            print(name, len(y), {k: round(x.mean(), 5) for k, x in lost.items()}, "weights",
                  both[0].round(2), "se", both[1].round(2), "moved less open", round(d.mean(), 5),
                  [round(x, 5) for x in interval(week, d)])
        f, o, c, y, *_ = g.T
        print("all", len(y), "share of the move", round(float(((c - o) @ (f - o)) / ((f - o) @ (f - o))), 3),
              "move told", round(1 - float(((c - o - (f - o) * ((c - o) @ (f - o)) / ((f - o) @ (f - o))) ** 2).sum()
                                           / ((c - o) ** 2).sum()), 3))
