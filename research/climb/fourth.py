"""W594, part one: the shipped soccer settings on six leagues nothing here had seen, once.

    python -m research.climb.fourth score      # once
    python -m research.climb.fourth verify     # the same numbers again
"""

import json
import sys
from pathlib import Path

from . import data
from .base import adaptive
from .extra import enrich
from .fresh import told
from .model import forecasts, prepared
from .score import _numbers

HERE = Path(__file__).parent
RESULT = HERE / "results4.json"


def measure(key):
    first = json.loads((HERE / "frozen.json").read_text())
    with_eleven = json.loads((HERE / "frozen3.json").read_text())["settings"]["soccer"]
    parts, joined = {}, {}
    for league in data.MORE:
        rows = data.soccer(league, True, key)
        old = forecasts(prepared(rows), first["settings"]["soccer"])
        base = adaptive(rows, "E0")["price"]  # The league only picks the rules, all alike.
        joined[league] = enrich(rows, league)
        new = forecasts(prepared(rows), with_eleven)
        for i, m in enumerate(rows):
            if m.season < 2021:
                continue
            row = dict(event=m.event, league=league, season=m.season, late=False,
                       week=int((m.tip / 86400 + 3) // 7))
            for name, p in (("model", new[i].chances), ("first", old[i].chances),
                            ("adaptive", base[i]), ("close", m.close),
                            ("plain", first["frequencies"]["soccer"])):
                row[name] = data.logloss(p, data.outcome(m, 3))
            parts.setdefault(league, []).append(row)
    every = [r for rows in parts.values() for r in rows]
    return dict(all=told(every, 1), leagues={k: told(v, 1) for k, v in parts.items()},
                joined=joined)


def show(r):
    for k, g in ({"all": r["all"]} | r["leagues"]).items():
        print(f"{k:4s} {g['games']:5d}", {a: round(b, 4) for a, b in g["loss"].items()},
              {a: f"{b:.0%}" for a, b in g["captured"].items()},
              *(f"{a[3:]} {g[a]['delta']:+.4f} [{g[a]['interval'][0]:+.4f},"
                f" {g[a]['interval'][1]:+.4f}]" for a in ("vs_first", "vs_adaptive", "vs_close")))
    print(r["joined"])


if __name__ == "__main__":
    if sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W594")
        report = measure(data.KEY)
        RESULT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
        show(report)
    elif sys.argv[1] == "verify":
        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure(data.KEY)))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W594 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W594 count is not reproduced")
