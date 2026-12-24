"""Strengths that are not known for sure and that move during a season. In development.

The forecast that is called frozen here takes each team to be exactly as good as its results so
far say, for the rest of the season. It was the application's for the NBA until December 24, 2026,
and is ``places.learned``. Its ranges for how many games a team wins hold less often than it
says. Here the same ratings are played out otherwise: each simulated season draws every team's
strength from what the rating filter knows of it, and lets it move from each of the team's
games to its next.

    python -m statseye.engine.season dynamics --nba 2023 2024 2025 2026 --from FOLDER

How fast a strength moves is one number. It is tried at a few values that were written down
before anything was counted, as multiples of the pace the rating filter itself reckons with.
Which of them a season is judged by is chosen without that season: by the others alone.

Nothing here is the forecast that any view tells. See ``docs/dynamics.md`` for the plan, and
for what counting past seasons can and cannot show.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from math import fsum, sqrt
from pathlib import Path

from ...core import canonical, digest, instant, stamp
from . import reach, replays, yardstick
from .providers import Strengths

FILTER = sqrt(0.004)
"""The step the rating filter adds to what it does not know of a team after each game, in its
own unit. It is ``statseye.strength``'s, and nothing here changes it."""
STEPS = (0.0, 0.5, 1.0, 1.5, 2.0, 2.5)
"""The paces that are tried, as multiples of the filter's. Fixed by the plan."""
OWN = 1.0
"""The multiple that is the filter's own pace. It needs nothing fitted."""
FROZEN, DOUBT, MOVING, LEARNED = "frozen", "doubt", "moving", "learned"
WAYS = {
    FROZEN: "the NBA's until December 24, 2026: every strength exactly as rated, and staying there",
    DOUBT: "each season draws the strengths from what is known of them, and they stay there",
    MOVING: "they are drawn, and move at the pace the rating filter itself reckons with",
    LEARNED: "they are drawn, and move at the pace that did best in the other seasons",
}
FAMILY = (DOUBT, MOVING, LEARNED)
"""What is set beside the frozen forecast. Three comparisons, and no more."""
DEVELOPMENT, PARTIAL = "development", "partial"
"""What a count of seasons that were looked at before the plan is called, and one of only some of
their moments, which is a try and no count."""
STUDIED = ("2023", "2024", "2025", "2026")
"""The NBA seasons that were looked at before the plan. No other is counted here: one that nobody
has looked at would be spent by it, and nothing here can keep it apart as a test has to."""


def name(step: float) -> str:
    return f"pace {step:g}"


def pace(step: float, scale: float) -> float:
    """A multiple of the filter's pace, in points."""
    return step * FILTER * scale


def forecast(step: float) -> Callable:
    """The ratings of a season as the place's own forecast learns them, with their doubt, moving
    at a multiple of the filter's pace."""
    from .places import HOME, SCALE

    def made(season) -> Strengths:
        return Strengths.learned(season, scale=SCALE, home=HOME, pace=pace(step, SCALE))

    return made


def spreads(place, at: datetime, steps: Sequence[float] = STEPS, *, draws: int = 4_000,
            seed: int = 42) -> dict[str, dict[str, list]]:  # fmt: skip
    """For each pace and each team with games left, the chance of each number of wins at the end
    of the regular season, as known at a moment."""
    from .competition import REGULAR
    from .timeline import Projector
    from .travel import Clock, clocked

    at = instant(at)
    held = clocked(place, Clock(at, place.records.competition.zone))
    season = held.read(at).season
    left = {t for f in season.fixtures if f.remaining and f.stage == REGULAR for t in f.sides}
    found = {}
    for step in steps:
        projector = Projector(held.records, forecast(step), draws=draws, seed=seed,
                              partial=held.partial)  # fmt: skip
        made = projector.at(at)
        if made.refused:
            raise ValueError(f"{place.title} at {stamp(at)}: {made.refused}")
        future = projector.future(made)
        found[name(step)] = {
            t: replays._amount(future, future.team(t).wins)
            for t in season.competition.ids if t in left}  # fmt: skip
    return found


def said(chances: Sequence[Sequence[float]], came: int) -> dict:
    """A spread of wins beside what came: its range, how much of it the range holds, and how far
    all of it was off. The same as the frozen forecast is counted by."""
    low, high, mass = map(float, replays.between(chances))
    return {"mean": fsum(v * p for v, p in chances), "low": low, "high": high, "mass": mass,
            "score": replays.ranked(chances, came)}  # fmt: skip


