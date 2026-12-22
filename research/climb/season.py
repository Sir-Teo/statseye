"""Season wins from the filter's strengths, on the ranges the frozen forecast was counted by.

Development: the four seasons were looked at before, and three of them tuned the settings.
"""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from statseye.engine.season import dynamics, replays, yardstick
from statseye.engine.season.providers import Strengths
from statseye.presets import preset
from statseye.skill import Skill

from .model import prepared
from .rotation import attach

ROWS = Path(".archives/dynamics-v3.0/rows.json")
PACES = (0.0, 0.4, 0.8, 1.2, 1.6, 2.0)
"""Points a team's strength moves from one of its games to its next: injuries, trades, form."""
WAYS = [f"whole {p}" for p in PACES]
PLAYS = {"2026": ".archives/nba-plays-2025-26"}


def stamp(at):
    return datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp()


def providers(moments):
    """The strengths of every team at each moment, from what was out by then."""
    held = {}

    def seen(at, book, news):
        teams = sorted(t for t in book._squad if t)
        held[at] = {
            "whole": {t: book.expected(t) for t in teams},
        }, {p: book.rate(p) for t in teams for p in book._squad[t]}

    rows = attach(stops=[stamp(a) for a in moments], seen=seen)
    for m in rows:  # The shipped settings have no home edge of a team's own.
        m.home = [x for x in m.home if x[1] != "edge"]
        if m.then:  # Nothing was asked after the last night, so its boxes were not needed.
            m.then = ([x for x in m.then[0] if x[1] != "edge"], *m.then[1:])
    games = prepared(rows)
    model = Skill(preset("nba"))
    done = sorted(games, key=lambda g: (g[0].ready, g[0].event))
    names = list(rows[0].factors)[2:]
    cursor, found = 0, {}
    for at in sorted(moments, key=stamp):
        t = stamp(at)
        while cursor < len(done) and done[cursor][0].ready <= t:
            r, _, came = done[cursor]
            model.learn(came, r.margin, None if r.line != r.line else r.line)
            cursor += 1
        year = datetime.fromtimestamp(t, UTC)
        model.move(t, str(year.year + (year.month > 6)))
        squads, rate = held[t]
        for way, sides in squads.items():
            parts = {}
            for team, people in sides.items():
                x = sum((m * rate[p] for p, m in people.items()), np.zeros(len(names))) / 5
                parts[team] = {f"team:{team}": 1.0,
                               **{f"player:{p}": m / 48 for p, m in people.items()},
                               **{f"factor:{n}": float(v) for n, v in zip(names, x, strict=True)}}
            for pace in PACES:
                found[at, f"{way} {pace}"] = Strengths.skilled(model, parts, pace=pace)
    return found


def moment(recipe, at, given, draws, seed):
    from statseye.core import instant
    from statseye.engine.season.competition import REGULAR
    from statseye.engine.season.timeline import Projector
    from statseye.engine.season.travel import Clock, clocked

    place = yardstick._own(recipe)
    at = instant(at)
    held = clocked(place, Clock(at, place.records.competition.zone))
    season = held.read(at).season
    left = {t for f in season.fixtures if f.remaining and f.stage == REGULAR for t in f.sides}
    out = {}
    for way, provider in given.items():
        projector = Projector(held.records, provider, draws=draws, seed=seed, partial=held.partial)
        made = projector.at(at)
        if made.refused:
            raise ValueError(made.refused)
        future = projector.future(made)
        out[way] = {t: replays._amount(future, future.team(t).wins)
                    for t in season.competition.ids if t in left}
    return out


def main(most=None):
    rows = json.loads(ROWS.read_text())
    seasons = {}
    for r in rows:
        seasons.setdefault(r["season"], []).append(r)
    moments = sorted({r["at"] for r in rows})
    made = providers(moments)
    result = {}
    for season, some in sorted(seasons.items()):
        ats = sorted({r["at"] for r in some})[:most]
        recipe = ["nba", int(season), ".data/nba", PLAYS.get(season, ".data/realtime/plays")]
        with ProcessPoolExecutor(9, initializer=dynamics._begin) as pool:
            jobs = [pool.submit(moment, recipe, at,
                                {w: made[at, w] for w in WAYS}, 4000, 42)
                    for at in ats]
            got = {at: j.result() for at, j in zip(ats, jobs, strict=True)}
        for r in some:
            if r["at"] in got:
                for way, told in got[r["at"]].items():
                    r["said"][way] = dynamics.said(told[r["team"]], r["came"])
        result[season] = [r for r in some if r["at"] in got]
        print(season, len(result[season]), flush=True)
    Path(".data/climb/season.json").write_text(json.dumps(result))
    report = {}
    for season, some in result.items():
        others = [x for k, x in result.items() if k != season]
        pick = min(WAYS, key=lambda w: np.mean([dynamics.summed(x, w)["score"] for x in others]))
        for r in some:
            r["said"]["skill"] = r["said"][pick]
        report[season] = {w: dynamics.summed(some, w) for w in ("frozen", "pace 0", "skill", *WAYS)}
        report[season]["pace"] = pick
        print(season, pick, {w: {k: round(report[season][w][k], 3) for k in
                                 ("score", "said", "held", "width")}
                             for w in ("frozen", "pace 0", "skill")})
    report["all"] = {w: {k: float(np.mean([report[s][w][k] for s in result]))
                         for k in ("score", "said", "held", "width")}
                     for w in ("frozen", "pace 0", "skill", *WAYS)}
    report["ranges"] = sum(map(len, result.values()))
    left = {}
    for some in result.values():
        for r in some:
            n = r["left"]
            g = next(g for g, lo in (("61+", 61), ("41-60", 41), ("21-40", 21), ("11-20", 11),
                                     ("1-10", 1)) if n >= lo)
            left.setdefault(g, []).append(r)
    report["by_left"] = {g: {w: dynamics.summed(x, w) for w in ("frozen", "pace 0", "skill")}
                         for g, x in left.items()}
    for w, x in report["all"].items():
        print("all", w, {k: round(v, 3) for k, v in x.items()})
    for g, x in report["by_left"].items():
        print(g, {w: {k: round(v, 3) for k, v in y.items()} for w, y in x.items()})
    if most is None:
        Path("research/climb/season.json").write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else None)
