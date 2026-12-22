"""W595: freeze NBA and NFL settings that know who is missing, and score the hold-out once.

    python -m research.climb.sixth freeze
    python -m research.climb.sixth score      # once
    python -m research.climb.sixth verify     # the same numbers again
"""

import hashlib
import json
import sys
from pathlib import Path

from . import data, signs
from .base import adaptive
from .extra import enrich
from .fresh import told
from .model import forecasts, prepared
from .rotation import attach
from .score import _numbers, interval
from .third import digests
from .tune import SHIPPED

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen6.json", HERE / "results6.json"
PICKS = {"nba": ("nba-both", "nba-again5"), "nfl": ("nfl-both", "nfl-again3")}
ALONE = {"nba": {"never scored": (2022,)}, "nfl": {"with snaps": (2013, 2014, 2026)}}


def code():
    return digests(("data.py", "model.py", "extra.py", "rotation.py", "signs.py", "sixth.py",
                    "extra.sha256", "plan5.md", "../../src/statseye/skill.py",
                    "../../src/statseye/recall.py", "../../src/statseye/squad.py"))


def freeze():
    if FROZEN.exists():
        raise SystemExit("already frozen")
    held = data.ROOT / "climb"
    read = lambda n: json.loads((held / f"{n}.json").read_text())  # noqa: E731
    FROZEN.write_text(json.dumps(dict(
        settings={k: read(a)["settings"] for k, (a, _) in PICKS.items()},
        again={k: read(b)["settings"] for k, (_, b) in PICKS.items()},
        signs={k: read(f"signs-{k}") for k in PICKS}, code=code()),
        indent=1, sort_keys=True) + "\n")
    print(hashlib.sha256(FROZEN.read_bytes()).hexdigest())


def held_out(m, league):
    if league == "nba":
        return 2018 <= m.season <= 2023 or m.season == 2027
    return 2001 <= m.season <= 2014 or m.season == 2026


def measure(key):
    body, freq = json.loads(FROZEN.read_text()), json.loads(
        (HERE / "frozen.json").read_text())["frequencies"]
    out = {}
    for league in PICKS:
        rows = attach(True, key) if league == "nba" else data.nfl(True, key)
        plain = data.nba(True, key) if league == "nba" else rows
        base = {m.event: p for m, p in zip(
            plain, adaptive(plain, league)["price"], strict=True)}
        ready = prepared(rows)
        old, same = forecasts(ready, SHIPPED[league]), forecasts(ready, body["again"][league])
        if league == "nfl":
            enrich(rows, league)
        signs.attach(rows, league, body["signs"][league])
        new = forecasts(prepared(rows), body["settings"][league])
        games = []
        for i, m in enumerate(rows):
            if not held_out(m, league) or m.close is None:
                continue
            row = dict(event=m.event, league=league, season=m.season, late=False,
                       week=int((m.tip / 86400 + 3) // 7))
            for name, p in (("model", new[i].chances), ("first", old[i].chances),
                            ("again", same[i].chances), ("adaptive", base[m.event]),
                            ("close", m.close), ("plain", freq[league])):
                row[name] = data.logloss(p, data.outcome(m, len(m.close)))
            games.append(row)
        n = len(games)
        out[league] = dict(
            all=told(games, 2),
            again=dict(loss=sum(r["again"] for r in games) / n,
                       delta=sum(r["model"] - r["again"] for r in games) / n,
                       interval=interval(games, "model", "again", family=2)),
            seasons={str(y): told([r for r in games if r["season"] == y], 1)
                     for y in sorted({r["season"] for r in games})},
            alone={k: told([r for r in games if r["season"] in y], 1)
                   for k, y in ALONE[league].items()})
    return out


def show(r):
    for league, x in r.items():
        for k, g in ({league: x["all"]} | x["alone"] | x["seasons"]).items():
            print(f"{k:12s} {g['games']:5d}", {a: round(b, 4) for a, b in g["loss"].items()},
                  {a: f"{b:.0%}" for a, b in g["captured"].items()},
                  *(f"{a[3:]} {g[a]['delta']:+.4f} [{g[a]['interval'][0]:+.4f},"
                    f" {g[a]['interval'][1]:+.4f}]" for a in ("vs_first", "vs_close")))
        print("equal search", x["again"])


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "freeze":
        freeze()
    elif what == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W595")
        if json.loads(FROZEN.read_text())["code"] != code():
            raise SystemExit("the code changed after the freeze")
        report = measure(data.KEY)
        RESULT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
        show(report)
    elif what == "verify":
        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure(data.KEY)))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W595 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W595 count is not reproduced")