def _begin() -> None:
    yardstick._begin(None)


def stands(place, at: datetime) -> dict:
    """How the schedule stood at a moment: who has games left in the regular season, how many games
    the rules owe each team that nobody had listed yet, and how many games there are to be."""
    from .competition import REGULAR
    from .travel import Clock, clocked

    rules = place.records.competition
    season = clocked(place, Clock(instant(at), rules.zone)).read(instant(at)).season
    return {
        "left": sorted({t for f in season.fixtures if f.remaining and f.stage == REGULAR
                        for t in f.sides}),
        "owed": {t: n for t, n in sorted(season.audit().short.items()) if n},
        "whole": rules.games,
    }  # fmt: skip


def _moment(recipe, at, steps, draws, seed) -> tuple[dict, dict]:
    place = yardstick._own(recipe)
    return spreads(place, instant(at), steps, draws=draws, seed=seed), stands(place, instant(at))


def scored(records: Iterable[Mapping], place, end: tuple) -> list[dict]:
    """Every range of wins the frozen forecast gave in the moments that are kept of a season,
    where what came of it is known."""
    return [r for r in reach.lines(records, place, end)
            if r["aim"] == "wins" and r["status"] == "scored"]  # fmt: skip


def ranges(frozen: Iterable[Mapping], made: Mapping[str, Mapping],
           steps: Sequence[float] = STEPS) -> list[dict]:  # fmt: skip
    """Each of those ranges with what every pace gives at the same moment for the same team.

    ``made`` has the spreads of each moment. The two have to be of the very same moments and
    teams: a range that only one way of forecasting has is refused and never left out.
    ``owed`` is how many games of the team nobody had listed yet. Its forecast is of so many
    fewer than what came was counted on.
    """
    frozen, found, steps = list(frozen), [], list(steps)
    mine = [(r["at"], r["target"]["team"]) for r in frozen]
    if len(set(mine)) != len(mine):
        raise ValueError("the same team is there twice at one moment")
    for step in steps:
        theirs = {(at, team) for at, told in made.items() for team in told[name(step)]}
        if apart := sorted(theirs ^ set(mine)):
            at, team = apart[0]
            raise ValueError(f"{len(apart)} ranges are of only one way of forecasting, the first "
                             f"{team} at {at}. None is left out")  # fmt: skip
    for r, (at, team) in zip(frozen, mine, strict=True):
        tried = {FROZEN: {k: r["said"][k] for k in ("mean", "low", "high", "mass", "score")}}
        for step in steps:
            tried[name(step)] = said(made[at][name(step)][team], r["came"])
        found.append({"season": r["season"], "at": at, "team": team, "played": r["played"],
                      "left": r["left"], "owed": r["owed"], "came": r["came"], "said": tried})  # fmt: skip
    return found


def intake(recipe: Sequence, folder: str | Path, *, draws: int = 4_000, seed: int = 42,
           code: str | None = None) -> tuple[list[dict], dict]:  # fmt: skip
    """The frozen forecast's ranges of one season whose replay is kept, and what they are from.

    Nothing is played out for it. The replay has to be whole (see ``replays.taken``). Every moment
    of the season is accounted for: it has a range for each team with games left, or the forecast
    was refused then, or the regular season was over.
    """
    from .places import unsure

    if recipe[0] == "nba" and str(recipe[1]) not in STUDIED:
        raise ValueError(f"the NBA season {recipe[1]} was not looked at before the plan, and this "
                         f"counts only those that were: {', '.join(STUDIED)}")  # fmt: skip
    with tempfile.TemporaryDirectory() as own:
        place = yardstick.opened(recipe, Path(own))
        rules, files = place.records.competition, replays.inputs(recipe)
        where = reach.kept(folder, f"{place.sport}-{place.competition}-{rules.season}-{files[:12]}",
                           draws=draws, seed=seed, code=code)  # fmt: skip
        records = replays.taken(place, where, files, draws=draws, seed=seed)
        if replays.as_kept(place, records).provider is unsure:
            raise ValueError(f"{place.title}: what is kept in {where} was forecast with the doubt "
                             "about each team, and is not the frozen forecast")  # fmt: skip
        wins = [r for r in reach.lines(records, place, replays.end_of(place)) if r["aim"] == "wins"]
        there: dict[str, set] = {}
        for r in wins:
            there.setdefault(r["at"], set()).add(r["target"]["team"])
        refused, over = [], []
        for one in records:
            at = one["issued"]["at"]
            if reach.FORECAST in one["issued"]["refused"]:
                refused.append(at)
            elif not (left := set(stands(place, instant(at))["left"])):
                over.append(at)
            elif there.get(at) != left:
                raise ValueError(f"{place.title} at {at}: {len(left)} teams have games left, and "
                                 f"{len(there.get(at, ()))} have a range")  # fmt: skip
    frozen = [r for r in wins if r["status"] == "scored"]
    return frozen, {
        "season": rules.season, "title": place.title, "code": records[0]["code"], "inputs": files,
        "draws": draws, "seed": seed, "moments": len(records),
        # The names of what was issued at each moment, which are made of all that was said.
        "issued": digest(canonical([r["id"] for r in records])),
        "refused": refused, "over": len(over), "ranges": len(frozen),
        "unsettled": len(wins) - len(frozen), "short": sum(r["owed"] > 0 for r in frozen),
        "short_moments": len({r["at"] for r in frozen if r["owed"]}),
    }  # fmt: skip


