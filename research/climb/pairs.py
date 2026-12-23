"""W671: a pair is told by the strength of each of its two, who also play with others. See plan68.md.

    python -m research.climb.pairs counts
    python -m research.climb.pairs freeze
    python -m research.climb.pairs score     # once
    python -m research.climb.pairs verify
"""

import csv
import json
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import cache, partial
from pathlib import Path

import numpy as np

from statseye import adapt, scores
from statseye.scores import Scored

from . import ratio
from .newcomers import ROOT, _tidy
from .ratio import SHARES, SIZES
from .relations import resampled, told
from .shown import _day, _game

HERE = Path(__file__).parent
# Sets are the margins here and points the totals, so there is no exact score to tell.
FROZEN, RESULT = HERE / "frozen68.json", HERE / "results76.json"
AFTER, WINDOWS, BETWEEN = 600, 12, " / "
WAYS = {"by names of pairs": (False, False), "people counted, as before": (False, True), "each of the two": (True, True)}
KINDS = ("who wins", "beating a margin", "beating a total")
WHAT = {**{k: (6 + i, 3 + i) for i, k in enumerate(KINDS)}, "who wins, beside names of pairs alone": (6, 0)}
WHEN = {"where a pair is new": 1, "where both pairs are known": 0}


def _named(g):
    """The game with the two of each side as its people."""
    c = g.contest
    return g._replace(contest=replace(c, people=tuple(tuple(next(iter(side))[5:].split(BETWEEN)) for side in (c.home, c.away))))


def _pair(event, day, one, two, by, total, out):
    """A match of two pairs, the first by name at home, though nobody is."""
    one, two = (BETWEEN.join(sorted(x)) for x in (one, two))
    if one == two:
        return None
    (h, a), way = sorted((one, two)), 1 if one < two else -1
    g = _game(event, _day(day), day[:4], h, a, True, way * by)
    return g._replace(ready=g.contest.at + 86400.0 * out), total


def _tennis(first, last):
    """Matches of up to three sets. Sets are the margin and the games of both what was scored, a deciding tie-break among them as one.
    All of a tournament carry its first day, and are out one week later, or two for the long ones."""
    out = []
    for year in range(first, last + 1):
        with (ROOT / f"tennisdoubles/atp_matches_doubles_{year}.csv").open(encoding="utf8", errors="replace") as f:
            for r in csv.DictReader(f):
                text = re.sub(r"(\d-\d+)\(\d+\)", r"\1", r["score"].strip())
                if r["best_of"] != "3" or not re.fullmatch(r"\d+-\d+ \d+-\d+( \(?\d+-\d+\)?)?", text):  # Given up, or not begun.
                    continue
                sets = [tuple(map(int, s.strip("()").split("-"))) for s in text.split()]
                by, d = sum(1 if x > z else -1 for x, z in sets), r["tourney_date"]
                won, lost = ([f"{r[f'{w}{i}_name']} {r[f'{w}{i}_id']}" for i in (1, 2)] for w in ("winner", "loser"))
                if by < 1 or len({*won, *lost}) < 4 or min(max(s) for s in sets) < 6:
                    continue
                total = sum(1 if i == 2 and max(s) >= 10 else sum(s) for i, s in enumerate(sets))
                out.append(_pair(f"{r['tourney_id']} {r['match_num']} {won} {lost}", f"{d[:4]}-{d[4:6]}-{d[6:]}", won, lost, by, total, 14 if r["tourney_level"] in "GM" else 7))
    return [x for x in out if x]


