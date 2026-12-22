"""How near the closing price each forecast comes, and the one sealed count.

    python -m research.climb.score dev        # development games, as often as wanted
    python -m research.climb.score freeze     # fix the settings by digest
    python -m research.climb.score sealed     # once
    python -m research.climb.score verify     # the same numbers again, from the code as it is
"""

import hashlib
import json
import sys
from dataclasses import replace
from math import erf, exp, log, sqrt
from pathlib import Path

import numpy as np

from . import data
from .base import adaptive
from .model import forecasts, prepared
from .rotation import attach

HERE = Path(__file__).parent
FROZEN = HERE / "frozen.json"
RESULT = HERE / "results.json"
SPORT = {"nba": "nba", "nfl": "nfl", "D1": "soccer", "E0": "soccer", "F1": "soccer",
         "I1": "soccer", "SP1": "soccer", "atp": "tennis", "wta": "tennis"}
SHARED = ("noise", "line", "cap", "out", "stray", "team_sd", "team_drift", "home_drift")
FACTS = {
    "nba": dict(scale=13, classes=2, home=0.17, home_sd=0.1),
    "nfl": dict(scale=14, classes=3, home=0.17, home_sd=0.1),
    "soccer": dict(scale=1.65, classes=3, home=0.17, home_sd=0.1),
    "tennis": dict(scale=1.0, classes=2, home=0.0, home_sd=0.0),
}


def games(league, sealed=False, key=None):
    if league == "nba":
        return attach(sealed, key)
    if league == "nfl":
        return data.nfl(sealed, key)
    if league in ("atp", "wta"):
        return data.tennis(league, sealed, key)
    return data.soccer(league, sealed, key)


def plain(sports):
    """Outcome frequencies on development games, by sport."""
    out = {}
    for sport, rows in sports.items():
        n = FACTS[sport]["classes"]
        c = np.bincount([data.outcome(m, n) for m in rows], minlength=n) + 0.5
        out[sport] = tuple(c / c.sum())
    out["tennis"] = (0.5, 0.5)
    return out


def zero_shot(sport, tuned, freq):
    """Settings for a sport nobody tuned for, from what the others came to."""
    others = [v for k, v in tuned.items() if k != sport]
    v = {k: exp(np.mean([log(max(1e-6, o[k])) for o in others if o.get(k)])) for k in SHARED
         if any(o.get(k) for o in others)}
    v["team_carry"] = float(np.mean([o["team_carry"] for o in others if "team_carry" in o]))
    v |= FACTS[sport]
    if v["classes"] == 3:
        lo, hi = 0.0, 2.0
        for _ in range(50):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if erf(mid / v["out"] / sqrt(2)) < freq[sport][1] else (lo, mid)
        v["band"] = lo
    return v