def season(recipe: Sequence, folder: str | Path, *, steps: Sequence[float] = STEPS,
           draws: int = 4_000, seed: int = 42, code: str | None = None, workers: int = 4,
           most: int | None = None,
           tell: Callable[[str], None] = lambda text: None) -> tuple[list[dict], dict]:  # fmt: skip
    """The ranges of one season whose replay is kept, at every pace, and what they are from. Each
    moment is played out in a process of its own. ``most`` takes the first moments only, to try."""
    frozen, told = intake(recipe, folder, draws=draws, seed=seed, code=code)
    moments = sorted({r["at"] for r in frozen})[:most]
    some = [r for r in frozen if r["at"] in set(moments)]
    with ProcessPoolExecutor(workers, initializer=_begin) as pool:
        made = dict(zip(moments, pool.map(
            _moment, *zip(*[(list(recipe), at, list(steps), draws, seed) for at in moments],
                          strict=True)), strict=True))  # fmt: skip
    found = ranges(some, {at: x for at, (x, _) in made.items()}, steps)
    for r in found:
        if r["owed"] != made[r["at"]][1]["owed"].get(r["team"], 0):
            raise ValueError(f"{r['team']} at {r['at']} is owed another number of games now")
    tell(f"{told['title']}: {len(found):,} ranges at {len(moments)} moments")
    return found, told | {"ranges": len(found)}


def rows(recipe: Sequence, folder: str | Path, **how) -> list[dict]:
    """Only the ranges of ``season``."""
    return season(recipe, folder, **how)[0]


# What it comes to.


def _mean(values: Iterable[float]) -> float:
    held = list(values)
    return fsum(held) / len(held)


def summed(some: Sequence[Mapping], way: str) -> dict:
    """How one way of forecasting did over some ranges."""
    held = [r["said"][way] for r in some]
    inside = [x["low"] <= r["came"] <= x["high"] for r, x in zip(some, held, strict=True)]
    return {"ranges": len(some), "score": _mean(x["score"] for x in held),
            "said": _mean(x["mass"] for x in held), "held": sum(inside) / len(some),
            "width": _mean(x["high"] - x["low"] for x in held)}  # fmt: skip


def chosen(by: Mapping[str, Sequence[Mapping]], out: str, steps: Sequence[float] = STEPS) -> float:
    """The pace that was nearest over every season but one: the lowest score, with each season
    counted once. Of two that are as near, the slower. The season left out has no say."""
    others = [some for season, some in by.items() if season != out]
    if not others:
        raise ValueError("a pace is chosen by other seasons, and there is none")
    return min(steps, key=lambda s: (_mean(summed(some, name(s))["score"] for some in others), s))


