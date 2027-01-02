"""Score forecasts made at half-time from the half-time score.

    python -m research.live.replay develop
    python -m research.live.replay test      # once, after plan.md was committed

Leagues, halves and downloads are those of :mod:`research.small.data`. A league counts where at least
60 games have both scores. Its first 30 games only teach. Every later game is told by the default model
from earlier dates, and then again at half-time.
"""

import argparse
import json
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from research.small.data import DATA, leagues
from research.small.replay import brier, interval, lost, outcome
from statseye.adapt import Live
from statseye.adaptive import league_days
from statseye.midgame import from_here

FIRST, LEAST = 30, 60


def halves(league):
    """The half-time margin of each game, by day and sides."""
    out = {}
    for m in json.loads((DATA / f"raw/{league['id']}.json").read_text("utf-8")):
        by = {r["resultTypeKind"]: (r["pointsTeam1"], r["pointsTeam2"]) for r in m["matchResults"]}
        one, two = by.get("HalfTime"), by.get("After90Minutes")
        if one and two and None not in (*one, *two) and all(0 <= a <= b for a, b in zip(one, two, strict=True)):
            key = m["matchDateTime"][:10], str(m["team1"]["teamId"]), str(m["team2"]["teamId"])
            out[key] = one[0] - one[1], two[0] - two[1]
    return out


def replay(league):
    known, days, model, n, out = halves(league), defaultdict(list), None, 0, []
    games = [g for g in league["games"] if (g["date"], g["home"], g["away"]) in known]
    if len(games) < LEAST:
        return []
    for g in games:
        days[g["date"]].append(g)
    seen = []
    for day in league_days(days):
        for row, g in zip(day.rows, day.games, strict=True):
            if n < FIRST:
                continue
            model = model or Live(seen)
            told = model.forecast(g.contest)
            half, end = known[row["date"], row["home"], row["away"]]
            now = from_here(told, half, 0.5)
            out.append(dict(half=half, came=outcome(end), before=(told.home, told.draw, told.away),
                            now=(now.home, now.draw, now.away)))  # fmt: skip
        for g in day.games:
            if model:
                model.learn(g)
            else:
                seen.append(g)
        n += len(day.games)
    return out


def rates(found):
    """How games ended after each half-time lead, as the plain rule to beat. Leads of 4 and more are one."""
    held = defaultdict(lambda: Counter({0: 1, 1: 1, 2: 1}))
    for rows in found:
        for r in rows:
            held[max(-4, min(4, r["half"]))][r["came"]] += 1
    return {k: tuple(v[i] / v.total() for i in range(3)) for k, v in held.items()}


def report(found, plain):
    flat = [r | {"plain": plain[max(-4, min(4, r["half"]))]} for rows in found for r in rows]
    print(f"{len(flat)} games in {sum(map(bool, found))} leagues")
    for m in ("before", "plain", "now"):
        print(f"  {m:7} half Brier {mean(brier(r[m], r['came']) for r in flat):.5f} "
              f"log loss {mean(lost(r[m], r['came']) for r in flat):.4f}")  # fmt: skip
    for name, f in (("half Brier", brier), ("log loss", lost)):
        gaps = [[f(r["now"], r["came"]) - f(plain[max(-4, min(4, r["half"]))], r["came"]) for r in rows] for rows in found]
        low, high = interval(gaps)
        print(f"  now less plain, {name} {mean(x for g in gaps for x in g):+.5f} [{low:+.5f}, {high:+.5f}]")
    bands = defaultdict(list)
    for r in flat:
        for i, p in enumerate(r["now"]):
            bands[min(9, int(p * 10))].append((p, r["came"] == i))
    for _, v in sorted(bands.items()):
        print(f"  told {mean(p for p, _ in v):.3f} came {mean(c for _, c in v):.3f} of {len(v)}")
    for lead in (-2, -1, 0, 1, 2):
        some = [r for r in flat if r["half"] == lead]
        print(f"  lead {lead:+d}: told", *(f"{mean(r['now'][i] for r in some):.3f}" for i in range(3)), "came",
              *(f"{mean(r['came'] == i for r in some):.3f}" for i in range(3)), f"of {len(some)}")  # fmt: skip


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("half", choices=("develop", "test"))
    half = parser.parse_args().half
    some = [x for x in leagues() if x["sport"] == "soccer"]
    with ProcessPoolExecutor() as pool:
        develop = list(pool.map(replay, [x for x in some if x["half"] == "develop"]))
        found = develop if half == "develop" else list(pool.map(replay, [x for x in some if x["half"] == half]))
    report(found, rates(develop))


if __name__ == "__main__":
    main()
