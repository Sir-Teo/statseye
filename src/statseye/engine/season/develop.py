"""How somebody's judgment is changing: their own answers in the order they gave them.

    app.answer("develop", selection)

The record says how somebody has done over everything. This says whether it is getting
better, by setting the answers they gave lately beside the ones before. It takes the answers
that count as their own from every way of playing a season gone by: a round behind a clock,
a question that was dealt without a name, and a team on a day with a week on.

A chance of a game and a chance of how a season ends are never put together, and a range is
on a scale of its own. Answers go in the order they were given, by the clock on the wall.

Whether somebody got better is said only where the answers can carry it: ``ENOUGH`` on each
side, and a difference of more than ``CLEAR`` times what chance alone leaves open. Anything
less is said to be open, with how many answers there are. Nothing of a forecast is in here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from math import fsum, sqrt

from ...core import instant
from . import blind, weekon
from .record import CLEAR, ENOUGH, FEW, counted
from .settle import NO, YES

KINDS = {"game": "who wins a game", "season": "how a season ends"}
"""What a chance can be of. The two are never added up."""
WAYS = {"round": "a round behind a clock", "blind": "a question without a name",
        "weekon": "a team on a day, and a week on"}  # fmt: skip
STRETCH = 10
"""How many answers are set side by side as one stretch."""
BETTER, WORSE, OPEN, EARLY = "better", "worse", "open", "early"
SAYS = {
    BETTER: "your later answers were nearer, by more than chance alone leaves open",
    WORSE: "your later answers were further off, by more than chance alone leaves open",
    OPEN: "the difference is within what chance alone does with this many answers",
    EARLY: "there are too few answers yet to set the later ones beside the earlier",
}


def answers(app, who: str | None = None) -> tuple[list[dict], list[dict], list[dict]]:
    """Every chance of somebody's own that is settled and told, every range, and every answer
    said again a week on: each with when it was given, in that order."""
    chances, ranges, again = [], [], []
    for x in counted(app, who)[0]:
        row = {"way": "round", "wall": x.get("wall") or x["at"], "season": [x["sport"],
               x["competition"], x["season"]], "came": x["came"], "basis": list(x["basis"])}  # fmt: skip
        if x["chance"] is None:
            ranges.append(row | {"low": x["low"], "high": x["high"], "what": "chance"})
        else:
            kind = "game" if x["ask"]["kind"] == "games" else "season"
            chances.append(row | {"kind": kind, "chance": x["chance"],
                                  "score": (x["chance"] - x["came"]) ** 2})  # fmt: skip
    if who is None:  # These are played alone.
        chances += _dealt(app)
        mine, wide, twice = _weeks(app)
        chances, ranges, again = chances + mine, ranges + wide, again + twice
    order = lambda x: (instant(x["wall"]), x["way"], x["season"])  # noqa: E731
    return sorted(chances, key=order), sorted(ranges, key=order), sorted(again, key=order)


def _dealt(app) -> list[dict]:
    """The last chance of each question that was dealt, given without knowing whose it was."""
    found, on = [], app.blind
    for b in app.blinds:
        if not (b.over or on is None or b.id != on.id) or app.here(b) is None:
            continue
        stands = app.stood(b.place, b.ask, app.whole[b.place].end)["stands"]
        if stands not in (YES, NO):
            continue
        own = [x for x in b.said if x["chance"] is not None and b.counts(x) is None
               and x["clue"] in blind.CLUE]  # fmt: skip
        if own:
            last = own[-1]
            found.append({"way": "blind", "wall": last["wall"], "season": list(b.place[:3]),
                          "came": stands == YES, "basis": [],
                          "kind": "game" if b.kind == "game" else "season",
                          "chance": last["chance"],
                          "score": (last["chance"] - (stands == YES)) ** 2})  # fmt: skip
    return found


def _weeks(app) -> tuple[list[dict], list[dict], list[dict]]:
    """What was said of a team on a day, and again a week on, where it is somebody's own and
    what came of it has been told."""
    chances, ranges, again = [], [], []
    current = weekon.on(app)
    for w in weekon.all_(app):
        if w.first is None or app.here(w) is None or w.aided.get("first"):
            continue
        if current is not None and w.id == current.id and not w.over:
            continue
        told = weekon.came(app, w)
        base = {"way": "weekon", "wall": w.first["wall"], "season": list(w.season), "basis": []}
        for name, kind in (("game", "game"), ("chance", "season")):
            x = told[name]
            if x["scores"]["first"] is not None and x["first"] is not None:
                chances.append(base | {"kind": kind, "chance": x["first"],
                                       "came": x["stands"] == "yes",
                                       "score": x["scores"]["first"]})  # fmt: skip
        a = told.get("amount")
        if a and a["scores"]["first"] is not None and a["first"] is not None:
            ranges.append(base | {"low": a["first"]["low"], "high": a["first"]["high"],
                                  "what": "amount", "stands": a["stands"],
                                  "came": a["first"]["low"] <= a["stands"] <= a["first"]["high"]})  # fmt: skip
        if w.second is None or w.aided.get("second"):
            continue
        for name in weekon.AGAIN:
            x = told.get(name)
            if x and x["scores"]["first"] is not None and x["scores"]["second"] is not None:
                said = w.second.get(name) or {}
                again.append({"way": "weekon", "wall": w.second["wall"], "season": list(w.season),
                              "what": name, "revised": bool(x["revised"]),
                              "before": x["scores"]["first"], "after": x["scores"]["second"],
                              "basis": list(said.get("basis") or [])})  # fmt: skip
    return chances, ranges, again


def stretch(rows: Sequence[Mapping]) -> dict:
    """Some chances together: how near they were, what chances like these score if each is
    right, how far from even they were, and whether they asked too much."""
    n = len(rows)
    seasons = {tuple(r["season"]) for r in rows}
    return {"answers": n, "seasons": len(seasons),
            "score": fsum(r["score"] for r in rows) / n,
            "due": fsum(r["chance"] * (1 - r["chance"]) for r in rows) / n,
            "sure": fsum(abs(r["chance"] - 0.5) for r in rows) / n,
            "over": fsum(r["chance"] - r["came"] for r in rows) / n,
            "from": rows[0]["wall"], "to": rows[-1]["wall"]}  # fmt: skip


def change(rows: Sequence[Mapping]) -> dict:
    """The later half of some chances beside the earlier half, and what can be said of it.

    Each answer is taken as a trial of its own. Answers of one season are not, since its teams
    end where they do together, so what is called clear here is at best as clear as it says.
    """
    half = len(rows) // 2
    if half < FEW:
        return {"verdict": EARLY, "says": SAYS[EARLY], "answers": len(rows), "needs": 2 * FEW}
    early, late = rows[:half], rows[len(rows) - half :]
    spread = lambda held: _spread([r["score"] for r in held])  # noqa: E731
    by = stretch(late)["score"] - stretch(early)["score"]
    error = sqrt(spread(early) / half + spread(late) / half)
    enough = half >= ENOUGH
    clear = enough and error > 0 and abs(by) > CLEAR * error
    verdict = (BETTER if by < 0 else WORSE) if clear else OPEN
    return {"verdict": verdict, "says": SAYS[verdict], "answers": len(rows),
            "early": stretch(early), "late": stretch(late), "by": by, "error": error,
            "enough": enough, "needs": 2 * ENOUGH}  # fmt: skip


def _spread(values: Sequence[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    mean = fsum(values) / n
    return fsum((v - mean) ** 2 for v in values) / (n - 1)


def _stretches(rows: Sequence[Mapping]) -> list[dict]:
    """The answers in stretches of ``STRETCH``, the earliest first. The last may be shorter, and
    says so by how many it has."""
    return [stretch(rows[k : k + STRETCH]) | {"whole": len(rows[k : k + STRETCH]) == STRETCH}
            for k in range(0, len(rows), STRETCH)]  # fmt: skip


def _bases(rows: Iterable[Mapping], names: Mapping[str, str]) -> list[dict]:
    """How near the chances were by what somebody said they rest on. One answer can rest on
    several things, so these are not parts of a whole."""
    found = []
    for basis, words in names.items():
        held = [r for r in rows if basis in r["basis"]]
        if held:
            found.append({"basis": basis, "words": words, "answers": len(held),
                          "score": fsum(r["score"] for r in held) / len(held)
                          if len(held) >= FEW else None})  # fmt: skip
    return found


def _ranges(rows: Sequence[Mapping]) -> dict | None:
    if not rows:
        return None
    half = len(rows) // 2

    def held(some) -> dict:
        return {"answers": len(some), "held": sum(r["came"] for r in some),
                "wide": fsum(r["high"] - r["low"] for r in some) / len(some)}  # fmt: skip

    told = {"all": held(rows), "level": weekon.LEVEL, "early": None, "late": None}
    if half >= FEW:
        told |= {"early": held(rows[:half]), "late": held(rows[len(rows) - half :])}
    return told


def _again(rows: Sequence[Mapping]) -> dict | None:
    if not rows:
        return None

    def held(some) -> dict:
        moved = [r for r in some if r["revised"]]
        return {"answers": len(some), "revised": len(moved),
                "nearer": sum(r["after"] < r["before"] for r in moved),
                "further": sum(r["after"] > r["before"] for r in moved)}  # fmt: skip

    half = len(rows) // 2
    told = {"all": held(rows), "early": None, "late": None}
    if half >= FEW:
        told |= {"early": held(rows[:half]), "late": held(rows[len(rows) - half :])}
    return told


def develop(app, s=None, player: str | None = None) -> dict:
    """How somebody's answers have changed as they went on. Without a name it is of what was
    played alone."""
    from ..future import Unsupported
    from .challenge import BASES
    from .travel import Traveller

    if not isinstance(app, Traveller):
        raise Unsupported("no season is being travelled here, so there are no answers")
    if player is not None and player not in app.people:
        raise KeyError(f"nobody called {player} has played here")
    chances, ranges, again = answers(app, player)
    kinds = {}
    for kind, words in KINDS.items():
        mine = [r for r in chances if r["kind"] == kind]
        kinds[kind] = {
            "words": words, "answers": len(mine),
            "ways": {w: sum(r["way"] == w for r in mine) for w in WAYS},
            "all": stretch(mine) if mine else None, "stretches": _stretches(mine),
            "change": change(mine),
        }  # fmt: skip
    return {
        "player": player, "answers": len(chances), "kinds": kinds, "ways": WAYS,
        "stretch": STRETCH, "few": FEW, "enough": ENOUGH, "clear": CLEAR,
        "bases": _bases(chances, BASES), "ranges": _ranges(ranges), "again": _again(again),
        "first": chances[0]["wall"] if chances else None,
        "last": chances[-1]["wall"] if chances else None,
    }  # fmt: skip


__all__ = ["BETTER", "EARLY", "KINDS", "OPEN", "STRETCH", "WAYS", "WORSE", "answers", "change",
           "develop", "stretch"]  # fmt: skip