def _badminton(kind):
    """The file names one of the second pair twice and the other never. The other is taken to be whom that one played with in the first pair
    of a match of the same tournament, or else of the nearest day. Where there is none the match is left out."""
    with (ROOT / f"badminton/{kind}.csv").open(encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["day"] = "-".join(reversed(r["date"].split("-")))
    met = defaultdict(list)
    for r in rows:
        one, two = r["team_one_player_one"], r["team_one_player_two"]
        for x, y in ((one, two), (two, one)):
            met[x].append((r["tournament"], _day(r["day"]), y))
    out = []
    for r in rows:
        x = r["team_two_player_one"]
        if r["retired"] != "False" or r["winner"] not in "12" or x not in met:
            continue
        other = min(met[x], key=lambda m: (m[0] != r["tournament"], abs(m[1] - _day(r["day"])), m[2]))[2]
        one, two = (r["team_one_player_one"], r["team_one_player_two"]), (x, other)
        sets = [tuple(map(int, s.split("-"))) for i in (1, 2, 3) if re.fullmatch(r"\d+-\d+", s := r[f"game_{i}_score"].strip())]
        by = sum(1 if a > b else -1 for a, b in sets)
        if len({*one, *two}) == 4 and len(sets) > 1 and by and (by > 0) == (r["winner"] == "1"):
            out.append(_pair(f"{r['tournament']} {r['day']} {r['round']} {one} {two}", r["day"], one, two, by, sum(map(sum, sets)), 1))
    return [x for x in out if x]


SPORTS = {
    "tennis": {"tennis doubles, men, 2000 to 2009": partial(_tennis, 2000, 2009), "tennis doubles, men, 2010 to 2020": partial(_tennis, 2010, 2020)},
    "badminton": {f"badminton, {w}": partial(_badminton, k) for w, k in (("men", "md"), ("women", "wd"), ("mixed", "xd"))},
}
USED = {"volleyball": ratio.SPORTS["volleyball"]}
NAMES = tuple(k for v in SPORTS.values() for k in v)


@cache
def games(name):
    held = {r[0].contest.event: r for r in next(v[name] for v in (*SPORTS.values(), *USED.values()) if name in v)()}
    return [Scored(_named(g._replace(measures=None)), float(held[g.contest.event][1])) for g in _tidy([g for g, *_ in held.values()])]


def jobs(names=NAMES):
    out, rng = [], np.random.default_rng(671)
    for name in names:
        n = len(games(name))
        for size in SIZES:
            after = min(AFTER, n - size)
            if after >= 250:
                many = min(WINDOWS, 1 + (n - size - after) // after)
                out += [(name, size, int((n - size - after) * (i + rng.random()) / many), after) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    some = sorted(games(name)[at:at + size + after], key=lambda g: (g.game.contest.at, g.game.contest.event))
    asked = some[size].game.contest.at
    past, rest = [g for g in some[:size] if g.game.ready <= asked], some[size:]
    if len(past) < size / 2:
        return None
    inside = {g.game.contest.event for g in past}
    waiting = sorted((g for g in some if g.game.contest.event not in inside), key=lambda g: (g.game.ready, g.game.contest.event))
    margin_bars, total_bars = (np.floor(np.quantile(x, SHARES)) + 0.5 for x in ([g.game.margin for g in past], [g.total for g in past]))

    def bars(chances, value, at):
        p = np.clip(chances, 1e-6, 1 - 1e-6)
        return -np.log(np.where(value > at, p, 1 - p)).mean()

    out, new, was = [], [], adapt.EACH
    try:
        for adapt.EACH, named in WAYS.values():
            def seen(g, named=named):
                return g if named else g._replace(game=g.game._replace(contest=replace(g.game.contest, people=((), ()))))

            found = scores.fit([seen(g) for g in past])
            assert found.winner.settings.each == adapt.EACH
            model, first, rows, met = found.model(), 0, [], {p for g in past for side in (g.game.contest.home, g.game.contest.away) for p in side}
            for g in rest:
                while first < len(waiting) and waiting[first].game.ready <= g.game.contest.at:
                    model.learn(seen(waiting[first]))
                    met |= {*waiting[first].game.contest.home, *waiting[first].game.contest.away}
                    first += 1
                f, y = model.forecast(seen(g).game.contest), g.game.margin
                rows.append((adapt.surprise(g.game, f.winner), bars([f.winner.above(b) for b in margin_bars], y, margin_bars),
                             bars([f.total.above(b) for b in total_bars], g.total, total_bars)))
                if not out:
                    new.append(not {*g.game.contest.home, *g.game.contest.away} <= met)
            out.append(np.array(rows))
    finally:
        adapt.EACH = was
    week = [(int(g.game.contest.at / 86400 / 365.25), int((g.game.contest.at / 86400 + 3) // 7)) for g in rest]
    return job, np.hstack([*out, np.array(new, float)[:, None]]), week


def measure(sports=SPORTS):
    names = tuple(k for v in sports.values() for k in v)
    with ProcessPoolExecutor(14) as ran:
        got = sorted((r for r in ran.map(one, sorted(jobs(names), key=lambda j: -j[1])) if r), key=lambda r: (names.index(r[0][0]), r[0][1:]))
    body = {}
    for what, (new, old) in WHAT.items():
        for sized, sizes, only in (("all sizes", SIZES, None), *((f"{s} games", (s,), None) for s in SIZES), *((k, SIZES, v) for k, v in WHEN.items() if what == "who wins")):
            by = {}
            for k in names:
                rows = [(job, [x[:, old], x[:, new]], week) for job, x, week in got if job[0] == k and job[1] in sizes]
                if only is not None:
                    rows = [(job, [x[x[:, -1] == only][:, c] for c in (old, new)], [w for w, n in zip(week, x[:, -1], strict=True) if n == only])
                            for job, x, week in got if job[0] == k and job[1] in sizes and (x[:, -1] == only).any()]
                if rows:
                    by[k] = resampled(rows, 1, 0, sizes, seed=671)

            def mean(some):
                return np.mean([v[0] for v in some]), np.mean([v[1] for v in some], axis=0)

            sport = {s: mean([by[k] for k in ks if k in by]) for s, ks in sports.items() if any(k in by for k in ks)}
            body[f"{what}, {sized}"] = {str(k): told(*v) for k, v in by.items()} | {"mean": told(*mean(by.values()))}
            body[f"{what} by sport, {sized}"] = {k: told(*v) for k, v in sport.items()} | {"mean": told(*mean(sport.values()))}
    body["mean loss of who wins: " + ", ".join(WAYS)] = {str(k): np.mean([x[:, (0, 3, 6)].mean(0) for j, x, _ in got if j[0] == k], axis=0).tolist() for k in names}
    body["share of forecasts where a pair is new"] = {str(k): float(np.concatenate([x[:, -1] for j, x, _ in got if j[0] == k]).mean()) for k in names}
    body["counted"] = {str(k): sum(len(r[2]) for r in got if r[0][0] == k) for k in names}
    return body


def settings():
    return dict(ways={k: list(v) for k, v in WAYS.items()}, shares=list(SHARES), windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in NAMES:
            some = games(k)
            sides, people = {s for g in some for s in (*g.game.contest.home, *g.game.contest.away)}, {p for g in some for side in g.game.contest.people for p in side}
            days = [datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=g.game.contest.at) for g in (some[0], some[-1])]
            print(f"{k:36}{len(some):7} pairs {len(sides):5} people {len(people):5} total {np.mean([g.total for g in some]):6.1f} margin {np.mean([abs(g.game.margin) for g in some]):5.2f}",
                  *(f"{d:%Y-%m-%d}" for d in days), adapt._fixed([g.game for g in some]), dict(Counter(j[1] for j in jobs() if j[0] == k)))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W671")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        worst = max(abs(a - b) for a, b in zip(_numbers(json.loads(json.dumps(measure()))), _numbers(json.loads(RESULT.read_text())), strict=True))
        print("largest difference from the W671 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W671 count is not reproduced")
