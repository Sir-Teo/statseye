"""Another history: a season in which some results went another way, beside the season that was.

    app.answer("otherwise", selection, team="GSW", what="reaches first_round")

What went another way is what the selection puts in: results of games that are
over, with ``rewrite``. From the noon after the first of them both seasons are
followed week by week up to the selection's cutoff, from the same draws, so
only what the change touches comes out differently.

Two of those moments answer different questions, and neither is the answer.

* At the first one that has every change, all that came later is still open and
  is played out. That is what the results were worth when they were known.
* At the last, all that came later is as it was. The one thing that differs is
  what was put in, and what follows from it in the table and the bracket.

In between, the same games are played by the same two teams as long as both
would have met. Where somebody else would have got through, the games that were
played have no place. They are left out, named, and those rounds are played by
whoever is in them (see ``change.rewritten``).

How good the teams are taken to be is as it was learned from what happened. With
``learn`` it is worked out again from the results as they are put in, at the
last moment. That takes their scores, and nothing here makes one up.

Nobody can look up what would have happened, so nothing here is ever graded.
"""

from __future__ import annotations

from collections.abc import Mapping
from math import ceil

from ...core import stamp
from ..future import Unsupported
from .change import SeasonComparison, rewritten
from .settle import came_about, listed

MOST = 8
"""How many moments are looked at. Over a long time they are some weeks apart."""
OTHERS = 6


def results(s) -> Mapping[str, Mapping]:
    """The results a selection changes, or why it is not of that kind."""
    put = s.scenario
    if s.turned or put.out or put.move or put.cancel or put.withdrawn:
        raise Unsupported("another history is made of results that went another way, and no more")
    if not put.force:
        raise Unsupported("no result is changed yet. Pick a game that is over")
    if ahead := sorted(id for id, told in put.force.items() if not told.get("rewrite")):
        raise Unsupported(f"{', '.join(ahead)} is put in as a game to come. Another history is of "
                          "games that are over")  # fmt: skip
    return put.force


def moments(app, s, games) -> tuple[list, object]:
    """When the two seasons are looked at, and from which of these on every change is in."""
    place = app.place(s)
    season, begun = place.read(s.cutoff).season, place.read(place.start).season
    noons, known = app._noons(place, s.cutoff), []
    for id in games:
        f = listed(season, id)
        if f is None or f.status != "settled":
            raise Unsupported(f"{id} is not over by then")
        words = place.records.results(begun, season, only=f.id)
        first = words[0].at if words else place.start
        known.append(next((t for t in noons if t >= first), s.cutoff))
    first, whole = min(known), max(known)
    rest = [t for t in noons if t >= first]
    # Counted back from the last, where somebody who goes on week by week has been already.
    days = 7 * max(1, ceil(len(rest) / 7 / (MOST - 2)))
    back = [t for t in rest[::-1][::days] if t < s.cutoff]
    return sorted({first, whole, s.cutoff, *back[: MOST - 3]}), whole


def otherwise(app, s, team: str | None = None, what: str | None = None,
              learn: bool = False) -> dict:  # fmt: skip
    """Both seasons at every moment, and what is different in the end."""
    from .travel import table
    from .views import _ask, _says, _team, _told

    put = results(s)
    place = app.place(s)
    stops, whole = moments(app, s, put)
    base = {k: v for k, v in s.to_dict().items() if k not in ("scenario", "cutoff", "date")}
    here = app.world(s)
    id, what = _team(here, team), _ask(here, what)

    def at_(cutoff):
        season, known = place.read(cutoff).season, {}
        for game, told in put.items():
            f = listed(season, game)
            if f is not None and f.status == "settled":
                known[f.id] = told
        return app.world(
            app.select({**base, "cutoff": stamp(cutoff), "scenario": {"force": known}})
        )

    rows = []
    for cutoff in stops:
        world = here if cutoff == s.cutoff else at_(cutoff)
        row = {"at": stamp(cutoff), "put": len(world.selection.scenario.force)}
        if why := world.refused or world.clash:
            rows.append(row | {"refused": why})
            continue
        told = _told(world, id, what)
        stands = [next((r["place"] for r in table(f.season) if r["team"] == id), None)
                  for f in (world.before, world.after)]  # fmt: skip
        rows.append(row | {
            "simulation": world.after.id, "was": told["was"], "now": told["chance"],
            "change": told.get("change"), "error": told.get("error"), "clear": told.get("clear"),
            "place": stands, "apart": len(world.apart),
        })  # fmt: skip
    before, after = here.before, here.future
    was, now = ({r["team"]: r for r in table(f.season)} for f in (before, after))
    rest = [_told(here, t, what) for t in after.competition.ids if t != id]
    rest = [r for r in rest if r.get("clear")]
    rest.sort(key=lambda r: (-abs(r["change"]), r["team"]))
    apart: dict[tuple, dict] = {}
    for f in map(before.season.fixture, here.apart):
        held = apart.setdefault((f.stage, *sorted(f.sides)), {
            "stage": f.stage, "sides": sorted(f.sides), "games": []})  # fmt: skip
        held["games"].append(f.id)
    return {
        "team": id, "what": what, "says": _says(s.scenario, here.season, here.place),
        "results": [{"game": listed(before.season, g).id, **told} for g, told in put.items()],
        "whole": stamp(whole), "stops": rows,
        "sure": {k: came_about(f.season, id, what) for k, f in (("was", before), ("now", after))},
        "table": [{"team": t, "was": was[t], "now": r} for t, r in now.items()],
        "others": rest[:OTHERS], "moved": len(rest), "apart": list(apart.values()),
        "learned": _learned(app, s, here, id, what) if learn else None,
        "assumes": list(after.plan.assumptions),
    }  # fmt: skip


def _learned(app, s, world, team: str, what: str) -> dict:
    """The same at the last moment, with the ratings worked out again from what was put in."""
    from .dashboard import _asked

    place, season = world.place, world.after.season
    if place.provider is None or hasattr(place.provider, "law"):
        return {"refused": "the chances here are given and not learned from results"}
    # A file that tells only who won teaches by that alone.
    bare = [f.id for f in season.fixtures if f.result is not None and f.result.margin is None]
    if bare and not getattr(place.provider, "winners", False):
        return {"refused": "a rating is learned from by how much a game was won. Give a score for "
                           + ", ".join(bare), "games": bare}  # fmt: skip

    def make():
        future, _ = rewritten(world.before, season, provider=place.chances(season))
        future.plan.warm()
        return future

    future = app._once(("learned", s.id), make)
    event = _asked(future, team)[what]
    told = SeasonComparison(world.before, future).probability(event)
    return {"simulation": future.id, "value": told.after, "was": told.before, "change": told.delta,
            "error": told.standard_error}  # fmt: skip


__all__ = ["MOST", "moments", "otherwise", "results"]
