"""W635, design: a side is known by all its games, not only by those of the competition asked about.

``own``: ``fit`` on the games of one competition, which learns from nothing else, as W616 to W634 did.
``pool``: ``fit`` on all games of the sides' country, or of Europe, up to the same day.
``aim``: the same games teach how strong a side is, but only those of the competition asked about choose
the settings, set the start, and teach how wide a draw is: many a cup never ends level.
All three are counted on the same later games of that competition. Results of the pool that were out
before a game may be learned from; none after it is.
"""

import csv
import gzip
import inspect
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from math import exp
from pathlib import Path

import numpy as np

from statseye import _rerun, adapt
from statseye.adapt import MEET, NEWCOMER, _search, surprise
from statseye.skill import Kind, Skill

from .newcomers import ROOT, _day, _game, _tidy

KEPT = Path(".data/climb/whole.json")
EDGE = 0.2
EUROPE = ("CL", "CLQ", "EL", "ELQ", "ECLQ", "UCOL")
LANDS = {"England": ("GB1", "FAC", "CGB"), "Spain": ("ES1", "CDR"), "Italy": ("IT1", "CIT"), "Germany": ("L1", "DFB"),
         "Holland": ("NL1", "NLP"), "Russia": ("RU1", "RUP"), "Greece": ("GR1", "GRP"), "Scotland": ("SC1", "SFA"),
         "Denmark": ("DK1", "DKP"), "Ukraine": ("UKR1", "UKRP"), "France": ("FR1",), "Portugal": ("PO1",),
         "Turkey": ("TR1",), "Belgium": ("BE1",)}


def masked():
    """The quick replay, told which games count."""
    text = inspect.getsource(_rerun).replace("from .skill", "from statseye.skill")
    for old, new in (
        ("if asked <= skip:", "if asked <= skip or not self.keep[asked - 1]:"),
        ("        teller = Skill(s)", "        learned = 0\n        teller = Skill(s)"),
        ("            if s.ends and (s.band or margin):",
         "            learned += 1\n            if s.ends and self.told[learned - 1] and (s.band or margin):"),
    ):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    space = {"__name__": "masked"}
    exec(compile(text, "masked", "exec"), space)  # noqa: S102
    return space["plan"]


_plan = masked()


def plan(games, keep, told=None):
    """``keep`` are the games that count, ``told`` those that teach how wide a draw is: all, if left out."""
    out = _plan(games)
    order = sorted(range(len(games)), key=lambda i: (games[i].contest.at, games[i].contest.event))
    out.keep = [bool(keep[i]) for i in order]
    order = sorted(range(len(games)), key=lambda i: (games[i].ready, games[i].contest.event))
    out.told = [told is None or bool(told[i]) for i in order]
    return out


@lru_cache(1)
def every():
    """All games, and the competition of each by its number."""
    some = {c for v in LANDS.values() for c in v} | set(EUROPE)
    out, of = [], {}
    with gzip.open(ROOT / "transfermarkt/games.csv.gz", "rt", encoding="utf8") as f:
        for r in csv.DictReader(f):
            if r["competition_id"] in some and all(r[k].split(".")[0].isdigit() for k in (
                    "home_club_id", "away_club_id", "home_club_goals", "away_club_goals")):
                out.append(_game(r["game_id"], _day(r["date"][:10]), r["season"], r["home_club_id"], r["away_club_id"],
                                 False, int(float(r["home_club_goals"])) - int(float(r["away_club_goals"]))))
                of[r["game_id"]] = r["competition_id"]
    return out, of


def pooled(land, target):
    games, of = every()
    some = set(EUROPE) | (set(LANDS[land]) if land != "Europe" else {v[0] for v in LANDS.values()})
    # A land's pool holds only games in which it has a side, so that it stays small.
    if land != "Europe":
        home = {t for g in games if of[g.contest.event] in LANDS[land] for t in (*g.contest.home, *g.contest.away)}
        games = [g for g in games if of[g.contest.event] in LANDS[land]
                 or (of[g.contest.event] in EUROPE and home & {*g.contest.home, *g.contest.away})]
    games = _tidy([g for g in games if of[g.contest.event] in some])
    return games, [of[g.contest.event] in target for g in games]


