"""W620: more shape for any sport, from names and scores alone. The design.

``ground`` is a side's own home edge, beside the one all share. ``year`` is what a side is this
season alone, beside what it is for good.
"""

import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import fit, replay, surprise
from statseye.skill import Contest, Kind

from .release import AWAY, MOST, SPORTS, games, without

KEPT = Path(".data/climb/shape.json")
SIZES = (1000, 2500, 6000)


def dressed(rows, ground, year):
    out = []
    for g in rows:
        c = g.contest
        sides = [dict(c.home), dict(c.away)]
        for i, side in enumerate(sides):
            who = next(iter(side)).split(":", 1)[1]
            if ground and i == 0 and not c.neutral:
                side["ground:" + who] = 1.0
            if year:
                side[f"year:{who}|{c.season}"] = 1.0
        out.append(g._replace(contest=Contest(c.event, c.at, c.season, *sides, c.neutral)))
    return out


def trial(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, league, size, at, after = job
    adapt.WAYS = without(sport)
    forget = 400 if sport == "tennis" else None
    part = games(league)[at:at + size + after]
    placed = fit(part[:size], home=sport not in AWAY, forget=forget).settings
    team = placed.kinds["team"]
    count = lambda rows, s: float(np.mean([surprise(g, f) for g, f in replay(rows, s, forget=forget)[0][size:]]))  # noqa: E731
    out = dict(sport=sport, league=league, size=size, at=at, placed=count(part, placed))
    same = fit(part[:size], placed, give=0.25, forget=forget).settings
    out["searched again"] = count(part, same)
    for name, ground, year in (("ground", True, False), ("year", False, True), ("both", True, True)):
        if ground and sport in AWAY:
            out[name] = out["searched again"]
            continue
        kinds = dict(placed.kinds)
        if ground:
            kinds["ground"] = Kind(0.05, 0.0, 0.8)
        if year:
            kinds |= {"year": Kind(team.sd * 0.5, 0.0, 0.0),
                      "team": replace(team, sd=team.sd * 0.87, carry=(1 + team.carry) / 2)}
        rows = dressed(part, ground, year)
        s = fit(rows[:size], replace(placed, kinds=kinds), give=0.25, forget=forget).settings
        out[name] = count(rows, s)
    return out


if __name__ == "__main__":
    jobs = []
    for sport, ks in SPORTS.items():
        for k in ks:
            n = len(games(k))
            for z in SIZES:
                after = min(MOST, n - z)
                if after < 400:
                    continue
                m = min(3 if len(ks) == 1 else 1, max(1, n // (z + after)))
                jobs += [(sport, k, z, int((n - z - after) * i / max(1, m - 1)), after) for i in range(m)]
    print(len(jobs), "windows", flush=True)
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(trial, sorted(jobs, key=lambda j: -j[2])))
    KEPT.write_text(json.dumps(got))
    for w in ("searched again", "ground", "year", "both"):
        print(w, "beside placed, ten-thousandths, by games learned from", SIZES)
        for k in SPORTS:
            line = [[r[w] - r["placed"] for r in got if r["sport"] == k and r["size"] == z] for z in SIZES]
            print(f"  {k:28}", "  ".join(f"{1e4 * np.mean(x):+5.0f}" if x else "    ." for x in line))
