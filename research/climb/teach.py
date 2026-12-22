"""W612: the closing price as a teacher, in ice hockey and baseball.

Who won tells little about how good a forecast was. A closing price tells far more. The shipped
settings of both sports were chosen by who won. Here they are chosen by that and by how near the
filter comes to the closing price, with prices from an openly licensed source (CC BY 4.0). The
filter still never sees the price of the game it forecasts.

The baseball information used here was obtained free of charge from and is copyrighted by
Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
"""

import json
import os
import sys
from pathlib import Path

import numpy as np

from statseye.refresh import edge

from . import data, depth, diamond, rink, starters
from .blend import interval
from .market import loss

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen17.json", HERE / "results19.json"
SHIPPED = {"nhl": json.loads((HERE / "frozen13.json").read_text())["skaters"],
           "mlb": json.loads((HERE / "frozen12.json").read_text())["all"] | {"home": 0.09}}
CAME = {"nhl": (range(2010, 2020), 2012), "mlb": (range(2014, 2025), 2015)}
"""Seasons told by who won, the first ones to warm up, and the first that counts."""
NEAR = {"nhl": range(2024, 2028), "mlb": range(2023, 2026)}
"""Seasons to warm up on, then those with prices."""
SPORT, STATE = {"nhl": rink, "mlb": diamond}, {}


def ready(sport):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    m = SPORT[sport]
    rows = m.games(NEAR[sport], data.KEY)
    known = starters.priced("nhl", rows) if sport == "nhl" else diamond.priced(rows)
    STATE.update(sport=sport, came=m.games(CAME[sport][0]), near=rows,
                 known={e: r["close"] for e, r in known.items()})


def nearness(v):
    """Loss on the closing chance less the least there can be, without and with past prices."""
    m, out = SPORT[STATE["sport"]], []
    lines = {e: edge(c) * v["out"] * m.SCALE for e, c in STATE["known"].items()}
    for taught in (None, lines):
        told = m.run(STATE["near"], v, taught)
        pairs = [(f.home, STATE["known"][g["event"]][-1], g["season"])
                 for g, f in zip(STATE["near"], told, strict=True) if g["event"] in STATE["known"]]
        p, q = np.array([x[:2] for x in pairs]).T
        p = p.clip(1e-9, 1 - 1e-9)
        out.append(q * np.log(q / p) + (1 - q) * np.log((1 - q) / (1 - p)))
    return out


def came(v):
    m, (_, first) = SPORT[STATE["sport"]], CAME[STATE["sport"]]
    win, three = diamond.losses(STATE["came"], m.run(STATE["came"], v))
    late = np.array([int(g["season"]) >= first for g in STATE["came"]])
    return float(three[late].mean()), float(win[late].mean())


def score(v):
    try:
        three, win = came(v)
        a, b = (float(x.mean()) for x in nearness(v))
    except (ValueError, ZeroDivisionError, OverflowError, FloatingPointError):
        return 9.0, 9.0, {}
    return three + (a + b) / 2, win, {"three": three, "far": a, "far with prices": b}


def results(v):
    """The control: the same search, told only by who won."""
    _, win, each = score(v)
    return each.get("three", 9.0), win, each


def tell(sport, rows, first):
    """Loss on who won for the shipped settings, the control and the new ones."""
    v, m = json.loads(FROZEN.read_text()), SPORT[sport]
    late = np.array([int(g["season"]) >= first for g in rows])
    y = np.array([float(g["margin"] > 0) for g in rows])
    of = {"shipped": SHIPPED[sport], "results": v[f"{sport} results"], "prices": v[f"{sport} prices"]}
    lost = {k: loss(np.array([edge(f.chances) for f in m.run(rows, x)]), y)[late] for k, x in of.items()}
    rate = float(np.mean([g["margin"] > 0 for g in m.games(CAME[sport][0])]))
    lost["plain"] = loss(np.full(len(y), data.norm.inv_cdf(rate)), y)[late]
    held = [g for g, x in zip(rows, late, strict=True) if x]
    weeks = [(None, None, None, (sport, g["season"], int((g["at"] / 86400 + 3) // 7))) for g in held]
    season = np.array([g["season"] for g in held])
    out = dict(games=len(held), loss={k: float(x.mean()) for k, x in lost.items()})
    for b in ("shipped", "results", "plain"):
        d = lost["prices"] - lost[b]
        out[f"prices_vs_{b}"] = dict(delta=float(d.mean()), interval=interval(weeks, d, level=0.975))
    d = lost["prices"] - lost["shipped"]
    return out | dict(seasons={k: float(d[season == k].mean()) for k in sorted(set(season))})


def measure():
    return {"mlb 1981-94": tell("mlb", depth.games(depth.HELD, data.KEY), 1981),
            "nhl 2020-25": tell("nhl", rink.games(range(2010, 2026), data.KEY), 2020),
            "mlb 2026, looked at": tell("mlb", diamond.games(range(2023, 2027), data.KEY), 2026)}


if __name__ == "__main__":
    if sys.argv[1] == "tune":
        import functools

        path = Path(".data/climb/teach.json")
        kept = json.loads(path.read_text()) if path.exists() else {}
        for sport in sys.argv[2:]:
            ready(sport)
            print(sport, "priced", len(STATE["known"]), "shipped",
                  [round(x, 5) if isinstance(x, float) else x for x in score(SHIPPED[sport])], flush=True)
            for name, count in (("results", results), ("prices", score)):
                tried = [diamond.search(SHIPPED[sport], s, setup=functools.partial(ready, sport),
                                        score=count, fixed=("home",)) for s in (0, 1)]
                v, best = min(tried, key=lambda x: x[1][0])
                kept[f"{sport} {name}"] = dict(settings=v, objective=best[0], win=best[1], each=best[2])
                path.write_text(json.dumps(kept, indent=1))
                print(sport, name, [round(x[1][0], 5) for x in tried], "win", round(best[1], 5),
                      {k: round(x, 5) for k, x in best[2].items()},
                      {k: round(x, 3) for k, x in v.items()}, flush=True)
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        kept = json.loads(Path(".data/climb/teach.json").read_text())
        FROZEN.write_text(json.dumps({k: x["settings"] for k, x in kept.items()}, indent=1,
                                     sort_keys=True) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W612")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print(json.dumps(body, indent=1))
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W612 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W612 count is not reproduced")
