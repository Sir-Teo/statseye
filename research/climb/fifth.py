"""W594, part two: freeze tennis tuned on 2011 to 2016, and score 2017 to March 2025 once.

    python -m research.climb.fifth freeze
    python -m research.climb.fifth score      # once
    python -m research.climb.fifth verify     # the same numbers again
"""

import hashlib
import json
import sys
from pathlib import Path

from . import data, decades
from .base import adaptive
from .fresh import told
from .model import forecasts, prepared
from .score import _numbers, interval
from .third import digests
from .tune import SHIPPED

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen5.json", HERE / "results5.json"
PICK, SAME = "old-priced", "old-again2"


def code():
    return digests(("data.py", "model.py", "extra.py", "lower.py", "decades.py", "fifth.py",
                    "extra.sha256", "plan4.md", "../../src/statseye/skill.py",
                    "../../src/statseye/recall.py"))


def freeze():
    if FROZEN.exists():
        raise SystemExit("already frozen")
    held = data.ROOT / "climb"
    read = lambda n: json.loads((held / f"{n}.json").read_text())  # noqa: E731
    FROZEN.write_text(json.dumps(dict(
        settings=read(PICK)["settings"], again=read(SAME)["settings"], code=code(),
        rating={t: read(f"decades-{t}") for t in ("atp", "wta")}), indent=1, sort_keys=True) + "\n")
    print(hashlib.sha256(FROZEN.read_bytes()).hexdigest())


def measure(key):
    body, parts = json.loads(FROZEN.read_text()), {}
    for tour in ("atp", "wta"):
        rows = decades.rated(tour, decades.load(tour, True, key)[0], body["rating"][tour])
        ready = prepared(rows)
        new, old, same = (forecasts(ready, v) for v in (
            body["settings"], SHIPPED["tennis"], body["again"]))
        base = adaptive(rows, tour)["price"]
        for i, m in enumerate(rows):
            if m.tip < decades.SEALED or m.close is None:
                continue
            year = decades.datetime.fromtimestamp(m.tip, decades.UTC).year
            row = dict(event=m.event, league=tour, season=year, late=False,
                       week=int((m.tip / 86400 + 3) // 7))
            for name, p in (("model", new[i].chances), ("first", old[i].chances),
                            ("again", same[i].chances), ("adaptive", base[i]),
                            ("close", m.close), ("plain", (0.5, 0.5))):
                row[name] = data.logloss(p, data.outcome(m, 2))
            parts.setdefault(tour, []).append(row)
    every = [r for rows in parts.values() for r in rows]
    n = len(every)
    return dict(
        all=told(every, 1), tours={k: told(v, 1) for k, v in parts.items()},
        years={str(y): told([r for r in every if r["season"] == y], 1)
               for y in sorted({r["season"] for r in every})},
        again=dict(loss=sum(r["again"] for r in every) / n,
                   delta=sum(r["model"] - r["again"] for r in every) / n,
                   interval=interval(every, "model", "again", family=1)))


def show(r):
    for k, g in ({"all": r["all"]} | r["tours"] | r["years"]).items():
        print(f"{k:4s} {g['games']:5d}", {a: round(b, 4) for a, b in g["loss"].items()},
              {a: f"{b:.0%}" for a, b in g["captured"].items()},
              *(f"{a[3:]} {g[a]['delta']:+.4f} [{g[a]['interval'][0]:+.4f},"
                f" {g[a]['interval'][1]:+.4f}]" for a in ("vs_first", "vs_adaptive", "vs_close")))
    print("equal search", r["again"])


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "freeze":
        freeze()
    elif what == "score":
        if RESULT.exists():
            raise SystemExit("these matches were already scored for W594")
        if json.loads(FROZEN.read_text())["code"] != code():
            raise SystemExit("the code changed after the freeze")
        report = measure(data.KEY)
        RESULT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
        show(report)
    elif what == "verify":
        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure(data.KEY)))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W594 tennis count", worst)
        if worst > 1e-9:
            raise SystemExit("the W594 tennis count is not reproduced")
