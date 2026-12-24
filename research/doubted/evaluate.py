"""Count NBA season ranges with and without the doubt about each team. See ``plan.md``.

    python -m research.doubted.evaluate --data .data/nba --into research/doubted/results.json

Development only: the four seasons were looked at before. No other season is counted. The files of
2022 are opened with those of 2023, and no forecast uses them.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from concurrent.futures import ProcessPoolExecutor
from math import fsum, log
from pathlib import Path

from statseye.core import instant, stamp
from statseye.engine.season import places, replays, yardstick
from statseye.engine.season.competition import REGULAR
from statseye.engine.season.dynamics import STUDIED, said, stands
from statseye.engine.season.providers import Matchup, Strengths
from statseye.engine.season.timeline import Projector
from statseye.engine.season.travel import Clock, clocked

FROZEN, DOUBTED, MARGIN, BOTH = WAYS = ("frozen", "doubted", "margin", "margin and doubt")
CLOSE, WORSE = 0.05, 0.001
BEFORE, NEAR = {FROZEN: 2.605, BOTH: 2.456}, 0.03
"""The earlier count's scores, and how close these have to come to say it is reproduced."""


def _margin(season, doubt: bool) -> Strengths:
    told = Strengths.learned(season, scale=places.SCALE, home=places.HOME)
    if doubt:
        return told
    return Strengths(told.rating, home=told.home, sd=told.sd, note=told.note)


MADE = {
    FROZEN: places.learned,
    DOUBTED: places.unsure,
    MARGIN: lambda season: _margin(season, False),
    BOTH: lambda season: _margin(season, True),
}


def _chance(provider, f) -> float:
    ask = Matchup(f.home, f.away, f.stage, f.neutral)
    return provider.chance(ask) if isinstance(provider, Strengths) else provider.law(ask).wins()


def moment(recipe, at: str, until: str, draws: int, seed: int) -> dict:
    """What every way says at one moment, of each team's wins, the title and the next games."""
    place, at, until = yardstick._own(recipe), instant(at), instant(until)
    held = clocked(place, Clock(at, place.records.competition.zone))
    season = held.read(at).season
    stood = stands(place, at)
    told = {"at": stamp(at), "left": stood["left"], "owed": stood["owed"], "ways": {}}
    if not stood["left"]:
        return told
    played = {t: row.played for t, row in season.table().items()}
    told["played"] = {t: played[t] for t in stood["left"]}
    soon = [f for f in season.fixtures if f.remaining and f.stage == REGULAR
            and f.starts is not None and at < f.starts <= until]  # fmt: skip
    for way, make in MADE.items():
        projector = Projector(held.records, make, draws=draws, seed=seed, partial=held.partial)
        made = projector.at(at)
        if made.refused:
            raise ValueError(f"{place.title} at {stamp(at)}: {made.refused}")
        future, provider = projector.future(made), make(season)
        told["ways"][way] = {
            "wins": {t: replays._amount(future, future.team(t).wins) for t in stood["left"]},
            "title": {t: future.estimate(future.team(t).champion).probability
                      for t in season.competition.ids},
            "games": {f.id: _chance(provider, f) for f in soon},
        }  # fmt: skip
    return told


def _loss(p: float) -> float:
    return -log(min(max(p, 1e-6), 1 - 1e-6))


def season(recipe, *, draws: int, seed: int, workers: int, most: int | None = None) -> dict:
    """Every range, title chance and game of one season, beside what came."""
    if recipe[0] == "nba" and str(recipe[1]) not in STUDIED:
        raise ValueError(f"only {', '.join(STUDIED)} are counted: {recipe[1]} was not looked at")
    with tempfile.TemporaryDirectory() as own:
        place = yardstick.opened(recipe, Path(own))
        when = [(stamp(a), stamp(b)) for a, b in yardstick.moments(place)][:most]
        last = place.read(place.end).season
        assert not [f for f in last.fixtures if f.remaining], "the season is not over"
        table = last.table()
        came = {t: row.won for t, row in table.items()}
        won = {f.id: f.result.winner > 0 for f in last.fixtures
               if f.result is not None and f.stage == REGULAR}  # fmt: skip
        champion = _champion(place)
        name, games = last.competition.season, last.competition.games
    with ProcessPoolExecutor(workers, initializer=yardstick._begin, initargs=(None,)) as pool:
        n = len(when)
        made = list(pool.map(moment, [recipe] * n, *zip(*when, strict=True),
                             [draws] * n, [seed] * n))  # fmt: skip
    ranges, titles, singles = [], [], []
    for one in made:
        for t in one["left"]:
            row = {way: said(x["wins"][t], came[t]) for way, x in one["ways"].items()}
            ranges.append({"at": one["at"], "team": t, "came": came[t],
                           "left": games - one["played"][t] - one["owed"].get(t, 0),
                           "owed": one["owed"].get(t, 0), "said": row})  # fmt: skip
        if one["ways"]:
            titles.append({w: _loss(x["title"][champion]) for w, x in one["ways"].items()})
            for id in one["ways"][FROZEN]["games"]:
                if id in won:
                    singles.append({
                        w: _loss(x["games"][id] if won[id] else 1 - x["games"][id])
                        for w, x in one["ways"].items()
                    })  # fmt: skip
    return {"season": name, "moments": len(made), "over": sum(not x["ways"] for x in made),
            "ranges": ranges, "titles": titles, "games": singles}  # fmt: skip


