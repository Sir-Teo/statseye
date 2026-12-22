"""W650: a side that has played more before.

    python -m research.climb.often counts
    python -m research.climb.often freeze
    python -m research.climb.often score     # once
    python -m research.climb.often verify

W649 counted how often a side's people were seen. This counts the side itself, which every sport has:
the better go on in a cup and in a tournament, and who is seldom seen in a list of games is mostly a
guest in it. The filter learns from results what that is worth.
"""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import fit, replay

from . import live, seen
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen48.json", HERE / "results53.json"
SIZES = {"sides": live.SIZES, "both": seen.SIZES}
GROUPS = {"sides": live.GROUPS, "both": seen.GROUPS}


def jobs():
    return [(*j, "sides") for j in live.jobs()] + [(*j, "both") for j in seen.jobs()]


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, k, part = job
    some = sorted((live if part == "sides" else seen).games(k)[at:at + size + after], key=lambda g: (g.contest.at, g.contest.event))
    s = fit(some[:size]).settings
    assert s.sides and bool(s.people) == (part == "both")
    ways = [replace(s, sides=(), people=()), replace(s, people=())] + ([replace(s, sides=()), s] if part == "both" else [])
    first, *rest = [replay(some, w)[0][size:] for w in ways]
    lost = [np.array([live.lost(g, a, a)[0] for g, a in first])]
    lost += [np.array([live.lost(g, a, b)[1] for (g, a), (_, b) in zip(first, r, strict=True)]) for r in rest]
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in some[size:]]
    return job, lost, week


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (r[0][5], r[0][0], r[0][1], str(r[0][4]), r[0][2]))
    body = {}
    for title, part, new, old in (("sides", "sides", 1, 0), ("sides beside people", "both", 3, 2), ("people", "both", 2, 0),
                                  ("sides and people", "both", 3, 0)):
        mine = [(r[0][:5], r[1], r[2]) for r in got if r[0][5] == part]
        for name, sizes in (("all sizes", SIZES[part]), *((f"{s} games", (s,)) for s in SIZES[part])):
            by = {k: resampled([r for r in mine if r[0][0] == k], new, old, sizes, seed=650) for k in GROUPS[part]
                  if any(r[0][0] == k and r[0][1] in sizes for r in mine)}
            body[f"{title}, {name}"] = {k: told(*v) for k, v in by.items()} | {"mean": told(
                np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["loss"] = {k: [float(np.mean([r[1][w].mean() for r in got if r[0][0] == k])) for w in range(2 if part == "sides" else 4)]
                    for part in GROUPS for k in GROUPS[part]}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for part in GROUPS for k in GROUPS[part]}
    return body


def settings():
    return dict(sides=adapt.SIDES, people=adapt.PEOPLE, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        rows = jobs()
        for part, groups in GROUPS.items():
            for name in groups:
                own = [j[1] for j in rows if j[0] == name and j[5] == part]
                print(part, "|", name, {s: own.count(s) for s in SIZES[part]})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W650")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for k, v in body.items():
            print(k)
            for a, b in v.items():
                if not isinstance(b, dict):
                    print(f"   {a:50}", b)
                elif "all sizes" in k or a == "mean":
                    print(f"   {a:50} {b['delta']:+.4f} [{b['interval'][0]:+.4f}, {b['interval'][1]:+.4f}]")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W650 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W650 count is not reproduced")
