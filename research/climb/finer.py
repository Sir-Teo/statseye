"""W613: the finer facts of W608, judged by the closing price as well as by who won.

The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at "www.retrosheet.org".

W608 found arms and bats, rest, bullpen work, runs allowed and fielding worth .0001 by results
alone. W612 showed that a closing price is a far better judge, so they are asked again.
"""

import json
import os
import sys
from pathlib import Path

import numpy as np

from statseye.refresh import edge

from . import data, depth, diamond
from .blend import interval
from .market import loss

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen18.json", HERE / "results20.json"
NEAR = range(2023, 2026)
STATE = {}
SHIPPED = json.loads((HERE / "frozen17.json").read_text())["mlb prices"]
STEPS = {"again": SHIPPED, "better": SHIPPED | depth.BETTER,
         "full": SHIPPED | depth.BETTER | depth.REST | depth.RUNS}


def setup():
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    STATE["came"], STATE["near"] = depth.games(depth.TUNED), depth.games(NEAR, data.KEY)
    STATE["known"] = {e: r["close"] for e, r in diamond.priced(STATE["near"]).items()}


def apart(v):
    """How far from the closing chance, game by game, without and with past prices."""
    known, out = STATE["known"], []
    lines = {e: edge(c) * v["out"] * diamond.SCALE for e, c in known.items()}
    for taught in (None, lines):
        told = depth.run(STATE["near"], v, taught)
        p, q = np.array([(f.home, known[g["event"]][-1]) for g, f in zip(
            STATE["near"], told, strict=True) if g["event"] in known]).T
        p = p.clip(1e-9, 1 - 1e-9)
        out.append(q * np.log(q / p) + (1 - q) * np.log((1 - q) / (1 - p)))
    return out


def score(v):
    try:
        win, three = diamond.losses(STATE["came"], depth.run(STATE["came"], v))
        far = apart(v)
    except (ValueError, ZeroDivisionError, OverflowError, FloatingPointError):
        return 9.0, 9.0, {}
    late = np.array([g["season"] != "2014" for g in STATE["came"]])
    n, a, b = len(far[0]) // 2, float(far[0].mean()), float(far[1].mean())
    three = float(three[late].mean())
    return three + (a + b) / 2, float(win[late].mean()), {
        "three": three, "far": a, "far with prices": b, "far, spring": float(far[0][:n].mean()),
        "far, autumn": float(far[0][n:].mean())}


def tell(rows, first):
    v = {"shipped": SHIPPED} | json.loads(FROZEN.read_text())
    held = [i for i, g in enumerate(rows) if int(g["season"]) >= first]
    y = np.array([float(rows[i]["margin"] > 0) for i in held])
    lost = {k: loss(np.array([edge(f.chances) for f in depth.run(rows, x)])[held], y)
            for k, x in v.items()}
    rate = float(np.mean([g["margin"] > 0 for g in depth.games(depth.TUNED)]))
    lost["plain"] = loss(np.full(len(y), data.norm.inv_cdf(rate)), y)
    season = np.array([rows[i]["season"] for i in held])
    weeks = [(None, None, None, ("mlb", rows[i]["season"], int((rows[i]["at"] / 86400 + 3) // 7)))
             for i in held]

    def less(a, b):
        d = lost[a] - lost[b]
        return dict(delta=float(d.mean()), interval=interval(weeks, d, level=0.975),
                    seasons={k: float(d[season == k].mean()) for k in sorted(set(season))})

    return dict(games=len(held), loss={k: float(x.mean()) for k, x in lost.items()},
                full_vs_shipped=less("full", "shipped"), full_vs_again=less("full", "again"),
                again_vs_shipped=less("again", "shipped"), full_vs_plain=less("full", "plain"))


def measure():
    return {"1961-79": tell(depth.games(depth.OLD, data.KEY), 1961),
            "1981-94, looked at": tell(depth.games(depth.HELD, data.KEY), 1981),
            "2026, looked at": tell(depth.games(range(2023, 2027), data.KEY), 2026)}


if __name__ == "__main__":
    if sys.argv[1] == "tune":
        path = Path(".data/climb/finer.json")
        kept = json.loads(path.read_text()) if path.exists() else {}
        for name in sys.argv[2:]:
            tried = [diamond.search(STEPS[name], s, setup=setup, score=score, fixed=("home",))
                     for s in (0, 1)]
            v, best = min(tried, key=lambda x: x[1][0])
            kept[name] = dict(settings=v, objective=best[0], win=best[1], each=best[2])
            path.write_text(json.dumps(kept, indent=1))
            print(name, [round(x[1][0], 5) for x in tried], "win", round(best[1], 5),
                  {k: round(x, 5) for k, x in best[2].items()},
                  {k: round(x, 3) for k, x in v.items()}, flush=True)
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        kept = json.loads(Path(".data/climb/finer.json").read_text())
        FROZEN.write_text(json.dumps({k: kept[k]["settings"] for k in ("again", "full")}, indent=1,
                                     sort_keys=True) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W613")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for name, r in body.items():
            print(name, r["games"], {k: round(x, 5) for k, x in r["loss"].items()})
            for k in r:
                if "_vs_" in k:
                    print("  ", k, round(r[k]["delta"], 5), [round(x, 5) for x in r[k]["interval"]],
                          "better in", sum(x < 0 for x in r[k]["seasons"].values()), "of",
                          len(r[k]["seasons"]))
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W613 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W613 count is not reproduced")
