"""W628, design: how strong a side is that turns up later, found from those that did.

``fit`` takes a newcomer for an average side. Its kind has a number for it, ``new``, which only the
tuned sports use. Here it is searched after the rest, in units of how far apart sides are.
"""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from statseye.adapt import _search, fit, replay, surprise

from . import bold, follow, level, spread, ties, track

KEPT = Path(".data/climb/entrants.json")
PULLS = (2.0, 4.0, 8.0)


def placed(games, s, pull, warm=0.2):
    """The settings with what is likeliest of a newcomer, and how many there were to learn from."""
    skip, k = int(warm * len(games)), s.kinds["team"]

    def count(at):
        x = replace(s, kinds={**s.kinds, "team": replace(k, new=k.sd * pull * at[0])})
        return sum(surprise(g, f) for g, f in replay(games, x)[0][skip:]) + at[0] ** 2 / 2, x

    return _search(count, [1.0], 0.1, 12)[1][1]


def rows(where):
    kind, k = where
    return {"ties": ties.games, "follow": follow.games, "spread": spread.games, "bold": bold.games,
            "level": level.games}[kind](k)


def job(what):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    sport, size, at, after, where = what
    part = rows(where)[at:at + size + after]
    s = fit(part[:size], home=not any(g.contest.neutral for g in part[:1]) or "cricket" not in sport).settings
    s = replace(s, kinds={"team": replace(s.kinds["team"], new=0.0)})
    count = lambda x: float(np.mean([surprise(g, f) for g, f in replay(part, x)[0][size:]]))  # noqa: E731
    was = {t for g in part[:size] for t in (*g.contest.home, *g.contest.away)}
    base, out = count(s), {}
    for p in PULLS:
        x = placed(part[:size], s, p)
        out[str(p)] = count(x) - base
        out[f"at {p}"] = x.kinds["team"].new / x.kinds["team"].sd
    return dict(sport=sport, size=size, base=base, fresh=float(np.mean([
        bool({*g.contest.home, *g.contest.away} - was) for g in part[size:]])), **out)


def jobs():
    out = [(j[0], *j[1:4], ("ties", j[4])) for j in ties.jobs()]
    out += [(j[0], *j[1:4], ("follow", j[4])) for j in follow.jobs()]
    out += [(j[0], *j[1:4], ("spread", j[4])) for j in spread.jobs()]
    out += [("cricket, " + j[0] if j[0] in ("t20s", "ntb") else j[0], *j[1:4], ("bold", j[0])) for j in bold.jobs()]
    for k in track.OPEN:
        n = len(level.games(k))
        for size in level.SIZES:
            after = min(1500, max(400, size))
            if n >= size + after:
                many = min(4, 1 + (n - size - after) // after)
                out += [(track.group(k), size, int((n - size - after) * i / max(1, many - 1)), after, ("level", k))
                        for i in range(many)]
    return out


if __name__ == "__main__":
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(job, sorted(jobs(), key=lambda j: -j[1])))
    KEPT.write_text(json.dumps(got))
    names = sorted({r["sport"] for r in got})

    def cell(k, w, sizes=level.SIZES):
        by = [np.mean(v) for z in sizes if (v := [r[w] for r in got if (r["sport"], r["size"]) == (k, z)])]
        return np.mean(by) if by else np.nan

    print(f"{'':42}", *(f"{w:>8}" for w in map(str, PULLS)), "   at 4.0   with someone new")
    for k in names:
        print(f"{k:42}", *(f"{1e4 * cell(k, str(p)):8.1f}" for p in PULLS), f"{cell(k, 'at 4.0'):9.2f}", f"{cell(k, 'fresh'):9.2f}")
    print(f"{'mean':42}", *(f"{1e4 * np.mean([cell(k, str(p)) for k in names]):8.1f}" for p in PULLS))
    for z in level.SIZES:
        print(f"{z:<42}", *(f"{1e4 * np.nanmean([cell(k, str(p), (z,)) for k in names]):8.1f}" for p in PULLS))
    sys.stdout.flush()
