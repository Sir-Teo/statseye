"""W593: freeze the settings that use new information, and score the reused hold-out once.

    python -m research.climb.third freeze
    python -m research.climb.third score      # once
    python -m research.climb.third verify     # the same numbers again
"""

import hashlib
import json
import sys
from math import sqrt
from pathlib import Path

import numpy as np

from . import data
from .base import adaptive
from .extra import enrich
from .fresh import games as opened
from .fresh import told
from .model import forecasts, prepared
from .score import SPORT, _numbers
from .tune import SHIPPED

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen3.json", HERE / "results3.json"
PICKS = {"soccer": "soccer-both", "tennis": "atp-all"}
LEAGUES = ("D1", "E0", "F1", "I1", "SP1", "atp", "wta")


def held_out(m, league):
    if league == "atp":
        return m.tip < data.HALF and m.tip >= data.HALF - 91 * 86400
    if league == "wta":
        return m.tip >= data.HALF - 91 * 86400
    return m.season == 2021 or (league in ("I1", "SP1") and m.season >= 2022)


def digests(names):
    return {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in names}


def code():
    return digests(("data.py", "model.py", "extra.py", "lower.py", "third.py", "fresh.py",
                    "extra.sha256", "plan3.md", "../../src/statseye/skill.py"))


def freeze():
    if FROZEN.exists():
        raise SystemExit("already frozen")
    held = data.ROOT / "climb"
    tuned = {k: json.loads((held / f"{n}.json").read_text())["settings"] for k, n in PICKS.items()}
    v, total, n = tuned["soccer"], 0.0, 0
    for k in ("D1", "E0", "F1"):
        rows = data.soccer(k)
        enrich(rows, k)
        for m, f in zip(rows, forecasts(rows, v), strict=True):
            if data.scored(m, k):
                total += (m.margin - f.mean) ** 2 - f.doubt**2
                n += 1
    v["stray"] = sqrt(total / n) / v["scale"]
    body = dict(settings=tuned, code=code(), lower={
        t: json.loads((held / f"lower-{t}.json").read_text()) for t in ("atp", "wta")})
    FROZEN.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    print(hashlib.sha256(FROZEN.read_bytes()).hexdigest())


def measure(key):
    body = json.loads(FROZEN.read_text())
    freq = json.loads((HERE / "frozen.json").read_text())["frequencies"]
    groups, joined = {}, {}
    for league in LEAGUES:
        sport = SPORT[league]
        rows = opened(league, key)
        old, base = forecasts(prepared(rows), SHIPPED[sport]), adaptive(rows, league)["price"]
        joined[league] = {k: v for k, v in enrich(rows, league).items() if k != "names"}
        new = forecasts(prepared(rows), body["settings"][sport])
        for i, m in enumerate(rows):
            if not held_out(m, league) or m.close is None:
                continue
            y = data.outcome(m, len(m.close))
            row = dict(event=m.event, league=league, season=m.season, late=False,
                       week=int((m.tip / 86400 + 3) // 7))
            for name, p in (("model", new[i].chances), ("first", old[i].chances),
                            ("adaptive", base[i]), ("close", m.close), ("plain", freq[sport])):
                row[name] = data.logloss(p, y)
            groups.setdefault(sport, []).append(row)
    parts = {}
    for rows in groups.values():
        for r in rows:
            spring = r["league"] in ("atp", "wta") or r["season"] == 2021
            parts.setdefault(f"{r['league']}{' 2021' if spring and r['season'] == 2021 else ''}",
                             []).append(r)
    return dict(sports={k: told(v, 2) for k, v in groups.items()},
                parts={k: told(v, 1) for k, v in sorted(parts.items())}, joined=joined)


def show(r):
    for k, g in (r["sports"] | r["parts"]).items():
        print(f"{k:9s} {g['games']:5d}", {a: round(b, 4) for a, b in g["loss"].items()},
              {a: f"{b:.0%}" for a, b in g["captured"].items()},
              *(f"{a[3:]} {g[a]['delta']:+.4f} {np.round(g[a]['interval'], 4).tolist()}"
                for a in ("vs_first", "vs_close")))
    print(r["joined"])


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "freeze":
        freeze()
    elif what == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W593")
        if json.loads(FROZEN.read_text())["code"] != code():
            raise SystemExit("the code changed after the freeze")
        report = measure(data.KEY)
        report["frozen"] = hashlib.sha256(FROZEN.read_bytes()).hexdigest()
        RESULT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
        show(report)
    elif what == "verify":
        kept = json.loads(RESULT.read_text())
        kept.pop("frozen")
        now = json.loads(json.dumps(measure(data.KEY)))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W593 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W593 count is not reproduced")
