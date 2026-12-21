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
way it goes.

Whoever took an explanation is held at the chance they took it for, with every number in
it as they took it. Of several chances that somebody gives and stays with alone, the one
nearest to the other's is set beside it (``chances``), so that nobody is told apart by which of
them was worked with. Where both allow one chance, and what was taken is not at it, how much is
their reasons cannot be told. Then it is said what would have to be taken anew (``together``),
and nothing is moved until it is.

Three things are kept apart all through. What the seasons have is the engine's. What
was worked out from a chance is a suggestion, and belongs to nobody. What somebody took
as their own, or said themselves, is theirs, and ``from`` says which it was. What somebody
took is of one question, of one set of seasons and of certain numbers. Where any of these is
another it is refused, and they are to look again.

Nothing is written down. Who they are is not asked: they are ``one`` and ``two``.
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
    _event,
    _games,
    _reaches,
    _results,
    _seasons,
    _tests,
    _took,
    _View,
    _weighed,
    believe,
)
from .insight import _side
from .predictions import _Asker, _part

HOLDS = (LEAST, SOON, DESPITE, ONCE, YOURS)
REASON = ("because", "sure", "near", "reason")
TAKES = ("chance", "holds", *REASON, "thing", "simulation", "accepted")
"""What is sent of somebody: their chance and what they hold of it, what of a reason goes with it and
whose that was, and what they took it of: the thing, the seasons and, in ``accepted``, the name that
``believe`` gives to all they were shown of it (``stands``)."""
WHO = {"one": "the first", "two": "the second"}
YOU, SUGGESTED = "you", "suggested"
"""Where a part of what somebody holds comes from: they said it, or it was worked out from what they
said and they took it as theirs."""
LITTLE = 0.05
"""Less than this apart on a result, it is not said to tell two people from each other, however clear
the difference is of sampling error: it would come out much the same for either."""
SAME, REASONS, CHANCES, BOTH = "same", "reasons", "chances", "both"
UNSETTLED = "unsettled"
"""On what the two are apart: nothing that shows here, only why, only how likely, or both. Where they
allow the same chance and are not held at one, which of these it is cannot be told."""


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
    if found.setdefault("reason", YOU) not in (YOU, SUGGESTED):
        raise ValueError(f"the reason {WHO[who]} holds is from {YOU!r} or {SUGGESTED!r}")
    if found["holds"] == LEAST:  # The chance alone: nothing that was tried beside it is held.
        return {k: v for k, v in found.items() if k not in REASON}
    if (found["holds"] == YOURS) != ("sure" in found):
        raise ValueError(f"how sure {WHO[who]} is of a reason goes with a view of their own, "
                         f"{YOURS!r}, and with no other")  # fmt: skip
    return found


def _person(app, s, asker: _Asker, thing: str, body: dict, who: str,
            at: str | None) -> tuple[dict, dict]:  # fmt: skip
    """What was worked out from the chance one of them gives, and what of it they hold: the very
    view they were shown, and where each part of it is from."""
    if "thing" in body and _event(asker, body["thing"])[0] != thing:
        raise Unsupported(f"{WHO[who]} answered of something else than this: {body['thing']}. An "
                          "answer is not moved from one question to another. Let them answer this "
                          "one")  # fmt: skip
    d = believe(app, s, thing, body["chance"], because=body.get("because"), sure=body.get("sure"),
                near=body.get("near"), at=at)  # fmt: skip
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
    if body.get("accepted", d["stands"][key]) != d["stands"][key]:
        raise Unsupported(f"what {WHO[who]} took as theirs is not what stands here now. Let them "
                          "look at it again")  # fmt: skip
    own = on is not None and on["event"] == d["because"] and body.get("reason") != SUGGESTED
    held = dict(on) if view else None
    return d, {
        "low": d["low"], "high": d["high"], "taken": d["taken"], "up": d["up"],
        "agrees": d["agrees"], "holds": key, "reason": held, "view": view,
        "seasons": d["seasons"] if view else None,
        "sure": d["reason"]["sure"] if key == YOURS else None,
        "from": {"chance": YOU, "reason": held and (YOU if own else SUGGESTED),
                 "view": None if key == LEAST else YOU if key == YOURS else SUGGESTED},
    }  # fmt: skip


def _within(t: float, p: dict) -> float:
    """Of the chances one of them gives, the nearest to another."""
    return min(max(t, p["low"]), p["high"])


def _held(a: dict, b: dict, now: float) -> dict[str, float]:
    """The chance each of them is held at. An explanation is held at the one it was taken for, since
    every number in it is of that one. Whoever stays with the chance alone took none of those, and
    gave every chance from the least to the most: theirs is the nearest to the other's. Where both
    do, and they allow the same, that is one for both: as for one alone, the nearest to what the
    seasons have."""
    if a["holds"] != LEAST:
        return {
            "one": a["taken"],
            "two": b["taken"] if b["holds"] != LEAST else _within(a["taken"], b),
        }
    if b["holds"] != LEAST:
        return {"one": _within(b["taken"], a), "two": b["taken"]}
    low, high = max(a["low"], b["low"]), min(a["high"], b["high"])
    if _reaches(high, low):
        t = min(max(now, low), high)
        return {"one": t, "two": t}
    return {"one": high, "two": low} if a["high"] < b["low"] else {"one": low, "two": high}


