"""W596: does the filter know anything the closing price does not?

The gap is measured in the units of the closing chance's own normal score. One number for each
sport says how far to move from the price towards the filter. Zero means the price has it all.
"""

import json
from math import log
from pathlib import Path

import numpy as np

from . import data
from .model import forecasts

HERE = Path(__file__).parent
CUT = 1e-6


def score(p):
    return data.norm.inv_cdf(min(1 - CUT, max(CUT, p)))


def cuts(p):
    """Normal scores of the chances that the away side at most wins, and at most draws."""
    return [score(sum(p[:i])) for i in range(1, len(p))]


def moved(close, model, w):
    """The closing chances moved a share ``w`` of the way to the filter's."""
    if w == 0:
        # The control must retain even a price below the normal-score cutoff.
        return tuple(close)
    c, q = cuts(close), cuts(model)
    if len(c) == 1:
        at = [data.norm.cdf(c[0] + w * (q[0] - c[0]))]
    else:  # Only the gap in strength moves. How wide a draw is stays the price's.
        step = w * ((q[0] + q[1]) - (c[0] + c[1])) / 2
        at = [data.norm.cdf(x + step) for x in c]
    edges = [0.0, *at, 1.0]
    return tuple(b - a for a, b in zip(edges, edges[1:], strict=False))


def pairs(rows, settings, kept):
    """Closing chances, the filter's, what came, and the week, for each game kept."""
    return [(m.close, f.chances, data.outcome(m, len(m.close)), (m.league, m.season,
             int((m.tip / 86400 + 3) // 7)))
            for m, f in zip(rows, forecasts(rows, settings), strict=True)
            if kept(m) and m.close is not None]


def gain(held, w):
    """Loss of the blend less that of the price, game by game."""
    return np.array([log(max(1e-12, c[y])) - log(max(1e-12, moved(c, q, w)[y]))
                     for c, q, y, _ in held])


def interval(held, d, draws=4000, seed=596, level=0.95):
    weeks = {}
    for (*_, week), x in zip(held, d, strict=True):
        s = weeks.setdefault(week[:2], {}).setdefault(week[2], [0, 0.0])
        s[0] += 1
        s[1] += x
    rng, total = np.random.default_rng(seed), np.zeros((draws, 2))
    for of in weeks.values():
        x = np.array(list(of.values()))
        total += rng.multinomial(len(x), np.full(len(x), 1 / len(x)), size=draws) @ x
    return [float(v) for v in np.quantile(
        total[:, 1] / total[:, 0], [(1 - level) / 2, (1 + level) / 2] if level != 0.95 else [0.025, 0.975])]


def best(held):
    grid = np.arange(-0.3, 0.81, 0.02)
    loss = [gain(held, w).mean() for w in grid]
    return float(grid[int(np.argmin(loss))])


def stretched(close, k):
    """The price made bolder or shyer by itself, as a control that knows nothing new."""
    c = cuts(close)
    mid = sum(c) / len(c)
    edges = [0.0, *(data.norm.cdf(x + k * mid) for x in c), 1.0]
    return tuple(b - a for a, b in zip(edges, edges[1:], strict=False))


def control(held, k):
    return np.array([log(max(1e-12, c[y])) - log(max(1e-12, stretched(c, k)[y]))
                     for c, _, y, _ in held])


def both(close, model, k, w):
    """The price corrected for its own lean, and then moved towards the filter."""
    return moved(stretched(close, k), model, w)


def losses(held, k, w):
    return np.array([-log(max(1e-12, both(c, q, k, w)[y])) for c, q, y, _ in held])


def fit(held):
    """The best correction by itself, and the best correction and share together."""
    ks, ws = np.arange(-0.1, 0.201, 0.01), np.arange(0, 0.51, 0.025)
    alone = min(ks, key=lambda k: losses(held, k, 0.0).mean())
    k, w = min(((k, w) for k in np.arange(-0.1, 0.201, 0.02) for w in ws),
               key=lambda v: losses(held, *v).mean())
    return dict(alone=float(alone), k=float(k), w=float(w))


def sets(which, key=None):
    """Games of each sport: those tuned on, or with the key those held out."""
    from . import decades
    from .extra import enrich
    from .fifth import FROZEN as TENNIS
    from .rotation import attach

    read = lambda n: json.loads((HERE / n).read_text())  # noqa: E731
    first, eleven, late = (read("frozen.json")["settings"],
                           read("frozen3.json")["settings"]["soccer"], read(TENNIS.name))
    held = which == "held"
    out = {"tennis": [], "soccer": []}
    for t in ("atp", "wta"):
        rows = decades.rated(t, decades.load(t, held, key)[0], late["rating"][t])
        out["tennis"] += pairs(rows, late["settings"], (lambda m: m.tip >= decades.SEALED) if held
                               else lambda m, t=t: data.scored(m, t + "-old"))
    for k in ("I1", "SP1", *data.MORE) if held else ("D1", "E0", "F1"):
        rows = data.soccer(k, held, key)
        enrich(rows, k)
        out["soccer"] += pairs(rows, eleven, lambda m: m.season >= (2021 if held else 2022))
    out["nba"] = pairs(attach(held, key), first["nba"], (
        lambda m: 2018 <= m.season <= 2023 or m.season == 2027) if held
        else lambda m: data.scored(m, "nba"))
    out["nfl"] = pairs(data.nfl(held, key), first["nfl"], (
        lambda m: m.season <= 2014 or m.season == 2026) if held
        else lambda m: data.scored(m, "nfl"))
    return out


def measure(key):
    shares, out = json.loads(FROZEN.read_text())["shares"], {}
    for sport, held in sets("held", key).items():
        v = shares[sport]
        price, lean, mix = (losses(held, *x) for x in ((0, 0), (v["alone"], 0), (v["k"], v["w"])))
        out[sport] = dict(games=len(held), price=float(price.mean()), corrected=float(lean.mean()),
                          blend=float(mix.mean()), **{n: dict(
                              delta=float(d.mean()), interval=interval(held, d))
                              for n, d in (("blend_vs_corrected", mix - lean),
                                           ("blend_vs_price", mix - price),
                                           ("corrected_vs_price", lean - price))})
    return out


FROZEN, RESULT = HERE / "frozen7.json", HERE / "results7.json"

if __name__ == "__main__":
    import sys

    if sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        shares = {k: fit(v) for k, v in sets("tuned").items()}
        FROZEN.write_text(json.dumps(dict(shares=shares), indent=1, sort_keys=True) + "\n")
        print(shares)
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W596")
        report = measure(data.KEY)
        RESULT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
        for k, r in report.items():
            print(k, {a: round(b, 5) if isinstance(b, float) else b if isinstance(b, int) else (
                round(b["delta"], 5), [round(x, 5) for x in b["interval"]]) for a, b in r.items()})
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure(data.KEY)))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W596 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W596 count is not reproduced")
