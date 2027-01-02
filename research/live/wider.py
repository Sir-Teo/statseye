"""Score forecasts made from the score at other minutes, and in other sports than soccer.

    python -m research.live.wider develop
    python -m research.live.wider test      # once, after wider.md was committed

Soccer, ice hockey and handball are leagues of :mod:`research.small.data`, in its halves. The NFL is read
from the play-by-play of nflverse in .data/nflpbp, with 2016 to 2019 to develop on and 2022 to 2025 to test.
"""

import argparse
import csv
import gzip
import json
import os
import random
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import exp
from pathlib import Path
from statistics import mean

from research.small.data import DATA, leagues
from research.small.replay import brier, lost, outcome
from statseye.adapt import Live
from statseye.adaptive import league_days
from statseye.midgame import chances, from_here

FIRST, LEAST, BLOCK = 30, 60, 16
NFL = {"develop": (2016, 2017, 2018, 2019), "test": (2022, 2023, 2024, 2025)}
MINUTES = 15, 30, 45, 60, 75
WIDE = {"soccer": 0.3, "ice-hockey": 0.3, "handball": 1.5, "nfl": 3.0}
"""How far off a lead may be to count as much the same, in the plain rule."""


def _stages(sport, m):
    """The margin at each share of the game, and at the end. Nothing where the scores contradict."""
    by = sorted((r["resultOrderID"], r["pointsTeam1"], r["pointsTeam2"]) for r in m["matchResults"]
                if r["resultTypeKind"] == "HalfTime")  # fmt: skip
    if sport == "handball":  # Its results have no kind, only names.
        by = [(0, r["pointsTeam1"], r["pointsTeam2"]) for r in m["matchResults"] if r["resultName"].startswith("Halbzeit")]
        m = m | {"matchResults": [r | {"resultTypeKind": "After90Minutes"} for r in m["matchResults"] if r["resultName"] == "Endergebnis"]}
    ends = [(r["pointsTeam1"], r["pointsTeam2"]) for r in m["matchResults"] if r["resultTypeKind"] == "After90Minutes"]
    if len(ends) != 1 or None in ends[0]:
        return None
    end = ends[0]
    if sport == "soccer":
        goals = sorted((g["matchMinute"] if g["matchMinute"] is not None else -1, g["scoreTeam1"] or 0, g["scoreTeam2"] or 0)
                       for g in m["goals"])  # fmt: skip
        told = [(0, 0), *((a, b) for _, a, b in goals)]
        step = all(c - a + d - b == 1 and c >= a and d >= b for (a, b), (c, d) in zip(told, told[1:], strict=False))
        if not step or told[-1] != end or any(t < 1 for t, *_ in goals):
            return None
        at = {t / 90: [(0, 0), *((a, b) for u, a, b in goals if u <= t)][-1] for t in MINUTES}
    else:
        parts = {"ice-hockey": 3, "handball": 2}[sport]
        if len(by) != parts - 1:
            return None
        told = [(a, b) for _, a, b in by] + [end]
        if any(None in x for x in told) or any(a > c or b > d for (a, b), (c, d) in zip(told, told[1:], strict=False)):
            return None
        at = {(n + 1) / parts: x for n, x in enumerate(told[:-1])}
    return {k: a - b for k, (a, b) in at.items()}, end[0] - end[1]


def small(league, told_wrong=False):
    """The games of one league with what is known on the way. A soccer league counts where the minutes of nine
    games in ten are complete, or games without goals would be too many."""
    known, n = {}, 0
    for m in json.loads((DATA / f"raw/{league['id']}.json").read_text("utf-8")):
        if not m["matchIsFinished"] or not m["matchDateTime"]:
            continue
        n += 1
        if found := _stages(league["sport"], m):
            known[m["matchDateTime"][:10], str(m["team1"]["teamId"]), str(m["team2"]["teamId"])] = found
    if league["sport"] == "soccer" and len(known) < 0.9 * n:
        return [], {}
    if not told_wrong and sum(not any(at.values()) for at, _ in known.values()) > 0.8 * len(known) > 0:
        return [], {}  # Every game is entered as level all the way.
    return [g for g in league["games"] if (g["date"], g["home"], g["away"]) in known], known


