"""W597: the shipped NBA settings with the last injury report, on 2026-27 games, once.

    python -m research.climb.late score      # once
    python -m research.climb.late verify     # the same numbers again
"""

import json
import sys
from pathlib import Path

import numpy as np

from . import data
from .blend import interval
from .model import forecasts
from .rotation import attach
from .score import _numbers

HERE = Path(__file__).parent
RESULT = HERE / "results8.json"


def measure(key, kept=lambda m: m.season == 2027):
    v = json.loads((HERE / "frozen.json").read_text())["settings"]["nba"]
    early, late = (attach(True, key, late=s) for s in (1800, 600))
    one, two = forecasts(early, v), forecasts(late, v)
    at = [i for i, m in enumerate(early) if kept(m) and m.close is not None]
    held = [(None, None, None, ("nba", early[i].season, int((early[i].tip / 86400 + 3) // 7)))
            for i in at]
    y = [data.outcome(early[i], 2) for i in at]
    line = np.array([early[i].line for i in at])
    mean = [np.array([f[i].mean for i in at]) for f in (one, two)]
    loss = [np.array([data.logloss(p, o) for p, o in zip(ps, y, strict=True)]) for ps in (
        [one[i].chances for i in at], [two[i].chances for i in at], [early[i].close for i in at])]
    far = [(x - line) ** 2 for x in mean]
    told = lambda d: dict(delta=float(d.mean()), interval=interval(held, d))  # noqa: E731
    return dict(games=len(at), moved=int((abs(mean[0] - mean[1]) > 0.3).sum()),
                loss={k: float(x.mean()) for k, x in zip(("30", "10", "close"), loss, strict=True)},
                points_from_line={k: float(np.sqrt(x.mean()))
                                  for k, x in zip(("30", "10"), far, strict=True)},
                late_vs_early=told(loss[1] - loss[0]), late_vs_close=told(loss[1] - loss[2]),
                squared_distance=told(far[1] - far[0]))


if __name__ == "__main__":
    if sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W597")
        report = measure(data.KEY)
        RESULT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
        print(json.dumps(report, indent=1))
    elif sys.argv[1] == "verify":
        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure(data.KEY)))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W597 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W597 count is not reproduced")