def found(games, keep):
    kept = adapt.plan, adapt.begin
    some = [g for g, k in zip(games, keep, strict=True) if k]
    adapt.plan, adapt.begin = lambda g: plan(games, keep, keep), lambda g, home: kept[1](some, home=home)
    try:
        return adapt.fit(games).settings
    finally:
        adapt.plan, adapt.begin = kept


def leagues(games, of):
    """Each side with the league it plays in that season, which its fixtures tell beforehand."""
    first = {v[0]: k for k, v in LANDS.items()}
    member = {(t, g.contest.season): first[of[g.contest.event]] for g in games if of[g.contest.event] in first
              for t in (*g.contest.home, *g.contest.away)}
    out = []
    for g in games:
        c = g.contest
        h, a = ("place:" + member.get((next(iter(x)), c.season), "none") for x in (c.home, c.away))
        # Between two of one league it says nothing.
        out.append(g if h == a else g._replace(contest=replace(c, home={**c.home, h: 1.0}, away={**c.away, a: 1.0})))
    return out


class Told(Skill):
    """Learns how wide a draw is only when told to."""

    ending = True

    def _learn_ends(self, *a):
        if self.ending:
            super()._learn_ends(*a)


def slow(games, keep, s, told, apart=1.0):
    """The summed loss of the games kept, with sides of more than one part. What another competition's
    game says of a side is ``apart`` times as noisy."""
    model, first, total = Told(s), 0, 0.0
    other = replace(s, noise=s.noise * apart)
    done = sorted(range(len(games)), key=lambda i: (games[i].ready, games[i].contest.event))
    for i, g in enumerate(games):
        if not keep[i]:
            continue
        while first < len(done) and games[done[first]].ready <= g.contest.at:
            j = done[first]
            model.ending = told[j]
            model.settings = s if told[j] else other
            model.learn(games[j].contest, games[j].margin)
            first += 1
        model.settings = s
        total += surprise(g, model.forecast(g.contest))
    return total


def edged(games, of):
    """Each competition with a home edge of its own beside the common one: in cups the small side is often host."""
    return [g._replace(contest=replace(g.contest, factors={"home in " + of[g.contest.event]: 1.0})) for g in games]


def placed(games, keep, s, warm=0.2, soft=False):
    """How far leagues are apart, looked for with how far sides are and what a newcomer is."""
    skip, k = int(warm * len(games)), s.kinds["team"]
    count = [x and i >= skip for i, x in enumerate(keep)]

    def lost(at):
        sd = k.sd * exp(0.35 * at[1])
        x = replace(s, kinds={"team": replace(k, sd=sd, new=sd * NEWCOMER * at[2], meet=MEET * at[3]),
                              "place": Kind(k.sd * 2 * exp(0.7 * at[0]))})
        apart = exp(at[4]) if soft else 1.0
        if apart < 1:
            raise ValueError("another competition's game is not worth more")
        return slow(games, count, x, keep, apart) + sum(v * v for v in at) / 2, (x, apart)

    return _search(lost, [0.7, 0.7, 0.7, 0.5] + [1.0] * soft, 0.15, 8)[1][1]


