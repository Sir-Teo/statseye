"""W672: contests of many at once, told by strengths of all who take part. See plan69.md.

    python -m research.climb.races counts
    python -m research.climb.races freeze
    python -m research.climb.races score     # once
    python -m research.climb.races correct
    python -m research.climb.races verify    # the corrected count, or the first one with "verify first"
"""

import csv
import json
import os
import sqlite3
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import cache, partial
from pathlib import Path

import numpy as np

from statseye.race import Field, Race, Ran, fit

from .newcomers import ROOT
from .relations import resampled, told
from .shown import _day

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen69.json", HERE / "results77.json"
CORRECTED = HERE / "results77-corrected.json"
"""The same races once more, after the first count was seen to be told part of the result: the skiing file names the skis of many who finished
and of none who fell or missed the second run. What is named with people, or known of them before, now counts in a race only where it is told
of everybody in it. The model is the same. ``RESULT`` is the count as first made."""
SIZES, AFTER, WINDOWS, FEWEST, DAY = (30, 100, 300, 1000), 100, 10, 5, 86400.0
KINDS = ("who wins", "who is ahead of whom", "the first three")
WAYS = ("a race model", "elo tuned on the past", "one strength, no more", "with what is known before")


def _race(event, at, season, who, places, ready, on="", facts=None):
    """None where a race is of no use: hardly anybody finished, or it is not told who won."""
    if len(places) < FEWEST or min(places.values()) != 1:
        return None
    return Ran(Race(event, at, season, who, facts or {}, on), places, ready)


def _nascar(series):
    """Races carry a season and a number but no day, so they are spread evenly from mid February to mid November.
    Who was not running at the end dropped out. The place on the grid is known before."""
    by = defaultdict(list)
    with (ROOT / f"nascar/{series}.csv").open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            by[int(r["Season"]), int(r["Race"])].append(r)
    last, out = Counter(), []
    for season, number in by:
        last[season] = max(last[season], number)
    for (season, number), rows in sorted(by.items()):
        who, places, grid = {}, {}, {}
        for r in sorted((r for r in rows if r["Finish"].isdigit()), key=lambda r: int(r["Finish"])):
            n = r["Driver"].strip()
            if not n or n in who:
                continue
            who[n] = [f"{k}:{v}" for k, v in (("team", r["Team"].strip()), ("make", r["Make"].strip())) if v]
            if r["Start"].isdigit() and int(r["Start"]):
                grid[n] = float(np.log(int(r["Start"])))
            if r["Status"].lower() == "running":
                places[n] = int(r["Finish"])
        at = _day(f"{season}-02-15") + DAY * int(270 * (number - 1) / max(1, last[season] - 1))
        out.append(_race(f"{series} {season}-{number:02}", at, str(season), who, places, at + DAY, rows[0]["Surface"], {"grid": grid} if grid else None))
    return out


def _alpine(which):
    """Who did not make the second run is behind all who did. Who fell or was put out dropped out."""
    by = defaultdict(list)
    with (ROOT / f"alpine/wc{which}.csv").open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            if r["ath_name"] and r["event"] != "Parallel":
                by[r["date"], r["venue"], r["event"]].append(r)
    out = []
    for (day, venue, event), rows in sorted(by.items()):
        who, places = {}, {}
        for r in rows:
            n = r["ath_id"] or r["ath_name"]
            who[n] = [f"nation:{r['ath_country']}"] + ([f"ski:{r['ath_ski']}"] if r["ath_ski"] else [])
            if r["ath_rank"].isdigit():
                places[n] = int(r["ath_rank"])
            elif r["ath_rank"] == "NQ":
                places[n] = 1000
        out.append(_race(f"{which} {day} {venue} {event}", _day(day), rows[0]["season"], who, places, _day(day) + DAY, event))
    return out


def _horses(places_):
    """Horses alone, as this file names no riders. All of a day are out the next day. The weight carried is known before."""
    held = sqlite3.connect(f"file:{ROOT / 'jphorses/all_races_2005-2024.db'}?mode=ro", uri=True)
    held.execute("pragma trusted_schema=off")
    out = []
    marks = ",".join("?" * len(places_))
    for rid, day, course, text in held.execute(f"select rid, date, course, horses from race where place_id in ({marks}) order by date, rid", places_):
        rows = json.loads(text) if text else []
        who, places, load = {}, {}, {}
        for r in rows:
            if str(r[1]).isdigit() and int(r[1]):
                who[str(r[0])], places[str(r[0])], load[str(r[0])] = [], int(r[1]), float(r[4])
        day = day.replace("/", "-")
        if len(who) > 1:
            out.append(_race(f"{rid}", _day(day) + rid % 100, day[:4], who, places, _day(day) + DAY, "turf" if course else "dirt", {"weight": load}))
    return out