def _alike(a: float, b: float) -> bool:
    return _reaches(0.0, abs(a - b))


def _together(people: dict, held: dict, now: float, weigh) -> tuple[dict | None, str | None]:
    """One chance that both allow, with what would have to be taken anew for both to be held there, or
    why there is none. It is told and not done: what somebody took at another chance is not theirs
    at this one. Where either could be asked, it is the one nearer to what the seasons have."""
    low, high = (f(p[k] for p in people.values()) for f, k in ((max, "low"), (min, "high")))
    spots = [t for t in held.values() if _reaches(t, low) and _reaches(high, t)]
    why = None
    for t in sorted(spots or [min(max(now, low), high)], key=lambda t: abs(t - now)):
        asks = {}
        for who in people:
            if _alike(held[who], t):
                continue
            view, row = weigh(who, t)
            if view is None:
                why = why or (
                    f"what {WHO[who]} holds does not go with {100 * t:.1f}%: {row['why']}"
                )
                break
            asks[who] = row
        else:
            return {"at": t, "asks": asks}, None
    return None, why


def between(app, s, thing: str, one: str | Mapping, two: str | Mapping,
            at: str | None = None) -> dict:  # fmt: skip
    """Where two people who give a chance to the same thing are apart, and the first result to come
    that would clearly show it, with what each would say of the thing after either way it goes."""
    bodies = {"one": said(one, "one"), "two": said(two, "two")}
    side = _side(app, s, at)
    if not thing or not thing.strip():
        raise ValueError("say what the chances are of: something that happens")
    event, made = _event(_Asker(side.future, counted=True), thing)

    def make(tell) -> dict:
        tell("looking at what each of them holds")
        asker = _Asker(side.future, counted=True)
        found = {who: _person(app, s, asker, event, body, who, at) for who, body in bodies.items()}
        people = {who: p for who, (_, p) in found.items()}
        d = found["one"][0]
        team, now = d["team"], d["thing"]["value"]
        reasons = {who: settled(asker.world, p["reason"]["event"])[1] if p["reason"] else made
                   for who, p in people.items()}  # fmt: skip
        tell("weighing the same seasons by each")
        # Over the seasons that settle the thing and both reasons, so that the two can be held
        # against each other. Where no tie leaves one open these are the seasons each was shown.
        every = frozenset().union(*(r.needs for r in reasons.values()))

        def weigh(who: str, t: float, also=every) -> tuple[_View | None, dict]:
            """One of them at a chance: with the very numbers they took, if it is theirs."""
            p, cells = people[who], _Cells(side.future, made, reasons[who], also)
            took = _took(p["view"]) if p["view"] and t == p["taken"] else None
            return _weighed(asker, cells, p["holds"], t, p["reason"], p["sure"], took)

        a, b = people["one"], people["two"]
        held, offer, why = _held(a, b, now), None, None
        rows = {who: weigh(who, t) for who, t in held.items()}
        for who, (v, row) in rows.items():
            if v is None:
                raise Unsupported(
                    f"what {WHO[who]} holds cannot be set beside the other: {row['why']}"
                )
        views = {who: v for who, (v, _) in rows.items()}
        overlap = _reaches(min(a["high"], b["high"]), max(a["low"], b["low"]))
        one_chance = _alike(*held.values())
        if overlap and not one_chance:
            offer, why = _together(people, held, now, lambda who, t: weigh(who, t, ()))
        chances = {"overlap": overlap, "at": held, "by": held["one"] - held["two"],
                   "together": offer, "why": why}  # fmt: skip
        cells = _Cells(side.future, made, made, every)
        asis = _View(cells, _as_is)
        on = [{"event": p["reason"]["event"], "games": _games(side.future, reasons[who])[0]}
              for who, p in people.items() if p["reason"]]  # fmt: skip
        pair = ["one", "two"]
        tests = _part(lambda: _tests(asker, asis, views, pair, _results(asker, team, on)))
        for r in tests.get("rows", []):
            r["enough"] = r["clear"] and _reaches(abs(r["gap"]), LITTLE)
            r["took"] = {who: bool(p["reason"]) and p["reason"]["event"] == r["event"]
                         for who, p in people.items()}  # fmt: skip
        tell("asking what else they are apart on")
        also = _part(lambda: _also(asker, asis, views, team, event, pair))
        widest = max((r for r in tests.get("rows", []) if r["enough"]),
                     key=lambda r: abs(r["gap"]), default=None)  # fmt: skip
        told = widest is not None
        return {
            "thing": d["thing"], "team": team,
            "people": people, "seasons": _seasons(cells, None), "chances": chances,
            "apart": (BOTH if told else CHANCES) if not overlap else UNSETTLED if not one_chance
                     else REASONS if told else SAME,
            "tests": tests, "widest": widest and widest["event"], "also": also,
            "limits": {"far": FAR, "little": LITTLE},
        }  # fmt: skip

    key = ("between", side.future.id, side.selection.id, event,
           *(json.dumps(b, sort_keys=True) for b in bodies.values()))  # fmt: skip
    return {"now": side.said, **app._job(key, make)}


__all__ = ["between", "said"]
