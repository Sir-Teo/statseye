"""W621: does the filter know where an opening line will go? College football, scores only.

The lines are for research only, as in ``college.py``, and nothing fitted on them ships.
"""

import json
import sys
from pathlib import Path

import numpy as np

from statseye.adapt import fit, replay
from statseye.skill import Settings

from .blend import interval
from .college import HELD, SEALED, history, loss
from .market import fit as weigh

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen25.json", HERE / "results27.json"


def openings(last, settings, seasons):
    """Each game with an opening and a closing spread: ours, those two, and what came."""
    past, known = history(last)
    out = []
    for g, f in replay([g._replace(line=None) for g in past], settings)[0]:
        at = known.get(g.contest.event, {})
        if int(g.contest.season) in seasons and "open spread" in at and "close spread" in at:
            out.append((f.mean, at["open spread"], at["close spread"], g.margin, int(g.contest.season),
                        int((g.contest.at / 86400 + 3) // 7)))
    return np.array(out).T


def measure():
    held = json.loads(FROZEN.read_text())
    ours, first, close, margin, season, week = openings(HELD[-1], Settings.from_dict(held["filter"]), HELD)
    weeks = [(None, None, None, ("cfb", int(a), int(b))) for a, b in zip(season, week, strict=True)]
    moved = first + held["share"] * (ours - first)
    lost = {k: loss(held["weight"] * x / held["sd"], margin)
            for k, x in (("opening", first), ("moved", moved), ("closing", close), ("ours", ours))}

    def told(d, level=0.95):
        return dict(delta=float(d.mean()), interval=interval(weeks, d, level=level),
                    seasons={str(int(y)): float(d[season == y].mean()) for y in sorted(set(season))})

    gap, went = ours - first, close - first
    apart = np.abs(gap) >= 3
    return dict(
        games=len(margin), loss={k: float(x.mean()) for k, x in lost.items()},
        first=told((close - moved) ** 2 - went**2, 0.975),
        second=told(lost["moved"] - lost["opening"], 0.975),
        looked_at=dict(
            moved_less_closing=told(lost["moved"] - lost["closing"]),
            opening_less_closing=told(lost["opening"] - lost["closing"]),
            squared_miss_of_the_margin=told((margin - moved) ** 2 - (margin - first) ** 2),
            move_per_point=float(gap @ went / (gap @ gap)),
            apart_by_three=dict(games=int(apart.sum()), moved=int((went[apart] != 0).sum()),
                                our_way=int((went[apart] * gap[apart] > 0).sum()))))


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        past = [g._replace(line=None) for g in history(SEALED - 1)[0]]
        early = fit([g for g in past if int(g.contest.season) < 2012]).settings
        ours, first, close, margin, *_ = openings(SEALED - 1, early, range(2012, SEALED))
        gap, sd = ours - first, float(np.std(margin - first))
        body = dict(sd=sd, share=float(gap @ (close - first) / (gap @ gap)),
                    weight=float(weigh((first / sd)[:, None], (margin > 0).astype(float))[0][0]),
                    filter=fit(past).settings.to_dict())
        FROZEN.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print(len(margin), {k: v for k, v in body.items() if k != "filter"})
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these openings were already scored for W621")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print(json.dumps(body, indent=1))
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W621 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W621 count is not reproduced")