SPORTS = {
    "stock cars": {f"stock cars, {k}": partial(_nascar, s) for k, s in (("Cup", "cup"), ("second series", "nxs"), ("trucks", "truck"))},
    "alpine skiing": {"alpine skiing, men": partial(_alpine, "m"), "alpine skiing, women": partial(_alpine, "f")},
    "horse racing": {"horses, Ohi": partial(_horses, ("44",)), "horses, Kochi": partial(_horses, ("54",)),
                     "horses, national tracks": partial(_horses, tuple(f"{i:02}" for i in range(1, 11)))},
}
NAMES = tuple(k for v in SPORTS.values() for k in v)
KNOWN = ("stock cars", "horse racing")
"""Where something is known before a race."""


@cache
def races(name):
    return sorted((r for r in next(v[name] for v in SPORTS.values() if name in v)() if r), key=lambda r: (r.race.at, r.race.event))


def whole(done):
    """The race with only what is told of everybody in it."""
    who = done.race.entries
    kinds = [{k.split(":", 1)[0] for k in with_} for with_ in who.values()]
    keep = set.intersection(*kinds)
    return done._replace(race=replace(done.race, entries={n: [k for k in with_ if k.split(":", 1)[0] in keep] for n, with_ in who.items()},
                                      facts={k: v for k, v in done.race.facts.items() if len(v) == len(who)}))


