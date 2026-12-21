"""Strengths that are not known for sure and that move during a season. In development.

The forecast that is frozen takes each team to be exactly as good as its results so far say,
for the rest of the season. Its ranges for how many games a team wins hold less often than it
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

from ...core import instant, stamp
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
    FROZEN: "the forecast as it is: every strength exactly as rated, and staying there",
    DOUBT: "each season draws the strengths from what is known of them, and they stay there",
    MOVING: "they are drawn, and move at the pace the rating filter itself reckons with",
    LEARNED: "they are drawn, and move at the pace that did best in the other seasons",
}
FAMILY = (DOUBT, MOVING, LEARNED)
"""What is set beside the frozen forecast. Three comparisons, and no more."""
DEVELOPMENT = "development"
"""What every count of seasons that were looked at before the plan is called."""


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


def _moment(recipe, at, steps, draws, seed) -> dict:
    return spreads(yardstick._own(recipe), instant(at), steps, draws=draws, seed=seed)


def scored(records: Iterable[Mapping], place, end: tuple) -> list[dict]:
    """Every range of wins the frozen forecast gave in the moments that are kept of a season,
    where what came of it is known."""
    return [r for r in reach.lines(records, place, end)
            if r["aim"] == "wins" and r["status"] == "scored"]  # fmt: skip


def ranges(frozen: Iterable[Mapping], made: Mapping[str, Mapping],
           steps: Sequence[float] = STEPS) -> list[dict]:  # fmt: skip
    """Each of those ranges with what every pace gives at the same moment for the same team.
    ``made`` has the spreads of each moment. A moment it lacks is left out whole."""
    found = []
    for r in frozen:
        if r["at"] not in made:
            continue
        team = r["target"]["team"]
        tried = {FROZEN: {k: r["said"][k] for k in ("mean", "low", "high", "mass", "score")}}
        for step in steps:
            tried[name(step)] = said(made[r["at"]][name(step)][team], r["came"])
        found.append({"season": r["season"], "at": r["at"], "team": team, "left": r["left"],
                      "came": r["came"], "said": tried})  # fmt: skip
    return found


def rows(recipe: Sequence, folder: str | Path, *, steps: Sequence[float] = STEPS,
         draws: int = 4_000, seed: int = 42, code: str | None = None, workers: int = 4,
         most: int | None = None, tell: Callable[[str], None] = lambda text: None) -> list[dict]:  # fmt: skip
    """The ranges of one season whose replay is kept, at every pace. Each moment is played out in
    a process of its own."""
    with tempfile.TemporaryDirectory() as own:
        place = yardstick.opened(recipe, Path(own))
        rules = place.records.competition
        kept = f"{place.sport}-{place.competition}-{rules.season}-{replays.inputs(recipe)[:12]}"
        where = reach.kept(Path(folder), kept, draws=draws, seed=seed, code=code)
        records = [replays.read(p) for p in sorted(where.glob("*.json.gz"))]
        if not records:
            raise ValueError(f"{place.title}: nothing is kept in {where}")
        frozen = scored(records, place, replays.end_of(place))
        title = place.title
    moments = sorted({r["at"] for r in frozen})[:most]
    with ProcessPoolExecutor(workers, initializer=_begin) as pool:
        made = dict(zip(moments, pool.map(
            _moment, *zip(*[(list(recipe), at, list(steps), draws, seed) for at in moments],
                          strict=True)), strict=True))  # fmt: skip
    found = ranges(frozen, made, steps)
    tell(f"{title}: {len(found):,} ranges at {len(moments)} moments")
    return found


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
    by: dict[str, list] = {}
    for r in found:
        by.setdefault(r["season"], []).append(r)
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
                        for g, some in _left(found)}}  # fmt: skip


def _left(found: Iterable[Mapping]) -> list[tuple]:
    """The ranges by how many games the team had left, as the frozen forecast is counted: those
    with the most left first."""
    held: dict[tuple, list] = {}
    for r in found:
        held.setdefault(reach.group(r), []).append(r)
    return sorted(held.items(), key=lambda x: -x[0][0])


def words(body: Mapping) -> str:
    """What was counted, to read. It says first that it is development."""
    out = ["# Strengths that move: what past seasons show", "",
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
    return "\n".join(out)


def count(recipes: Iterable[Sequence], folder: str | Path, into: str | Path | None = None, *,
          steps: Sequence[float] = STEPS, draws: int = 4_000, seed: int = 42,
          code: str | None = None, workers: int = 4, most: int | None = None,
          tell: Callable[[str], None] = lambda text: None) -> dict:  # fmt: skip
    """Every season's ranges at every pace, and what they come to. Kept in ``into`` if given."""
    from .. import version

    found = []
    for recipe in recipes:
        found += rows(recipe, folder, steps=steps, draws=draws, seed=seed, code=code,
                      workers=workers, most=most, tell=tell)  # fmt: skip
    body = judged(found, steps) | {"draws": draws, "seed": seed,
                                   "counted_by": version.code.__wrapped__()}  # fmt: skip
    if into is not None:
        into = Path(into)
        into.mkdir(parents=True, exist_ok=True)
        (into / "rows.json").write_text(json.dumps(found, sort_keys=True), encoding="utf-8")
        (into / "report.json").write_text(json.dumps(body, sort_keys=True, indent=1) + "\n",
                                          encoding="utf-8")  # fmt: skip
        (into / "report.md").write_text(words(body) + "\n", encoding="utf-8")
    return body


__all__ = ["DEVELOPMENT", "FAMILY", "FILTER", "STEPS", "WAYS", "chosen", "count", "forecast",
           "judged", "pace", "ranges", "rows", "said", "scored", "spreads", "summed", "words"]  # fmt: skip