def nfl(half):
    """Four seasons as one league."""
    games, known = [], {}
    for year in NFL[half]:
        by = defaultdict(dict)
        with gzip.open(f".data/nflpbp/{year}.csv.gz", "rt", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["total_home_score"] and r["qtr"] in ("1", "2", "3", "4"):
                    one = by[r["game_id"]]
                    one.update(row=r)
                    one[int(r["qtr"])] = int(float(r["total_home_score"])) - int(float(r["total_away_score"]))
        for one in by.values():
            r = one["row"]
            if not all(q in one for q in (1, 2, 3)):
                continue
            home, away = int(float(r["home_score"])), int(float(r["away_score"]))
            key = r["game_date"], r["home_team"], r["away_team"]
            games.append(dict(date=key[0], season=str(year), home=key[1], away=key[2],
                              home_score=str(home), away_score=str(away)))  # fmt: skip
            known[key] = {q / 4: one[q] for q in (1, 2, 3)}, home - away
    return sorted(games, key=lambda g: (g["date"], g["home"])), known


def replay(given):
    sport, (games, known) = given
    days, model, n, out, seen = defaultdict(list), None, 0, [], []
    if len(games) < LEAST:
        return []
    for g in games:
        days[g["date"]].append(g)
    for day in league_days(days):
        for row, g in zip(day.rows, day.games, strict=True):
            if n < FIRST:
                continue
            model = model or Live(seen)
            told = model.forecast(g.contest)
            at, end = known[row["date"], row["home"], row["away"]]
            for share, lead in at.items():
                old = from_here(told, lead, share)
                out.append(dict(sport=sport, share=share, lead=lead, came=outcome(end),
                                before=(told.home, told.draw, told.away), old=(old.home, old.draw, old.away), now=chances(told, lead, share)))  # fmt: skip
        for g in day.games:
            if model:
                model.learn(g)
            else:
                seen.append(g)
        n += len(day.games)
    return out


def load(half):
    some = [(x["sport"], small(x)) for x in leagues() if x["half"] == half and x["sport"] in WIDE]
    return [(s, g) for s, g in some if len(g[0]) >= LEAST] + [("nfl", nfl(half))]


def rule(rows):
    """How games with about the same lead at the same time ended, counted on the develop half."""
    by = defaultdict(list)
    for r in rows:
        by[r["sport"], r["share"]].append((r["lead"], r["came"]))

    def told(sport, share, lead):
        held = [1.0, 1.0, 1.0] if sport != "nfl" else [1.0, 0.02, 1.0]
        some = by[sport, share]
        lead = max(min(x for x, _ in some), min(max(x for x, _ in some), lead))
        for x, came in some:
            held[came] += exp(-(((x - lead) / WIDE[sport]) ** 2) / 2)
        return tuple(v / sum(held) for v in held)

    kept = {}
    return lambda *key: kept.setdefault(key, None) or kept.__setitem__(key, told(*key)) or kept[key]


def between(groups, seed=20270102, times=10_000):
    """98.75% of the mean over games when blocks of games are drawn again, so that all four sports hold at 95%."""
    sums, rng, some = [(sum(g), len(g)) for g in groups], random.Random(seed), []
    for _ in range(times):
        drawn = rng.choices(sums, k=len(sums))
        some.append(sum(a for a, _ in drawn) / sum(b for _, b in drawn))
    some.sort()
    return some[int(times * 0.00625)], some[int(times * 0.99375)]


def report(found, plain):
    flat = [[r | {"plain": plain(r["sport"], r["share"], r["lead"])} for r in rows] for rows in found if rows]
    for sport in sorted({rows[0]["sport"] for rows in flat}):
        own = [rows for rows in flat if rows[0]["sport"] == sport]
        shares = sorted({r["share"] for r in own[0]})
        size = BLOCK * len(shares)  # All stages of a game are in one block.
        blocks = [rows[n : n + size] for rows in own for n in range(0, len(rows), size)]
        games = sum(map(len, own)) // len(shares)
        print(f"{sport}: {games} games in {len(own)} {'run' if sport == 'nfl' else 'leagues'}, {len(blocks)} blocks")
        for share in shares:
            some = [r for rows in own for r in rows if r["share"] == share]
            print(f"  {share:.2f} played ", "   ".join(f"{m} {mean(brier(r[m], r['came']) for r in some):.5f} {mean(lost(r[m], r['came']) for r in some):.4f}"
                                                       for m in ("before", "plain", "old", "now")))  # fmt: skip
        for other in ("plain", "old"):
            for name, f in (("half Brier", brier), ("log loss", lost)):
                gaps = [[f(r["now"], r["came"]) - f(r[other], r["came"]) for r in rows] for rows in blocks]
                low, high = between(gaps)
                print(f"  all stages, now less {other}, {name} {mean(x for g in gaps for x in g):+.5f} [{low:+.5f}, {high:+.5f}]")
        bands = defaultdict(list)
        for rows in own:
            for r in rows:
                for i, p in enumerate(r["now"]):
                    bands[min(9, int(p * 10))].append((p, r["came"] == i))
        print("  told and came:", ", ".join(f"{mean(p for p, _ in v):.2f} {mean(c for _, c in v):.2f}" for _, v in sorted(bands.items())))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("half", choices=("develop", "test"))
    half = parser.parse_args().half
    with ProcessPoolExecutor(min(4, os.cpu_count())) as pool:
        kept = Path(".data/live-develop.json")  # What the rule was counted on, so that it is the same twice.
        if half == "develop":
            found = list(pool.map(replay, load("develop")))
            kept.write_text(json.dumps(found))
        develop = json.loads(kept.read_text())
        if half == "test":
            found = list(pool.map(replay, load("test")))
    report(found, rule([r for rows in develop for r in rows]))


if __name__ == "__main__":
    main()