def judged(found: Iterable[Mapping], steps: Sequence[float] = STEPS) -> dict:
    """Each way of forecasting over every season: by itself, and each season counted once.

    ``learned`` is judged in each season by the pace the others chose. What is said of it is
    therefore of a pace that never saw the season it is scored on.
    """
    found, by = list(found), {}
    for r in found:
        by.setdefault(r["season"], []).append(r)
    if len({(r["season"], r["at"], r["team"]) for r in found}) != len(found):
        raise ValueError("the same range is there twice")
    if len(by) < 2:
        raise ValueError("it takes two seasons: a pace is chosen by one and judged in another")
    picks = {season: chosen(by, season, steps) for season in by}
    ways = {FROZEN: lambda season: FROZEN, DOUBT: lambda season: name(0.0),
            MOVING: lambda season: name(OWN), LEARNED: lambda season: name(picks[season])}  # fmt: skip
    seasons = {
        season: {way: summed(some, pick(season)) for way, pick in ways.items()}
        | {"paces": {name(s): summed(some, name(s)) for s in steps}, "chosen": picks[season]}
        for season, some in sorted(by.items())}  # fmt: skip
    every = {way: {k: _mean(told[way][k] for told in seasons.values())
                   for k in ("score", "said", "held", "width")}
             | {"ranges": sum(told[way]["ranges"] for told in seasons.values()),
                # In how many seasons it was nearer than the frozen forecast.
                "nearer": sum(told[way]["score"] < told[FROZEN]["score"]
                              for told in seasons.values())}
             for way in ways}  # fmt: skip
    return {"status": DEVELOPMENT, "seasons": seasons, "all": every, "steps": list(steps),
            "filter": FILTER, "family": list(FAMILY), "ways": WAYS,
            "by_left": {reach.called(g): {way: summed(some, FROZEN if way == FROZEN else pick)
                                          for way, pick in ((FROZEN, FROZEN), (DOUBT, name(0.0)),
                                                            (MOVING, name(OWN)))}
                        for g, some in _left(found)},
            "by_schedule": {k: _apart([r for r in found if (r["owed"] > 0) == short], ways)
                            for k, short in ((WHOLE, False), (SHORT, True))}}  # fmt: skip


WHOLE, SHORT = "whole", "short"


def _apart(some: Sequence[Mapping], ways: Mapping[str, Callable]) -> dict | None:
    """The ranges whose team had every game listed, or those that had not, each range counted once.
    It is told beside the result and is none: they are of different distances to the end, too."""
    if not some:
        return None
    seasons = sorted({r["season"] for r in some})
    by = {s: [r for r in some if r["season"] == s] for s in seasons}
    told = {}
    for way, pick in ways.items():
        held = [r | {"said": {way: r["said"][pick(r["season"])]}} for r in some]
        told[way] = summed(held, way) | {"nearer": sum(
            summed(own, pick(s))["score"] < summed(own, FROZEN)["score"] for s, own in by.items())}  # fmt: skip
    return {"ranges": len(some), "seasons": seasons, "ways": told}


def _left(found: Iterable[Mapping]) -> list[tuple]:
    """The ranges by how many games the team had left, as the frozen forecast is counted: those
    with the most left first."""
    held: dict[tuple, list] = {}
    for r in found:
        held.setdefault(reach.group(r), []).append(r)
    return sorted(held.items(), key=lambda x: -x[0][0])