def _champion(place) -> str:
    """Who won the title, by the competition's own rules once everything is played."""
    projector = Projector(place.records, places.learned, draws=64, seed=1, partial=place.partial)
    future = projector.future(projector.at(place.end))
    (won,) = [t for t in future.season.competition.ids
              if future.estimate(future.team(t).champion).probability == 1]  # fmt: skip
    return won


def _mean(values) -> float:
    held = list(values)
    return fsum(held) / len(held)


def summed(rows, way: str) -> dict:
    x = [r["said"][way] for r in rows]
    return {
        "ranges": len(rows),
        "score": _mean(v["score"] for v in x),
        "stated": _mean(v["mass"] for v in x),
        "held": _mean(v["low"] <= r["came"] <= v["high"] for v, r in zip(x, rows, strict=True)),
        "width": _mean(v["high"] - v["low"] for v in x),
    }


LEFT = ((61, 82), (41, 60), (21, 40), (11, 20), (1, 10))


def judged(seasons: list[dict]) -> dict:
    """Each way by season and over all, each season counted once, and the rule of the plan."""
    by = {}
    for s in seasons:
        by[s["season"]] = {
            way: summed(s["ranges"], way)
            | {"title": _mean(x[way] for x in s["titles"]),
               "games": _mean(x[way] for x in s["games"]), "singles": len(s["games"])}
            for way in WAYS
        }  # fmt: skip
    keys = ("score", "stated", "held", "width", "title", "games")
    every = {way: {k: _mean(told[way][k] for told in by.values()) for k in keys} for way in WAYS}
    pooled = [r for s in seasons for r in s["ranges"]]
    left = {}
    for low, high in LEFT:
        if rows := [r for r in pooled if low <= r["left"] <= high]:
            left[f"{low}-{high}"] = {way: summed(rows, way) for way in WAYS}
    listed = {}
    for name, some in (("all listed", False), ("some not listed", True)):
        if rows := [r for r in pooled if (r["owed"] > 0) == some]:
            listed[name] = {way: summed(rows, way) for way in WAYS}
    apart = {way: every[way]["score"] - was for way, was in BEFORE.items()}
    nearer = sum(told[DOUBTED]["score"] < told[FROZEN]["score"] for told in by.values())
    rule = {
        "nearer in every season": nearer == len(by),
        "holds what it states": abs(every[DOUBTED]["held"] - every[DOUBTED]["stated"]) <= CLOSE,
        "single games no worse": every[DOUBTED]["games"] - every[FROZEN]["games"] <= WORSE,
    }
    return {"seasons": by, "all": every, "by_left": left, "by_schedule": listed,
            "apart_from_before": apart,
            "reproduced": all(abs(x) <= NEAR for x in apart.values()), "nearer_in": nearer, "rule": rule,
            "passed": all(rule.values())}  # fmt: skip


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__)
    ask.add_argument("--data", default=".data/nba")
    ask.add_argument("--plays", default=".data/realtime/plays")
    ask.add_argument("--into", type=Path)
    ask.add_argument("--rows", type=Path, help="keep every range there too")
    ask.add_argument("--draws", type=int, default=4_000)
    ask.add_argument("--workers", type=int, default=4)
    given = ask.parse_args()
    if given.into and given.into.exists():
        raise SystemExit(f"{given.into} is there already, and nothing is counted twice")
    found = []
    for year in STUDIED:
        found.append(season(("nba", year, given.data, [given.plays]), draws=given.draws, seed=42,
                            workers=given.workers))  # fmt: skip
        print(year, found[-1]["moments"], "moments", len(found[-1]["ranges"]), "ranges", flush=True)
    told = judged(found) | {"draws": given.draws, "seed": 42, "status": "development"}
    print(json.dumps(told, indent=1), flush=True)
    for path, body in ((given.into, told), (given.rows, found)):
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(body, indent=1 if body is told else None, sort_keys=True)
                            + "\n")  # fmt: skip


if __name__ == "__main__":
    main()