def jobs():
    out, rng = [], np.random.default_rng(672)
    for name in NAMES:
        n = len(races(name))
        for size in SIZES:
            if n >= size + AFTER:
                many = min(WINDOWS, 1 + (n - size - AFTER) // AFTER)
                out += [(name, size, int((n - size - AFTER) * (i + rng.random()) / many)) for i in range(many)]
    return out


def misses(f, done):
    """The log loss of who won, of who was ahead of whom over all pairs that were told apart, and of being in the first three."""
    place = np.array([done.places.get(n, np.inf) for n in f.names])
    ahead, win = place[:, None] < place, np.array(list(f.win.values()))
    three, was, count = np.clip(list(f.top(3).values()), 1e-9, 1 - 1e-9), np.zeros(len(place)), 0
    for p in np.unique(place[np.isfinite(place)]):
        if count < 3:
            was[place == p] = min(1.0, (3 - count) / (place == p).sum())
            count += (place == p).sum()
    return (-np.log(max(win[place == place.min()].mean(), 1e-12)), -np.log(np.clip(f.pairs[ahead], 1e-12, 1)).mean(),
            -(was * np.log(three) + (1 - was) * np.log(1 - three)).mean())


class Elo:
    """Each is matched with each other one in the race, and moved by the mean of that. How fast, how much is left after a season,
    whether those who dropped out come last or are left out, and how ratings become chances are all chosen on the past races."""

    TRIES = [(k, keep, out) for k in (0.25, 0.5, 1.0, 2.0, 4.0) for keep in (0.7, 0.9, 1.0) for out in (False, True)]
    PULLS = (0.5, 0.75, 1.0, 1.4, 2.0)

    def __init__(self, past):
        order, skip, best = sorted(past, key=lambda r: (r.ready, r.race.event)), len(past) // 4, None
        for way in self.TRIES:
            self._begin(way)
            lost = np.zeros(len(self.PULLS))
            for i, r in enumerate(order):
                if i >= skip:
                    for j, pull in enumerate(self.PULLS):
                        self.pull = pull
                        win, pairs = self._chances(r.race)
                        place = np.array([r.places.get(n, np.inf) for n in r.race.entries])
                        lost[j] -= np.log(max(win[place == place.min()].mean(), 1e-12)) + 5 * np.log(np.clip(pairs[place[:, None] < place], 1e-12, 1)).mean()
                self.learn(r)
            if best is None or lost.min() < best[0]:
                best = lost.min(), way, self.PULLS[int(lost.argmin())]
        self._begin(best[1])
        self.pull = best[2]
        for r in order:
            self.learn(r)

    def _begin(self, way):
        self.way, self.held, self.season = way, {}, None

    def _chances(self, race):
        x = self.pull * np.array([self.held.get(n, 0.0) for n in race.entries])
        win = np.exp(x - x.max())
        return win / win.sum(), 1 / (1 + np.exp(x - x[:, None]))

    def forecast(self, race):
        win, pairs = self._chances(race)
        x = self.pull * np.array([self.held.get(n, 0.0) for n in race.entries])
        f = Field(race.event, tuple(race.entries), x - x.mean(), np.zeros((len(x), len(x))), np.zeros(len(x)))
        vars(f).update({"win": dict(zip(f.names, win.tolist(), strict=True)), "pairs": pairs})
        return f

    def learn(self, done):
        k, keep, out = self.way
        if done.race.season != self.season:
            self.held, self.season = {n: keep * v for n, v in self.held.items()}, done.race.season
        who = [n for n in done.race.entries if out or n in done.places]
        if len(who) < 2:
            return
        x, place = np.array([self.held.get(n, 0.0) for n in who]), np.array([done.places.get(n, np.inf) for n in who])
        was = (place[:, None] < place) + 0.5 * (place[:, None] == place)
        for n, v, up in zip(who, x, (was - 1 / (1 + np.exp(x - x[:, None]))).sum(1), strict=True):
            self.held[n] = float(v + k * up / (len(who) - 1))


def _seen(r, way):
    """The race as each way is given it."""
    if way == "one strength, no more":  # Whoever dropped out comes last, nothing is shared and all races are of a kind.
        return Ran(Race(r.race.event, r.race.at, r.race.season, dict.fromkeys(r.race.entries, ())),
                   {n: r.places.get(n, 10_000) for n in r.race.entries}, r.ready)
    return r if way == "with what is known before" else r._replace(race=replace(r.race, facts={}))


def one(job, first_count=False):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at = job
    some = races(name)[at:at + size + AFTER]
    if not first_count:
        some = [whole(r) for r in some]
    asked, rest = some[size].race.at, some[size:]
    past = [r for r in some[:size] if r.ready <= asked]
    if len(past) < size / 2:
        return None
    inside = {r.race.event for r in past}
    waiting = sorted((r for r in some if r.race.event not in inside), key=lambda r: (r.ready, r.race.event))
    out = []
    for way in WAYS:
        if way == WAYS[3] and not any(name in SPORTS[s] for s in KNOWN):
            out.append(out[0])
            continue
        given = [_seen(r, way) for r in past]
        model, first, rows = Elo(given) if way == WAYS[1] else fit(given).model(), 0, []
        for r in rest:
            while first < len(waiting) and waiting[first].ready <= r.race.at:
                model.learn(_seen(waiting[first], way))
                first += 1
            f = model.forecast(_seen(r, way).race)
            most = max(f.win.values())
            # Where several are as likely, as when nobody was ever seen, the first count took the first named, and files name the winner first.
            best = [max(f.win, key=f.win.get)] if first_count else [n for n, v in f.win.items() if v > most - 1e-9]
            rows.append((*misses(f, r), most, float(np.mean([r.places.get(n) == 1 for n in best]))))
        out.append(np.array(rows))
    return job, np.hstack(out), [(int(r.race.at / DAY / 365.25), int((r.race.at / DAY + 3) // 7)) for r in rest], [len(r.race.entries) for r in rest]


def measure(first_count=False):
    with ProcessPoolExecutor(14) as ran:
        got = sorted((r for r in ran.map(partial(one, first_count=first_count), sorted(jobs(), key=lambda j: -j[1])) if r), key=lambda r: (NAMES.index(r[0][0]), r[0][1:]))
    body, wide = {}, len(KINDS) + 2
    for old, name in ((1, "beside elo"), (2, "beside one strength"), (3, "less that with what is known before")):
        for k, kind in enumerate(KINDS):
            for sized, sizes in (("all sizes", SIZES), *((f"{s} races", (s,)) for s in SIZES)):
                by = {}
                for n in NAMES:
                    rows = [(job, [x[:, old * wide + k], x[:, k]], week) for job, x, week, _ in got if job[0] == n and job[1] in sizes]
                    if rows and (old < 3 or any(n in SPORTS[s] for s in KNOWN)):
                        by[n] = resampled(rows, 1, 0, sizes, seed=672)

                def mean(some):
                    return np.mean([v[0] for v in some]), np.mean([v[1] for v in some], axis=0)

                sport = {s: mean([by[n] for n in ns if n in by]) for s, ns in SPORTS.items() if any(n in by for n in ns)}
                body[f"{kind}, {name}, {sized}"] = {n: told(*v) for n, v in by.items()} | {f"sport: {s}": told(*v) for s, v in sport.items()} | {"mean": told(*mean(sport.values()))}
    for n in NAMES:
        mine = [(x, many) for job, x, _, many in got if job[0] == n]
        x, many = np.vstack([m[0] for m in mine]), np.concatenate([m[1] for m in mine])
        body[f"levels, {n}"] = {w: dict(zip((*KINDS, "chance of the favourite", "favourite won"), x[:, i * wide:(i + 1) * wide].mean(0).tolist(), strict=True)) for i, w in enumerate(WAYS)} | {
            "all alike": float(np.log(many).mean()), "forecasts": len(x)}
    return body


def settings():
    return dict(sizes=list(SIZES), after=AFTER, ways=list(WAYS), windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in NAMES:
            some = races(k)
            print(f"{k:26}{len(some):6} races, {np.mean([len(r.race.entries) for r in some]):5.1f} in each, {1 - sum(len(r.places) for r in some) / sum(len(r.race.entries) for r in some):.3f} out,"
                  f" {len({n for r in some for n in r.race.entries}):6} names, kinds {dict(Counter(r.race.on for r in some))}, {dict(Counter(j[1] for j in jobs() if j[0] == k))}")
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W672")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure(True)
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "correct":
        if CORRECTED.exists():
            raise SystemExit("already corrected for W672")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        CORRECTED.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        first = sys.argv[2:] == ["first"]
        worst = max(abs(a - b) for a, b in zip(_numbers(json.loads(json.dumps(measure(first)))), _numbers(json.loads((RESULT if first else CORRECTED).read_text())), strict=True))
        print("largest difference from the W672 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W672 count is not reproduced")