def table(rows, league, v, zero, freq, sealed=False):
    """One line per scored game with the loss of every forecast."""
    sport = SPORT[league]
    ready = prepared(rows)
    full = forecasts(ready, v)
    p, z = [f.chances for f in full], [f.chances for f in forecasts(ready, zero)]
    old = adaptive(rows, league)["price"]
    out = []
    for i, m in enumerate(rows):
        if not data.scored(m, league, sealed) or m.close is None:
            continue
        y = data.outcome(m, len(m.close))
        row = dict(event=m.event, league=league, season=m.season,
                   week=int((m.tip / 86400 + 3) // 7), y=y, p=float(p[i][-1]),
                   model=data.logloss(p[i], y), zero=data.logloss(z[i], y),
                   adaptive=data.logloss(old[i], y), close=data.logloss(m.close, y),
                   plain=data.logloss(freq[sport], y))
        if sport != "tennis":
            f = full[i]
            line = replace(f, mean=m.line, spread=v["stray"] * v["scale"],
                           close=v["out"] * v["scale"])
            lo, hi = f.range(0.8)
            row |= dict(crps=f.crps(m.margin, 120), held=lo <= m.margin <= hi,
                        crps_line=line.crps(m.margin, 120))
        out.append(row)
    return out


def interval(rows, a, b, family=4, draws=4000, seed=591):
    """Paired difference in mean loss, whole weeks resampled within league and season."""
    strata = {}
    for r in rows:
        w = strata.setdefault((r["league"], r["season"]), {}).setdefault(r["week"], [0, 0.0])
        w[0] += 1
        w[1] += r[a] - r[b]
    rng = np.random.default_rng(seed)
    total = np.zeros((draws, 2))
    for weeks in strata.values():
        x = np.array(list(weeks.values()))
        total += rng.multinomial(len(x), np.full(len(x), 1 / len(x)), size=draws) @ x
    d = total[:, 1] / total[:, 0]
    q = 0.025 / family
    return [float(x) for x in np.quantile(d, [q, 1 - q])]


def summary(rows):
    mean = {k: float(np.mean([r[k] for r in rows]))
            for k in ("model", "zero", "adaptive", "close", "plain")}
    room = mean["plain"] - mean["close"]
    p, y = (np.array([r[k] for r in rows]) for k in ("p", "y"))
    won = y == max(y)
    bins = np.minimum(9, (p * 10).astype(int))
    gap = sum(abs((p - won)[bins == b].sum()) for b in range(10)) / len(p)
    out = dict(games=len(rows), loss=mean,
               captured={k: (mean["plain"] - mean[k]) / room for k in ("model", "zero", "adaptive")},
               calibration_gap=float(gap),
               vs_adaptive=dict(delta=mean["model"] - mean["adaptive"],
                                interval=interval(rows, "model", "adaptive")),
               vs_close=dict(delta=mean["model"] - mean["close"],
                             interval=interval(rows, "model", "close")))
    if "crps" in rows[0]:
        out["margin"] = dict(crps=float(np.mean([r["crps"] for r in rows])),
                             closing_line=float(np.mean([r["crps_line"] for r in rows])),
                             held_80=float(np.mean([r["held"] for r in rows])))
    return out


def stored(rows):
    """The best earlier NBA forecasts of A1 and B1 on the same games."""
    have = {r["event"]: r for r in rows if r["league"] == "nba"}
    out = {}
    for name in ("nba-primary", "older-transfer", "nba-partial"):
        with np.load(data.ROOT / f"arena/b1-games-{name}.npz") as d:
            ix = [i for i, e in enumerate(d["event"]) if str(e) in have]
            if not ix:
                continue
            mine = [have[str(d["event"][i])] for i in ix]
            won = np.array([r["y"] == 1 for r in mine])
            part = dict(games=len(ix), model=float(np.mean([r["model"] for r in mine])))
            for k in ("base", "ridge", "boost", "pool"):
                q = d[k][ix]
                loss = -np.log(np.where(won, q, 1 - q))
                part[k] = float(loss.mean())
                for r, x in zip(mine, loss, strict=True):
                    r[k] = float(x)
            part["vs_ridge"] = interval(mine, "model", "ridge", family=1)
            out[name] = part
    return out


def show(report):
    for k, r in report["groups"].items():
        x, c = r["loss"], r["captured"]
        print(f"{k:12s} {r['games']:5d}  model {x['model']:.5f}  zero {x['zero']:.5f}  "
              f"adaptive {x['adaptive']:.5f}  close {x['close']:.5f} | captured "
              f"{c['model']:.0%} zero {c['zero']:.0%} old {c['adaptive']:.0%} | vs old "
              f"{r['vs_adaptive']['delta']:+.5f} "
              f"[{r['vs_adaptive']['interval'][0]:+.5f}, {r['vs_adaptive']['interval'][1]:+.5f}]"
              + (f" | margin {r['margin']['crps']:.3f} line {r['margin']['closing_line']:.3f} "
                 f"held {r['margin']['held_80']:.0%}" if "margin" in r else "")
              + f" | calib {r['calibration_gap']:.3f}")
    for k, r in report["stored"].items():
        print("  earlier", k, {a: b if isinstance(b, int) else np.round(b, 5).tolist()
                               for a, b in r.items()})


def measure(leagues, tuned, freq, sealed=False, key=None):
    rows = []
    for k in leagues:
        zero = zero_shot(SPORT[k], tuned, freq)
        rows += table(games(k, sealed, key), k, tuned[SPORT[k]], zero, freq, sealed)
    groups = {}
    for sport in dict.fromkeys(SPORT[k] for k in leagues):
        some = [r for r in rows if SPORT[r["league"]] == sport]
        groups[sport] = summary(some)
        parts = sorted({(r["league"], r["season"]) for r in some})
        groups[sport]["parts"] = {
            f"{a} {b}": {k: float(np.mean([r[k] for r in some if (r["league"], r["season"]) ==
                                          (a, b)])) for k in ("model", "zero", "adaptive", "close")}
            | {"games": sum((r["league"], r["season"]) == (a, b) for r in some)}
            for a, b in parts}
    return dict(groups=groups, stored=stored(rows))


def frequencies():
    d = {"nba": data.nba(), "nfl": data.nfl(), "soccer": []}
    for k in ("D1", "E0", "F1"):
        d["soccer"] += data.soccer(k)
    return plain(d)


def spreads(tuned):
    """The spread of the margin itself, by what development margins strayed from the forecast."""
    for sport, v in tuned.items():
        v["stray"] = v["out"]
        if sport == "tennis":
            continue
        total, n = 0.0, 0
        for k in (x for x in ("nba", "nfl", "D1", "E0", "F1") if SPORT[x] == sport):
            rows = games(k)
            for m, f in zip(rows, forecasts(rows, v), strict=True):
                if data.scored(m, k):
                    total += (m.margin - f.mean) ** 2 - f.doubt**2
                    n += 1
        v["stray"] = sqrt(total / n) / v["scale"]
    return tuned


def main(what, picks=None):
    if what == "dev":
        tuned = {k: json.loads((data.ROOT / f"climb/{n}.json").read_text())["settings"]
                 for k, n in picks.items()}
        spreads(tuned)
        print({k: round(v["stray"], 3) for k, v in tuned.items()})
        show(measure(("nba", "nfl", "D1", "E0", "F1", "atp"), tuned, frequencies()))
    elif what == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        tuned = {k: json.loads((data.ROOT / f"climb/{n}.json").read_text())["settings"]
                 for k, n in picks.items()}
        spreads(tuned)
        body = dict(settings=tuned, frequencies=frequencies(), code=code())
        FROZEN.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print(hashlib.sha256(FROZEN.read_bytes()).hexdigest())
    elif what == "verify":
        # The code may have moved into the package since. The numbers may not.
        body, first = json.loads(FROZEN.read_text()), json.loads(RESULT.read_text())
        again = measure(("nba", "nfl", "I1", "SP1", "wta"), body["settings"],
                        body["frequencies"], True, data.KEY)
        again = json.loads(json.dumps(again))
        worst = max(abs(a - b) for a, b in zip(_numbers(again["groups"]),
                                              _numbers(first["groups"]), strict=True))
        print("largest difference from the sealed count", worst)
        if worst > 1e-9:
            raise SystemExit("the sealed count is not reproduced")
    elif what == "sealed":
        if RESULT.exists():
            raise SystemExit("the sealed games were already scored")
        body = json.loads(FROZEN.read_text())
        if body["code"] != code():
            raise SystemExit("the code changed after the freeze")
        report = measure(("nba", "nfl", "I1", "SP1", "wta"), body["settings"],
                         body["frequencies"], True, data.KEY)
        report["frozen"] = hashlib.sha256(FROZEN.read_bytes()).hexdigest()
        RESULT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
        show(report)


def _numbers(x):
    if isinstance(x, dict):
        return [n for k in sorted(x) for n in _numbers(x[k])]
    if isinstance(x, list):
        return [n for v in x for n in _numbers(v)]
    return [float(x)]


def code():
    return {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest()
            for n in ("data.py", "model.py", "rotation.py", "base.py", "score.py", "plan.md",
                      "../../src/statseye/skill.py")}


if __name__ == "__main__":
    main(sys.argv[1], dict(x.split("=") for x in sys.argv[2:]))
