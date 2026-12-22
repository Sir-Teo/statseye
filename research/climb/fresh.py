"""W592: freeze the second round, and score the games neither round has scored, once.

    python -m research.climb.fresh freeze
    python -m research.climb.fresh score      # once
    python -m research.climb.fresh verify     # the same numbers again
"""

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

from . import data, totals
from .base import adaptive
from .model import forecasts, prepared
from .rotation import attach
from .score import FROZEN as FIRST
from .score import SPORT, _numbers, interval, spreads
from .tune import ROTATION

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen2.json", HERE / "results2.json"
PICKS = {"nba": "nba-rotation", "nfl": "nfl-starters", "tennis": "atp-lean"}
LEAGUES = ("nba", "nfl", "D1", "E0", "F1", "I1", "SP1", "atp", "wta")
SPRING = datetime(2025, 4, 1).timestamp()


def fresh(m, league):
    if league == "nba":
        return m.season == 2023
    if league == "nfl":
        return 2012 <= m.season <= 2014 or (m.late and 2001 <= m.season <= 2025)
    if league in ("atp", "wta"):
        return SPRING <= m.tip < data.HALF
    return m.season == 2021


def games(league, key, rotation=None):
    data.unlock(True, key)
    if league == "nba":
        return attach(**rotation or {})
    if league == "nfl":
        return data.nfl(True, key, playoffs=True)
    if league in ("atp", "wta"):
        return data.tennis(league, True, key)
    return data.soccer(league, True, key)


def code():
    names = ("data.py", "model.py", "rotation.py", "base.py", "score.py", "tune.py", "totals.py",
             "fresh.py", "plan2.md", "../../src/statseye/skill.py", "../../src/statseye/squad.py")
    return {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in names}


def freeze():
    if FROZEN.exists():
        raise SystemExit("already frozen")
    first = json.loads(FIRST.read_text())
    held = data.ROOT / "climb"
    tuned = {k: json.loads((held / f"{n}.json").read_text())["settings"] for k, n in PICKS.items()}
    spreads(tuned)
    body = dict(settings=first["settings"] | tuned, rotation=ROTATION["nba-rotation"],
                frequencies=first["frequencies"], code=code(),
                totals={k: json.loads((held / f"total-{k}.json").read_text())
                        for k in ("soccer", "nfl")})
    FROZEN.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    print(hashlib.sha256(FROZEN.read_bytes()).hexdigest())


def table(league, body, first, key):
    sport = SPORT[league]
    rows = games(league, key)
    old, base = forecasts(prepared(rows), first["settings"][sport]), adaptive(rows, league)["price"]
    again = games(league, key, body["rotation"]) if league == "nba" else rows
    new = forecasts(prepared(again), body["settings"][sport])
    out, sums = [], []
    for i, m in enumerate(rows):
        if not fresh(m, league) or m.close is None:
            continue
        if again[i].event != m.event:
            raise ValueError("the two rounds are of different games")
        y = data.outcome(m, len(m.close))
        row = dict(event=m.event, league=league, season=m.season, late=m.late,
                   week=int((m.tip / 86400 + 3) // 7))
        for name, p in (("model", new[i].chances), ("first", old[i].chances),
                        ("adaptive", base[i]), ("close", m.close),
                        ("plain", body["frequencies"][sport])):
            row[name] = data.logloss(p, y)
        out.append(row)
    if sport in ("soccer", "nfl"):
        known = totals.known(league)
        for m, f in zip(rows, totals.forecasts(rows, known, sport, body["totals"][sport]),
                        strict=True):
            came, line = known[m.event]
            if fresh(m, league) and line == line:
                sums.append((f.mean - came, line - came, came))
    return out, sums


NAMES = ("model", "first", "adaptive", "close", "plain")


def told(rows, family):
    mean = {k: float(np.mean([r[k] for r in rows])) for k in NAMES}
    room = mean["plain"] - mean["close"]
    return dict(games=len(rows), loss=mean,
                captured={k: (mean["plain"] - mean[k]) / room for k in NAMES[:3]},
                **{f"vs_{k}": dict(delta=mean["model"] - mean[k],
                                   interval=interval(rows, "model", k, family=family))
                   for k in ("first", "adaptive", "close")})


def primary(groups, draws=4000, seed=592):
    """New less first round, each sport counted equally, whole weeks resampled."""
    rng, total, point = np.random.default_rng(seed), np.zeros(draws), 0.0
    for rows in groups.values():
        strata, s = {}, np.zeros((draws, 2))
        for r in rows:
            w = strata.setdefault((r["league"], r["season"]), {}).setdefault(r["week"], [0, 0.0])
            w[0] += 1
            w[1] += r["model"] - r["first"]
        for weeks in strata.values():
            x = np.array(list(weeks.values()))
            s += rng.multinomial(len(x), np.full(len(x), 1 / len(x)), size=draws) @ x
        total += s[:, 1] / np.maximum(s[:, 0], 1) / len(groups)
        point += np.mean([r["model"] - r["first"] for r in rows]) / len(groups)
    return dict(delta=float(point), interval=[float(x) for x in np.quantile(total, [.025, .975])])


def measure(key):
    body, first = json.loads(FROZEN.read_text()), json.loads(FIRST.read_text())
    groups, sums = {}, {}
    for league in LEAGUES:
        rows, s = table(league, body, first, key)
        groups.setdefault(SPORT[league], []).extend(rows)
        sums.setdefault(SPORT[league], []).extend(s)
    out = dict(primary=primary(groups), sports={k: told(v, 4) for k, v in groups.items()},
               parts={}, totals={})
    parts = {"nfl 2012-14": [r for r in groups["nfl"] if not r["late"]],
             "nfl playoffs": [r for r in groups["nfl"] if r["late"]]}
    for k in ("atp", "wta"):
        parts[k] = [r for r in groups["tennis"] if r["league"] == k]
    out["parts"] = {k: told(v, 1) for k, v in parts.items()}
    for k, s in sums.items():
        if s:
            a = np.array(s)
            usual = float(np.var(a[:, 2]))
            mine, line = (float(np.mean(a[:, i] ** 2)) for i in (0, 1))
            out["totals"][k] = dict(games=len(a), usual=usual, model=mine, line=line,
                                    captured=(usual - mine) / (usual - line))
    return out


def show(r):
    p = r["primary"]
    print("PRIMARY new less first", f"{p['delta']:+.5f}", np.round(p["interval"], 5).tolist())
    for k, g in (r["sports"] | r["parts"]).items():
        print(f"{k:13s} {g['games']:5d}", {a: round(b, 4) for a, b in g["loss"].items()},
              {a: f"{b:.0%}" for a, b in g["captured"].items()},
              *(f"{a[3:]} {g[a]['delta']:+.4f} {np.round(g[a]['interval'], 4).tolist()}"
                for a in ("vs_first", "vs_adaptive", "vs_close")))
    print(r["totals"])


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "freeze":
        freeze()
    elif what == "score":
        if RESULT.exists():
            raise SystemExit("the fresh games were already scored")
        if json.loads(FROZEN.read_text())["code"] != code():
            raise SystemExit("the code changed after the freeze")
        report = measure(data.KEY)
        report["frozen"] = hashlib.sha256(FROZEN.read_bytes()).hexdigest()
        RESULT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
        show(report)
    elif what == "verify":
        kept = json.loads(RESULT.read_text())
        now = json.loads(json.dumps(measure(data.KEY)))
        kept.pop("frozen")
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the fresh count", worst)
        if worst > 1e-9:
            raise SystemExit("the fresh count is not reproduced")
