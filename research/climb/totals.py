"""The same filter over the sum of two scores, and what it says of draws.

A side's part counts towards the total, so the away side enters with its sign turned. The
part that is the home edge for margins is the level of the whole field here.
"""

import csv
from dataclasses import replace
from math import exp, lgamma, log

import numpy as np

from statseye.skill import Contest, Kind, Settings, Skill

from . import data

TYPICAL = {"soccer": 2.7, "nfl": 44.0}
SCALE = {"soccer": 1.65, "nfl": 13.5}


def goals(over):
    """The mean total at which a Poisson count passes 2.5 with this chance."""
    lo, hi = 0.2, 9.0
    for _ in range(40):
        mid = (lo + hi) / 2
        under = sum(exp(-mid + k * log(mid) - lgamma(k + 1)) for k in range(3))
        lo, hi = (lo, mid) if 1 - under > over else (mid, hi)
    return lo


def known(league):
    """Each game's total and its closing line, by event."""
    out = {}
    if league == "nfl":
        with (data.ROOT / "nfl.csv").open() as rows:
            for r in csv.DictReader(rows):
                if r["total"]:
                    out[r["game_id"]] = (float(r["total"]), float(r["total_line"] or "nan"))
        return out
    for _, path, div, season in data.universal.sources():
        if div != league:
            continue
        with path.open(encoding="utf-8-sig", errors="replace") as rows:
            for r in csv.DictReader(rows):
                if r.get("FTR") not in ("H", "D", "A"):
                    continue
                o, u = (r.get("AvgC>2.5"), r.get("AvgC<2.5"))
                line = goals((1 / float(o)) / (1 / float(o) + 1 / float(u))) if o and u else np.nan
                out[f"{season}-{r['HomeTeam']}-{r['AwayTeam']}"] = (
                    float(r["FTHG"]) + float(r["FTAG"]), line)
    return out


def settings(sport, v):
    return Settings(scale=SCALE[sport], noise=v["noise"], line=v["line"], cap=v.get("cap", 3.0),
                    out=v["out"], stray=v["out"], home=0.0, home_sd=0.3, home_drift=v["level"],
                    kinds={"team": Kind(v["sd"], v["drift"], v["carry"])})


def forecasts(rows, table, sport, v):
    """The total of each game, from totals that were out by its cutoff."""
    model, typical = Skill(settings(sport, v)), TYPICAL[sport]
    waiting = sorted(rows, key=lambda m: (m.ready, m.event))
    ask = {m.event: Contest(m.event, float(m.cut), str(m.season), {"team:" + m.home[0][0]: 1.0},
                            {"team:" + m.away[0][0]: -1.0}) for m in rows}
    out, cursor = [], 0
    for m in rows:
        while waiting[cursor].ready <= m.cut:
            r = waiting[cursor]
            total, line = table[r.event]
            model.learn(ask[r.event], total - typical, None if line != line else line - typical)
            cursor += 1
        f = model.forecast(ask[m.event])
        out.append(replace(f, mean=f.mean + typical))
    return out


def swing(f, total, typical, power):
    """The same margin with more spread where many scores are expected, and less where few are."""
    k = (max(total, 0.2 * typical) / typical) ** power
    return replace(f, spread=f.spread * k, close=f.close * k)


START = dict(noise=0.9, line=0.1, out=0.97, sd=0.2, drift=0.01, carry=0.7, level=0.005)


def measure(sport, leagues, v, held):
    """Squared miss of the total, beside the line's own and that of the usual total."""
    e = []
    for k in leagues:
        rows, table = held[k]
        for m, f in zip(rows, forecasts(rows, table, sport, v), strict=True):
            total, line = table[m.event]
            if data.scored(m, k) and line == line:
                e.append(((f.mean - total) ** 2, (line - total) ** 2, (f.mean - line) ** 2))
    return np.mean(e, 0)


def climb(sport, leagues, held, rounds=250, seed=0):
    rng, at = np.random.default_rng(seed), dict(START)
    best = measure(sport, leagues, at, held)
    aim = lambda x: x[0] + x[2]  # noqa: E731
    step = 0.35
    for _ in range(rounds):
        v = dict(at)
        for k in rng.choice([k for k in v if k != "out"], 2, replace=False):
            v[k] = (float(np.clip(v[k] + rng.normal(0, 0.15), 0, 1)) if k == "carry"
                    else v[k] * float(np.exp(rng.normal(0, step))))
        got = measure(sport, leagues, v, held)
        if aim(got) < aim(best):
            best, at = got, v
        else:
            step = max(0.05, step * 0.985)
    return at, best


def load(k):
    rows = data.nfl() if k == "nfl" else data.soccer(k)
    return rows, known(k)


