"""Ratings of tennis players from every tour, each player by themself.

There are too many players for the joint filter, and most never meet. Each has a mean and a
variance, starts from their ranking points, and drifts by the day. The result is one number a
player for the joint filter to use as a factor. Settings are fitted by results before April
2025, so before any development or held-out match is scored.
"""

import csv
import json
import sys
from collections import defaultdict
from math import log, sqrt

import numpy as np

from statseye.skill import _phi

from . import data
from .extra import ROOT, _day, people

SPRING, FROM = _day(20250401), _day(20230101)
START = dict(base=-1.8, worth=0.3, sd=0.45, drift=0.02, noise=1.0, surface=0.25)
OUT = data.ROOT / "climb"


def matches(tour, feed=None, dirs=("tennis",)):
    """Every result with the time it counts from.

    The archive has only the week a tournament starts. ``feed`` has the real times of tour
    matches, by winner and loser. Without one a tour match waits 22 days and another 15, which
    is longer than any event lasts.
    """
    out, feed = [], {k: sorted(v) for k, v in (feed or {}).items()}
    for path in sorted(p for d in dirs for p in ROOT.glob(f"{d}/{tour}_matches_*.csv")):
        with path.open(encoding="utf8") as rows:
            for r in csv.DictReader(rows):
                if "W/O" in (r["score"] or "") or not r["winner_id"] or not r["loser_id"]:
                    continue
                start = _day(r["tourney_date"])
                pair = (r["winner_id"], r["loser_id"])
                tour_level = path.stem.count("_") == 2
                ready = start + (22 if tour_level else 15) * 86400
                near = [x for x in feed.get(pair, ())
                        if start - 7 * 86400 <= x[0] <= start + 22 * 86400]
                if near:  # Should the pair have met twice, the later time is the safe one.
                    ready = max(x[1] for x in near)
                out.append((ready, start, int(r["match_num"] or 0), *pair,
                            r["surface"].lower() or "hard"))
    return sorted(out)


class Ratings:
    def __init__(self, v, history):
        self.v, self.history = v, history
        self.held = {}
        self.court = defaultdict(float)

    def points(self, who, at):
        past = self.history.get(who, ())
        now = 0
        for when, _, points in past:
            if when > at:
                break
            now = points
        return now

    def get(self, who, at):
        """Mean, variance and when, with a start from the ranking of that day."""
        if who not in self.held:
            v = self.v
            self.held[who] = [v["base"] + v["worth"] * log(10 + self.points(who, at)),
                              v["sd"] ** 2, at]
        s = self.held[who]
        if at > s[2]:
            s[1] = min(s[1] + self.v["drift"] ** 2 * (at - s[2]) / 86400, 1.0)
            s[2] = at
        return s

    def learn(self, winner, loser, court, at):
        """One result, by moment matching. Returns the chance it had been given."""
        a, b = self.get(winner, at), self.get(loser, at)
        c = self.court
        gap = a[0] - b[0] + c[winner, court] - c[loser, court]
        total = sqrt(self.v["noise"] ** 2 + a[1] + b[1])
        z = gap / total
        p = max(1e-9, _phi(z))
        slope = np.exp(-z * z / 2) / sqrt(2 * np.pi) / p
        bend = slope * (slope + z)
        for s, sign, who in ((a, 1, winner), (b, -1, loser)):
            step = sign * s[1] / total * slope
            s[0] += step
            c[who, court] = 0.98 * c[who, court] + self.v["surface"] * step
            s[1] *= max(0.05, 1 - s[1] / total**2 * bend)
        return p


def fit(tour, rounds=120, seed=0, rows=None, history=None, count=FROM, name="lower"):
    rows = rows or [r for r in matches(tour) if r[0] < SPRING]
    history = history or people(tour)[0]

    def loss(v):
        book, total, n = Ratings(v, history), 0.0, 0
        for ready, _, _, w, x, court in rows:
            p = book.learn(w, x, court, ready)
            if ready > count:
                total -= log(p)
                n += 1
        return total / n

    rng, at, best, step = np.random.default_rng(seed), dict(START), loss(START), 0.3
    print(tour, len(rows), "start", round(best, 5), flush=True)
    for _ in range(rounds):
        v = dict(at)
        for k in rng.choice([k for k in v if k != "base"], 2, replace=False):
            v[k] *= float(np.exp(rng.normal(0, step)))
        got = loss(v)
        if got < best:
            at, best = v, got
        else:
            step = max(0.05, step * 0.97)
    print(tour, "end", round(best, 5), {k: round(x, 4) for k, x in at.items()}, flush=True)
    (OUT / f"{name}-{tour}.json").write_text(json.dumps(at))


def attach(rows, tour, ids, v=None, history=None, dirs=("tennis",)):
    """Each side's rating by the cutoff, home less away, and how unsure they are."""
    v = v or json.loads((OUT / f"lower-{tour}.json").read_text())
    history = history or people(tour)[0]
    feed = defaultdict(list)
    for m in rows:
        h, a = ids.get(m.home[0][0]), ids.get(m.away[0][0])
        feed[(h, a) if m.margin > 0 else (a, h)].append((m.tip, m.ready))
    book, waiting, i = Ratings(v, history), matches(tour, feed, dirs), 0
    for m in rows:
        while i < len(waiting) and waiting[i][0] <= m.cut:
            ready, _, _, w, x, court = waiting[i]
            book.learn(w, x, court, ready)
            i += 1
        sides = []
        for side in (m.home, m.away):
            who, court = ids.get(side[0][0]), side[1][0].rsplit(":", 1)[-1]
            s = book.get(who, m.cut) if who else [v["base"] + v["worth"] * log(10), 0, 0]
            sides.append((s[0] + (book.court[who, court] if who else 0.0), sqrt(s[1])))
        m.factors["rating"] = sides[0][0] - sides[1][0]
    own = leaks(rows, ids, waiting)
    if own:
        raise ValueError(f"{own} matches could have their own result in the rating")
    return i


def leaks(rows, ids, results):
    """How many matches have a result between the same two, from an event under way at the time,
    that counts from before the match's own cutoff."""
    by = defaultdict(list)
    for ready, start, _, w, x, _ in results:
        by[w, x].append((start, ready))
    found = 0
    for m in rows:
        h, a = ids.get(m.home[0][0]), ids.get(m.away[0][0])
        if not h or not a:
            continue
        pair = (h, a) if m.margin > 0 else (a, h)
        met = [x[0] for x in by.get(pair, ()) if x[0] - 7 * 86400 <= m.tip <= x[0] + 22 * 86400]
        # An earlier meeting may count already. It is a leak if this one's own has to be it.
        meetings = sum(ids.get(o.home[0][0]) in pair and ids.get(o.away[0][0]) in pair
                       and o.tip < m.tip and o.ready <= m.cut and (o.margin > 0) ==
                       (ids.get(o.home[0][0]) == pair[0]) for o in rows) if any(
            r <= m.cut for s, r in by.get(pair, ()) if s in met) else 0
        known = sum(r <= m.cut for s, r in by.get(pair, ()) if s in met)
        found += known > meetings
    return found


if __name__ == "__main__":
    fit(sys.argv[1])
