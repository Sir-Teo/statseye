"""W654: a sport that has past closing lines finds its settings by them.

    python -m research.climb.lines counts
    python -m research.climb.lines freeze
    python -m research.climb.lines score     # once
    python -m research.climb.lines verify

``Played.line`` is a game's own closing line, learned from once the game is over. ``fit`` took it in, but began
from the settings for people without any, never asked how far to trust it, and judged settings by who won. Who
was the likelier to win says far more than who did, and a closing line tells it. The line of the game that is
forecast is never read.
"""

import csv
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import Played, fit, replay, surprise
from statseye.skill import Contest

from . import closing, college, data
from .newcomers import ROOT
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen52.json", HERE / "results58.json"
SIZES = (100, 400, 1000, 2500)
SPREAD = {"MLB": 4.4, "NHL": 2.5}
"""Where a price tells a chance, the line is the margin with that chance, at the usual spread of the sport."""
FIRST = {"NBA, 2017 to 2021": "2017", "NFL, 2014 to 2026": "2014", "college football, 2015 to 2019": "2015",
         "MLB, 2017 to 2021": "2017", "NHL, 2016 to 2022": "20162017", "tennis, WTA, 2025 and 2026": "0"}
LAST = {"NBA, 2017 to 2021": "2021", "NHL, 2016 to 2022": "20212022"}
WAYS = ("no lines", "lines as until now", "found by lines")


def _plain(m, season):
    """A game of the first study with nothing but its sides, score and line."""
    home, away = ({"team:" + side[0][0]: 1.0} for side in (m.home, m.away))
    return Played(Contest(m.event, m.cut, season, home, away, bool(m.neutral)), m.margin, m.ready, None if m.line != m.line else m.line)


@lru_cache(6)
def games(name):
    sport = name.split(",")[0]
    if sport == "NBA":
        some = [_plain(m, str(m.season)) for m in data.nba(True, data.KEY)]
    elif sport == "tennis":
        some = [_plain(m, "0") for m in data.tennis("wta", True, data.KEY)]
    elif sport == "college football":
        some = [g._replace(measures=None) for g in college.history(2019)[0]]
    else:
        some, price = closing.games(sport)
        if sport == "NFL":
            with (ROOT.parent / "nfl.csv").open() as f:
                line = {r["game_id"]: float(r["spread_line"]) for r in csv.DictReader(f) if r["spread_line"]}
        else:
            line = {k: SPREAD[sport] * data.norm.inv_cdf(p) for k, p in price.items()}
        some = [g._replace(line=line.get(g.contest.event)) for g in some]
    return sorted((g for g in some if FIRST[name] <= g.contest.season <= LAST.get(name, "9")), key=lambda g: (g.contest.at, g.contest.event))


def jobs(names=FIRST, games=games):
    out, rng = [], np.random.default_rng(654)
    for name in names:
        n = len(games(name))
        for size in SIZES:
            after = min(1000, n - size)
            if after >= 300:
                room = n - size - after
                many = min(8, 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def one(job, games=games):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    whole = games(name)
    price = {g.contest.event: p for g, p in zip(whole, adapt._prices(whole, whole), strict=True)}
    some = whole[at:at + size + after]
    past = [g for g in some[:size] if g.ready <= some[size].contest.at]
    if len(past) < size / 2:  # A day of a great tournament holds 100 matches, and tells nothing of itself.
        return None
    bare, lost, near, took = [g._replace(line=None) for g in some], [], [], []
    kept = adapt.LINED
    for way in range(3):
        adapt.LINED = kept if way == 2 else 2.0
        began = time.perf_counter()
        s = fit(past if way else [g._replace(line=None) for g in past]).settings
        took.append(time.perf_counter() - began)
        asked = [(g, f) for g, f in replay(some if way else bare, s)[0][size:] if price[g.contest.event][0] >= 0]
        lost.append(np.array([surprise(g, f) for g, f in asked]))
        near.append(np.array([adapt._near(price[g.contest.event], f) for g, f in asked]))
    adapt.LINED = kept
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g, _ in asked]
    q = np.array([price[g.contest.event] for g, _ in asked])
    came = np.array([np.sign(g.margin) for g, _ in asked]).astype(int) + 1
    if not q[:, 1].any():
        q = q / q.sum(1, keepdims=True)
    close = -np.log(np.maximum(1e-12, q[np.arange(len(q)), came]))
    often = np.bincount([int(np.sign(g.margin)) + 1 for g in past], minlength=3) + 0.5 * (q.sum(0) > 0)
    usual = -np.log((often / often.sum())[came])
    return job, lost, week, near, took, (float(usual.mean()), float(close.mean()))


def measure(names=FIRST, jobs=jobs, one=one, met=()):
    with ProcessPoolExecutor(17) as ran:
        got = [r for r in ran.map(one, sorted(jobs(), key=lambda j: -j[1])) if r]
    got.sort(key=lambda r: r[0])
    body = {}
    for what, at in (("who won", 1), ("nearness to the closing chance", 3)):
        for new, old in ((2, 1), (2, 0), (1, 0)):
            for name, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
                by = {k: resampled([(r[0], r[at], r[2]) for r in got if r[0][0] == k], new, old, sizes, seed=654) for k in names
                      if any(r[0][0] == k and r[0][1] in sizes for r in got)}
                body[f"{what}: {WAYS[new]}, beside {WAYS[old]}, {name}"] = {k: told(*v) for k, v in by.items()} | {"mean": told(
                    np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
                if met:
                    new_ones = [v for k, v in by.items() if k not in met]
                    body[f"{what}: {WAYS[new]}, beside {WAYS[old]}, {name}"]["mean of the fresh"] = told(
                        np.mean([v[0] for v in new_ones]), np.mean([v[1] for v in new_ones], axis=0))
    body["loss"] = {k: [float(np.mean([r[1][w].mean() for r in got if r[0][0] == k])) for w in range(3)] for k in names}
    body["loss of the home share, and of the closing line"] = {k: np.mean([r[5] for r in got if r[0][0] == k], 0).tolist() for k in names}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in names}
    print("seconds to fit", {k: np.round(np.median([r[4] for r in got if r[0][0] == k and r[0][1] >= 1000], 0), 2).tolist() for k in names})
    return body


def show(body):
    for k, v in body.items():
        print(k)
        for a, b in v.items():
            if not isinstance(b, dict):
                print(f"   {a:34}", b)
            elif "all sizes" in k or a.startswith("mean"):
                print(f"   {a:34} {b['delta']:+.4f} [{b['interval'][0]:+.4f}, {b['interval'][1]:+.4f}]")


def settings():
    return dict(lined=adapt.LINED, spread=SPREAD, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of who won.
        for k in FIRST:
            some = games(k)
            print(f"{k:32}", len(some), "games, with a line", sum(g.line is not None for g in some), "people", bool(some[-1].contest.people[0]),
                  {s: sum(j[:2] == (k, s) for j in jobs()) for s in SIZES})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W654")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        show(body)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W654 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W654 count is not reproduced")