def job(what):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, land, target, size, turn = what
    games, keep = pooled(land, target)
    at = [i for i, k in enumerate(keep) if k]
    after = min(1500, max(400, size))
    room = len(at) - size - after
    if room < 0 or (turn and room < turn * after / 2):
        return None
    if turn:  # The later window ends with the history, and the middle one is halfway.
        go = at[room if turn == 2 or room < after else room // 2]
        games, keep = games[go:], keep[go:]
        at = [i for i, k in enumerate(keep) if k]
    cut, end = at[size], at[size + after - 1] + 1
    # A day is not split between what is learned from and what is asked.
    while games[cut - 1].contest.at == games[cut].contest.at:
        cut -= 1
    past, some = games[:cut], keep[:cut]
    own = [g for g, k in zip(past, some, strict=True) if k]
    later = [k and i >= cut for i, k in enumerate(keep[:end])]
    alone = [g for g, k in zip(games[:end], keep, strict=False) if k]
    n = sum(later)
    s = dict(own=found(own, [True] * len(own)), pool=found(past, [True] * cut), aim=found(past, some))
    out = dict(own=plan(alone, [g.contest.at >= games[cut].contest.at for g in alone]).loss(s["own"]) / n)
    whole = plan(games[:end], later, keep[:end])
    # Three outcomes are not to be compared with two.
    out["pool"] = plan(games[:end], later).loss(s["pool"]) / n if s["own"].band else float("nan")
    out |= {"aim": whole.loss(s["aim"]) / n, "mixed": whole.loss(s["own"]) / n}
    assert bool(s["aim"].band) == bool(s["own"].band)
    edges = edged(leagues(games[:end], every()[1]), every()[1])
    x = replace(s["aim"], factors={f: EDGE for g in edges for f in g.contest.factors})
    # Which would have done better on the past games that both were judged by.
    late = max(own[int(0.2 * len(own))].contest.at, past[int(0.2 * cut)].contest.at)
    was = [k and g.contest.at > late for g, k in zip(past, some, strict=True)]
    before = {"own": plan(own, [g.contest.at > late for g in own]).loss(s["own"])}
    for k in ("edge", "soft"):
        s[k], apart = placed(edges[:cut], some, x, soft=k == "soft")
        out[k] = slow(edges, later, s[k], keep[:end], apart) / n
        before[k] = slow(edges[:cut], was, s[k], some, apart)
        out["pick " + k] = out[k] if before[k] < before["own"] else out["own"]
    out |= dict(apart=apart, before=before, judged=sum(was))
    return dict(name=name, size=len(own), asked=size, pool_size=cut, n=n, **out)


def jobs():
    out = [("European cups", "Europe", EUROPE, z) for z in (200, 400, 1000)]
    for land, some in LANDS.items():
        out += [(f"{land}, league", land, some[:1], z) for z in (200, 400, 1000, 2500)]
        if some[1:]:
            out += [(f"{land}, cups", land, some[1:], z) for z in (100, 200, 400, 1000)]
    return [(*j, t) for j in out for t in range(3)]


if __name__ == "__main__":
    with ProcessPoolExecutor(16) as pool:
        got = [r for r in pool.map(job, sorted(jobs(), key=lambda j: (j[1] != "Europe", -j[3]))) if r]
    KEPT.write_text(json.dumps(got))
    ways = ("edge", "soft", "pick edge", "pick soft")
    print(f"{'':22}", "   own  ", *(f"{w:>9}" for w in ways), " sizes")
    for part in ("cups", "league"):
        names = sorted({r["name"] for r in got if part in r["name"]})
        body = []
        for k in names:
            rs = [r for r in got if r["name"] == k]
            body.append([np.nanmean([r[w] - r["own"] for r in rs]) for w in ways])
            print(f"{k:22} {np.mean([r['own'] for r in rs]):.4f} ", *(f"{1e4 * x:9.1f}" for x in body[-1]), f"{np.median([r['apart'] for r in rs]):5.1f}", len(rs))
        print(f"{'mean of ' + part:30}", *(f"{1e4 * x:9.1f}" for x in np.nanmean(body, axis=0)))
        for z in (100, 200, 400, 1000, 2500):
            rs = [r for r in got if part in r["name"] and r["asked"] == z]
            if rs:
                print(f"   {z:<27}", *(f"{1e4 * np.nanmean([r[w] - r['own'] for r in rs]):9.1f}" for w in ways), len(rs))
    sys.stdout.flush()
