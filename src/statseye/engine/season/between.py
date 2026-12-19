"""Two people's chances of the same thing: whether they agree, and the first result to show it.

    from statseye.engine.season.between import between

    between(app, app.select(), "Corran wins the title",
            {"chance": "30%", "holds": "soon"},
            {"chance": "30%", "holds": "yours", "because": "Corran wins its next game", "sure": "70%"})

Two people may say the same chance and mean different things by it. Each has said a
chance, and then what they hold of the explanations that ``beliefs`` worked out from
it: one of them, one of their own, or none, which is ``least``, the chance alone. This
sets the two side by side over the same seasons: what each would have of results to
come, the first on which they are clearly apart, and what each would say then, whichever
way it goes. Of several chances that somebody gives, the one nearest to what the other allows is
set beside it (``chances``), so that nobody is told apart by which of them was worked with.

Three things are kept apart all through. What the seasons have is the engine's. What
was worked out from a chance is a suggestion, and belongs to nobody. What somebody took
as their own, or said themselves, is theirs, and ``from`` says which it was.

Nothing is kept, here or anywhere. Who they are is not asked: they are ``one`` and ``two``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from ..future import Unsupported
from .ask import event as settled
from .beliefs import (
    DESPITE,
    FAR,
    LEAST,
    ONCE,
    SOON,
    YOURS,
    _also,
    _as_is,
    _Cells,
    _games,
    _results,
    _seasons,
    _tests,
    _View,
    _weighed,
    believe,
)
from .insight import _side
from .predictions import _Asker, _part

HOLDS = (LEAST, SOON, DESPITE, ONCE, YOURS)
TAKES = ("chance", "holds", "because", "sure", "simulation")
WHO = {"one": "the first", "two": "the second"}
YOU, SUGGESTED = "you", "suggested"
"""Where a part of what somebody holds comes from: they said it, or it was worked out from what they
said and they took it as theirs."""
LITTLE = 0.05
"""Less than this apart on a result, it is not said to tell two people from each other, however clear
the difference is of sampling error: it would come out much the same for either."""
SAME, REASONS, CHANCES, BOTH = "same", "reasons", "chances", "both"
"""On what the two are apart: nothing that shows here, only why, only how likely, or both."""


def said(body: str | Mapping, who: str) -> dict:
    """What one of them holds, from how it was sent. Anything that is not known is refused."""
    try:
        body = json.loads(body) if isinstance(body, str) else dict(body)
    except (ValueError, TypeError):
        body = None
    if not isinstance(body, dict):
        raise ValueError(f'what {WHO[who]} holds is an object, such as {{"chance": "50%"}}')
    if extra := sorted(set(body) - set(TAKES)):
        raise ValueError(f"what {WHO[who]} holds takes no {', '.join(extra)}")
    found = {k: str(v) for k, v in body.items() if v is not None and str(v).strip()}
    if "chance" not in found:
        raise ValueError(f"{WHO[who]} has not said a chance")
    found.setdefault("holds", YOURS if "sure" in found else LEAST)
    if found["holds"] not in HOLDS:
        raise ValueError(f"{WHO[who]} holds one of: {', '.join(HOLDS)}")
    if found["holds"] == LEAST:  # The chance alone: nothing that was tried beside it is held.
        return {k: v for k, v in found.items() if k not in ("because", "sure")}
    if (found["holds"] == YOURS) != ("sure" in found):
        raise ValueError(f"how sure {WHO[who]} is of a reason goes with a view of their own, "
                         f"{YOURS!r}, and with no other")  # fmt: skip
    return found


def _person(app, s, thing: str, body: dict, who: str, at: str | None) -> tuple[dict, dict]:
    """What was worked out from the chance one of them gives, and what of it they hold: the very
    view they were shown, and where each part of it is from."""
    d = believe(app, s, thing, body["chance"], because=body.get("because"), sure=body.get("sure"),
                at=at)  # fmt: skip
    if body.get("simulation", d["now"]["simulation"]) != d["now"]["simulation"]:
        raise Unsupported(f"{WHO[who]} answered of other seasons than these, so what they took as "
                          "theirs is not what stands here. Let them look at it again")  # fmt: skip
    key, view, on = body["holds"], None, d["built_on"]
    if key != LEAST:
        if d["reason"] and d["reason"]["why"]:
            raise Unsupported(f"the reason {WHO[who]} gives cannot be used: {d['reason']['why']}")
        view = next((v for v in d["views"] if v["key"] == key), None)
        if view is None:
            raise Unsupported(f"{WHO[who]} holds an explanation that is not there for that chance"
                              + (", which is what these seasons have" if d["agrees"] else ""))  # fmt: skip
        if view["why"]:
            raise Unsupported(f"what {WHO[who]} holds cannot be: {view['why']}")
    own = on is not None and on["event"] == d["because"]
    held = dict(on) if view else None
    return d, {
        "low": d["low"], "high": d["high"], "taken": d["taken"], "up": d["up"],
        "agrees": d["agrees"], "holds": key, "reason": held, "view": view,
        "seasons": d["seasons"] if view else None,
        "sure": d["reason"]["sure"] if key == YOURS else None,
        "from": {"chance": YOU, "reason": held and (YOU if own else SUGGESTED),
                 "view": None if key == LEAST else YOU if key == YOURS else SUGGESTED},
    }  # fmt: skip


def _nearest(a: dict, b: dict, now: float) -> dict[str, float]:
    """Of all the chances each of them allows, the two that are nearest to each other, so that no
    more is made of a difference than there has to be. Where they allow the same, that is one
    chance for both: as for one alone, the nearest to what the seasons have."""
    low, high = max(a["low"], b["low"]), min(a["high"], b["high"])
    if low <= high:
        t = a["taken"] if a["taken"] == b["taken"] else min(max(now, low), high)
        return {"one": t, "two": t}
    return {"one": high, "two": low} if a["high"] < b["low"] else {"one": low, "two": high}


def between(app, s, thing: str, one: str | Mapping, two: str | Mapping,
            at: str | None = None) -> dict:  # fmt: skip
    """Where two people who give a chance to the same thing are apart, and the first result to come
    that would clearly show it, with what each would say of the thing after either way it goes."""
    bodies = {"one": said(one, "one"), "two": said(two, "two")}
    side = _side(app, s, at)

    def make(tell) -> dict:
        tell("looking at what each of them holds")
        found = {who: _person(app, s, thing, body, who, at) for who, body in bodies.items()}
        people, asker = {who: p for who, (_, p) in found.items()}, _Asker(side.future)
        d = found["one"][0]
        event, team = d["thing"]["event"], d["team"]
        made = settled(asker.world, event)[1]
        reasons = {who: settled(asker.world, p["reason"]["event"])[1] if p["reason"] else made
                   for who, p in people.items()}  # fmt: skip
        tell("weighing the same seasons by each")
        # Over the seasons that settle the thing and both reasons, so that the two can be held
        # against each other. Where no tie leaves one open these are the seasons each was shown.
        every = frozenset().union(*(r.needs for r in reasons.values()))

        def weigh(who: str, t: float) -> tuple[_View | None, dict]:
            p, cells = people[who], _Cells(side.future, made, reasons[who], every)
            return _weighed(asker, cells, p["holds"], t, p["reason"], p["sure"])

        a, b = people["one"], people["two"]
        held, why = _nearest(a, b, d["thing"]["value"]), None
        rows = {who: weigh(who, t) for who, t in held.items()}
        if lost := [who for who, (v, _) in rows.items() if v is None]:
            # What one of them holds does not stretch to there: each is left where they were shown.
            why = (f"what {WHO[lost[0]]} holds does not go with {100 * held[lost[0]]:.1f}%: "
                   f"{rows[lost[0]][1]['why']}")  # fmt: skip
            held = {who: p["taken"] for who, p in people.items()}
            rows = {who: weigh(who, t) for who, t in held.items()}
        for who, (v, row) in rows.items():
            if v is None:
                raise Unsupported(
                    f"what {WHO[who]} holds cannot be set beside the other: {row['why']}"
                )
        views = {who: v for who, (v, _) in rows.items()}
        cells = _Cells(side.future, made, made, every)
        asis = _View(cells, _as_is)
        on = [{"event": p["reason"]["event"], "games": _games(side.future, reasons[who])[0]}
              for who, p in people.items() if p["reason"]]  # fmt: skip
        pair = ["one", "two"]
        tests = _part(lambda: _tests(asker, asis, views, pair, _results(asker, team, on)))
        tell("asking what else they are apart on")
        also = _part(lambda: _also(asker, asis, views, team, event, pair))
        chances = {"overlap": max(a["low"], b["low"]) <= min(a["high"], b["high"]),
                   "at": held, "by": held["one"] - held["two"], "why": why}  # fmt: skip
        widest = max((r for r in tests.get("rows", []) if r["clear"] and abs(r["gap"]) >= LITTLE),
                     key=lambda r: abs(r["gap"]), default=None)  # fmt: skip
        told = widest is not None
        return {
            "thing": d["thing"], "team": team,
            "people": people, "seasons": _seasons(cells, None), "chances": chances,
            "apart": (SAME if not told else REASONS) if chances["overlap"] else
                     CHANCES if not told else BOTH,
            "tests": tests, "widest": widest and widest["event"], "also": also,
            "limits": {"far": FAR, "little": LITTLE},
        }  # fmt: skip

    key = ("between", side.future.id, side.selection.id, thing,
           *(json.dumps(b, sort_keys=True) for b in bodies.values()))  # fmt: skip
    return {"now": side.said, **app._job(key, make)}


__all__ = ["between", "said"]