def words(body: Mapping) -> str:
    """What was counted, to read. It says first that it is development."""
    tried = body["status"] == PARTIAL
    out = ["# Strengths that move: what past seasons show", "",
           "**A try, of only some moments of each season.** It is no count, and is not kept."
           if tried else
           "**Development.** These seasons were looked at before the plan was written. Nothing "
           "here is a test, and no forecast is changed by it.", "",
           "| | Ranges | Score | Said to hold | Held | Width | Nearer than frozen in |",
           "|---|---|---|---|---|---|---|"]  # fmt: skip
    n = len(body["seasons"])
    for way, x in body["all"].items():
        nearer = "" if way == FROZEN else f"{x['nearer']} of {n} seasons"
        out.append(f"| {way}: {body['ways'][way]} | {x['ranges']:,} | {x['score']:.3f} | "
                   f"{x['said']:.0%} | {x['held']:.0%} | {x['width']:.1f} | {nearer} |")  # fmt: skip
    out += ["", "Each season counts once. The score is how far a spread of wins was from what "
            "came, in games: lower is nearer.", "", "## Each season", "",
            "| Season | Way | Score | Said | Held | Width |", "|---|---|---|---|---|---|"]  # fmt: skip
    for season, told in body["seasons"].items():
        for way in body["ways"]:
            x = told[way]
            more = f" (pace {told['chosen']:g}, chosen by the others)" if way == LEARNED else ""
            out.append(f"| {season} | {way}{more} | {x['score']:.3f} | {x['said']:.0%} | "
                       f"{x['held']:.0%} | {x['width']:.1f} |")  # fmt: skip
    out += ["", "## Each pace, in each season", "",
            "| Season | " + " | ".join(name(s) for s in body["steps"]) + " |",
            "|---|" + "---|" * len(body["steps"])]  # fmt: skip
    for season, told in body["seasons"].items():
        out.append(f"| {season} | " + " | ".join(
            f"{told['paces'][name(s)]['score']:.3f}, held {told['paces'][name(s)]['held']:.0%}"
            for s in body["steps"]) + " |")  # fmt: skip
    out += [
        "",
        "## By how many games were left",
        "",
        "| Games left | Way | Ranges | Said | Held | Width |",
        "|---|---|---|---|---|---|",
    ]
    for left, told in body["by_left"].items():
        for way, x in told.items():
            out.append(f"| {left} | {way} | {x['ranges']:,} | {x['said']:.0%} | {x['held']:.0%} | "
                       f"{x['width']:.1f} |")  # fmt: skip
    out += ["", "## Where games were not listed yet", "",
            "What came is counted on every game of the season. Where nobody had listed some of a "
            "team's games, its forecast is of so many fewer, whichever way it was made. These are "
            "told apart and are no result: they are nearer to the start of a season as well.", "",
            "| The team's games | Way | Ranges | Score | Said | Held | Nearer than frozen in |",
            "|---|---|---|---|---|---|---|"]  # fmt: skip
    for k, told in body["by_schedule"].items():
        for way, x in (told or {"ways": {}})["ways"].items():
            nearer = "" if way == FROZEN else f"{x['nearer']} of {len(told['seasons'])} seasons"
            out.append(f"| {'all listed' if k == WHOLE else 'some not listed'} | {way} | "
                       f"{x['ranges']:,} | {x['score']:.3f} | {x['said']:.0%} | {x['held']:.0%} | "
                       f"{nearer} |")  # fmt: skip
    if body.get("from"):
        out += ["", "## What it was counted from", "",
                "| Season | Moments | Refused | After the last game | Ranges | Not settled | "
                "With games not listed | Code | Files | Issued |",
                "|---|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
        out += [f"| {x['season']} | {x['moments']} | {len(x['refused'])} | {x['over']} | "
                f"{x['ranges']:,} | {x['unsettled']} | {x['short']} at {x['short_moments']} moments "
                f"| {x['code'][:12]} | {x['inputs'][:12]} | {x['issued'][:12]} |"
                for x in body["from"]]  # fmt: skip
    return "\n".join(out)


def count(recipes: Iterable[Sequence], folder: str | Path, into: str | Path | None = None, *,
          steps: Sequence[float] = STEPS, draws: int = 4_000, seed: int = 42,
          code: str | None = None, workers: int = 4, most: int | None = None,
          tell: Callable[[str], None] = lambda text: None) -> dict:  # fmt: skip
    """Every season's ranges at every pace, and what they come to. Kept in ``into`` if given.

    A try with ``most`` is never kept, and what is kept is never written over.
    """
    from .. import version

    recipes = [tuple(r) for r in recipes]
    if into is not None and most is not None:
        raise ValueError("a try of some moments is printed and not kept: give --most or --into")
    if into is not None and (Path(into) / "report.json").exists():
        raise ValueError(f"{into} has a report already, and none is written over. Name another")
    if len({canonical(list(map(str, r))) for r in recipes}) != len(recipes):
        raise ValueError("a season is given twice")
    found, sources = [], []
    for recipe in recipes:
        some, told = season(recipe, folder, steps=steps, draws=draws, seed=seed, code=code,
                            workers=workers, most=most, tell=tell)  # fmt: skip
        if told["season"] in [x["season"] for x in sources]:
            raise ValueError(f"{told['title']} is given twice")
        found, sources = found + some, [*sources, told]
    body = judged(found, steps) | {"draws": draws, "seed": seed, "from": sources,
                                   "counted_by": version.code.__wrapped__()}  # fmt: skip
    if most is not None:
        body["status"] = PARTIAL
    if into is not None:
        into = Path(into)
        into.mkdir(parents=True, exist_ok=True)
        (into / "rows.json").write_text(json.dumps(found, sort_keys=True), encoding="utf-8")
        (into / "report.json").write_text(json.dumps(body, sort_keys=True, indent=1) + "\n",
                                          encoding="utf-8")  # fmt: skip
        (into / "report.md").write_text(words(body) + "\n", encoding="utf-8")
    return body


__all__ = ["DEVELOPMENT", "FAMILY", "FILTER", "PARTIAL", "STEPS", "STUDIED", "WAYS", "chosen",
           "count", "forecast", "intake", "judged", "pace", "ranges", "rows", "said", "scored",
           "season", "spreads", "stands", "summed", "words"]  # fmt: skip
