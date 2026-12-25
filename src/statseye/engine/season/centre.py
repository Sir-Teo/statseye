"""One place to ask a season what will happen, what would, why it moved, and what was believed.

    from statseye.engine.season.centre import QUESTIONS, ask, catalogue

    catalogue(app, selection)                         # every question, and whether it is answered
    ask(app, selection, "winner")                     # who wins tomorrow: every game of the day
    ask(app, selection, "score", game="g1")           # the likeliest scores, where scores are told
    ask(app, selection, "first")                      # who finishes first
    ask(app, selection, "what-if", team="corran")     # its next game lost, and won
    ask(app, selection, "matters", team="corran")     # the games left that move its chance most
    ask(app, selection, "path", team="corran", level="0.9")  # results that would take it there
    ask(app, selection, "why", team="corran")         # each game that moved its chance
    ask(app, selection, "then", days=7)               # what was believed a week before

Each question is answered by one view the application already serves, and
the centre is a view too: ``app.answer("centre", selection, question=...)``.
So the module, the application's pages and its command all give the same
answer to the same question, asked of the same selection.

Every answer says:

``kind``
    the reasoning it is: a probability, a conditional, an intervention, an
    attribution or a reconstruction (see ``questions``);
``status``
    supported, conditional or unavailable, and ``why`` where it is not
    supported;
``answer``
    what answers the question, and nothing where it is unavailable, though
    ``nearest`` may give what can be said instead;
``from``
    what it rests on: the view, the selection, its cutoff, draws and seed,
    and the simulation it was drawn from.

``catalogue`` lists every question for a selection at once, each with its
status and why it is not supported where it is not; see ``catalogue``.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from zoneinfo import ZoneInfo

from ...core import stamp
from ..future import Unsupported
from .application import Application, Selection
from .horizons import CONDITIONAL, SUPPORTED, UNAVAILABLE
from .phrases import _Teams

TOP = 5
"""Games, scores or steps given at most, the weightiest first."""


@dataclass(frozen=True)
class Question:
    key: str
    words: str
    kind: str
    needs: tuple[str, ...]
    takes: tuple[str, ...]
    view: str
    horizon: str


QUESTIONS = (
    Question("winner", "Who wins tomorrow?", "probability", (), ("day",), "edition", "day"),
    Question("score", "What score is most likely?", "probability", (), ("day", "game", "top"),
             "edition", "game"),
    Question("first", "Who finishes first?", "probability", (), (), "final", "season"),
    Question("what-if", "What if a team loses its next game?", "intervention", ("team",),
             ("what", "game"), "outcome", "what if"),
    Question("matters", "Which game left matters most?", "conditional", ("team",),
             ("what", "top"), "simulate", "season"),
    Question("path", "How can a team get there?", "intervention", ("team",),
             ("what", "level"), "takes", "season"),
    Question("why", "Why did its chances change?", "attribution", ("team",),
             ("what", "back", "top"), "trace", "season"),
    Question("then", "What did we believe a week ago?", "reconstruction", (),
             ("days", "team", "what"), "history", "season"),
)  # fmt: skip
BY = {q.key: q for q in QUESTIONS}
AHEAD = ("what-if", "matters", "path")
"""The questions of a team's games left, which a season over cannot answer."""


def _question(key: str) -> Question:
    if key not in BY:
        raise KeyError(f"there is no question called {key!r}: ask one of {', '.join(BY)}")
    return BY[key]


def catalogue(app: Application, s: Selection) -> dict:
    """Every question, with whether the selection can answer it and why not where it cannot.

    A question that needs nothing is listed as it is answered with what it takes by default:
    these read the selection's one simulation, and so cost little more. ``then`` is listed by
    whether the time a week before is on record; the season may still have been refused then,
    which asking it says. A question of a team is listed from the horizons of the selection's
    forecasts, and asked of a team may yet be unavailable for that team alone: one with no game
    left, or that no result raises."""
    try:
        horizons = {h["key"]: h for h in app.answer("forecast", s)["data"]["horizons"]}
    except Unsupported as why:
        # Nothing can be forecast here at all: every question is listed, and says why not.
        return {"selection": s.id, "cutoff": s.cutoff and stamp(s.cutoff),
                "questions": [_listed(q, _words(app, s, q), UNAVAILABLE, str(why))
                              for q in QUESTIONS]}  # fmt: skip
    try:
        left, refused = app.world(s).future.season.remaining, None
    except Unsupported as why:
        left, refused = None, str(why)
    found = []
    for q in QUESTIONS:
        if not q.needs and q.key != "then":
            told = ask(app, s, q.key)
            status, why = told["status"], told["why"]
        elif q.key == "then":
            status, why = SUPPORTED, None
            try:
                app.select(s.to_dict() | {"cutoff": stamp(s.cutoff - timedelta(days=7)),
                                          "date": None})  # fmt: skip
            except Unsupported as gone:
                status, why = UNAVAILABLE, str(gone)
        elif refused is not None:
            status, why = UNAVAILABLE, refused
        elif not left and q.key in AHEAD:
            status, why = UNAVAILABLE, "no game of the season is left"
        else:
            # A result put in rests on the what-if horizon's terms besides its own.
            held = [horizons[q.horizon]]
            if q.kind == "intervention" and q.horizon != "what if":
                held.append(horizons["what if"])
            h = min(held, key=lambda h: (UNAVAILABLE, CONDITIONAL, SUPPORTED).index(h["status"]))
            status, why = h["status"], h["rests"] if h["status"] != SUPPORTED else None
        found.append(_listed(q, _words(app, s, q), status, why))
    return {"selection": s.id, "cutoff": s.cutoff and stamp(s.cutoff), "questions": found}


def _words(app: Application, s: Selection, q: Question) -> str:
    """As it is asked. Without the hours of the games the day is the next that has one."""
    if q.key == "winner" and not app.place(s).hours:
        return "Who wins the next games?"
    return q.words


def _listed(q: Question, words: str, status: str, why: str | None) -> dict:
    return {"question": q.key, "words": words, "kind": q.kind, "needs": list(q.needs),
            "takes": list(q.takes), "status": status, "why": why, "view": q.view}  # fmt: skip


def ask(app: Application, s: Selection, question: str, **asked) -> dict:
    """One question, answered as the module says."""
    q = _question(question)
    missing = [n for n in q.needs if asked.get(n) in (None, "")]
    unknown = sorted(set(asked) - set(q.needs) - set(q.takes))
    if missing or unknown:
        raise ValueError(f"{q.key} needs {', '.join(q.needs) or 'nothing'} and takes "
                         f"{', '.join(q.takes) or 'nothing else'}: "
                         + "; ".join([*(f"give {n}" for n in missing),
                                      *(f"{n} is not one of them" for n in unknown)]))  # fmt: skip
    asked = {k: v for k, v in asked.items() if v not in (None, "")}
    body = {"question": q.key, "words": _words(app, s, q), "kind": q.kind, "asked": asked,
            "status": SUPPORTED, "why": None, "answer": None, "nearest": None,
            "from": {"view": q.view, "selection": s.id,
                     "cutoff": s.cutoff and stamp(s.cutoff), "draws": s.draws, "seed": s.seed,
                     "simulation": None}}  # fmt: skip
    try:
        if s.cutoff is None:
            app.answer("forecast", s)  # Nothing can be forecast here at all, and it says why.
        found = ANSWERS[q.key](app, s, **asked)
    except Unsupported as why:
        found = {"status": UNAVAILABLE, "why": str(why), "answer": None}
    body["from"] |= found.pop("from", {})
    body |= found
    if body["from"]["simulation"] is None and q.key != "then" and app.place(s).open is not None:
        world = app.world(s)  # Refused or not, an answer names the seasons it was asked of.
        body["from"]["simulation"] = world.after and world.after.id
    return json.loads(json.dumps(body, allow_nan=False))


# The answers. Each returns what it adds to the body: its status, why, answer and source.

_NO_SCORES = ("only who wins and by how much is in this competition's chances: no exact score "
              "is told, so none is likelier than another here")  # fmt: skip


def _day(app: Application, s: Selection, day: str | None) -> dict:
    return app.answer("edition", s, **({"day": day} if day else {}))["data"]


def _winner(app: Application, s: Selection, day: str | None = None) -> dict:
    e = _day(app, s, day)
    games = []
    for g in e["games"]:
        chance = g["chance"]
        favourite = None
        if chance and g["kind"] == "forecast" and chance["home"] != chance["away"]:
            favourite = g["home"] if chance["home"] > chance["away"] else g["away"]
        games.append({"game": g["id"], "home": g["home"], "away": g["away"],
                      "starts": g["starts"], "kind": g["kind"], "chance": chance,
                      "favourite": favourite, "why": g["why"]})  # fmt: skip
    answer = {"day": e["for"], "games": games, "accounted": e["accounted"],
              "edition": e["id"]}  # fmt: skip
    source = {"from": {"view": "edition", "edition": e["id"], "simulation": e["simulation"]}}
    if not games:
        return {"status": UNAVAILABLE, "why": f"no game is set for {e['for']}", **source}
    if not any(g["kind"] == "forecast" for g in games):
        why = e["why"] or next(g["why"] for g in games if g["why"])
        return {"status": UNAVAILABLE, "why": f"no game of {e['for']} can be forecast: {why}",
                "nearest": answer, **source}  # fmt: skip
    return {"answer": answer, **source}


def _score(app: Application, s: Selection, day: str | None = None, game: str | None = None,
           top: int | str = 3) -> dict:  # fmt: skip
    top = int(top)
    world = app.world(s)
    future = world.future
    if game is not None:
        f = future.season.fixture(game)
        if f.status in ("settled", "canceled", "cancelled"):
            raise Unsupported(f"{game} is {f.status}: nothing of it is left to forecast")
        ids = [f.id]
    else:
        e = _day(app, s, day)
        ids = [g["id"] for g in e["games"] if g["kind"] == "forecast"]
        if not ids:
            raise Unsupported(f"no game of {e['for']} can be forecast"
                              + (f": {e['why']}" if e["why"] else ""))  # fmt: skip
    games, margins, missing = [], [], []
    for id in ids:
        f = future.season.fixture(id)
        try:
            law = future.plan.ends(id)
        except Unsupported as why:
            missing.append({"game": id, "why": str(why)})
            continue
        row = {"game": id, "home": f.home, "away": f.away, "starts": stamp(f.starts)}
        if law.home is not None:
            games.append(row | {"scores": _likeliest(zip(law.home, law.away, strict=True),
                                                     law.chance, top)})  # fmt: skip
        elif law.margin is not None:
            margins.append(row | {"margins": _likeliest(((m,) for m in law.margin), law.chance,
                                                        top)})  # fmt: skip
    source = {"from": {"view": "forecast", "simulation": world.after and world.after.id}}
    if margins and not games:
        return {"status": UNAVAILABLE, "why": _NO_SCORES,
                "nearest": {"games": margins, "missing": missing}, **source}  # fmt: skip
    if not games:
        raise Unsupported("no chance is given for any of them: "
                          + "; ".join(f"{m['game']}: {m['why']}" for m in missing))  # fmt: skip
    return {"answer": {"games": games, "missing": missing}, **source}


def _likeliest(ends, chances, top: int) -> list[dict]:
    """The likeliest ends of a game, each once with all its chance, the likeliest first and, of
    two as likely, the lower score first."""
    held: dict[tuple, float] = {}
    for end, chance in zip(ends, chances, strict=True):
        key = tuple(int(x) for x in end)
        held[key] = held.get(key, 0.0) + float(chance)
    order = sorted(held.items(), key=lambda x: (-x[1], x[0]))[:top]
    if len(next(iter(held))) == 1:
        return [{"margin": k[0], "chance": p} for k, p in order]
    return [{"home": k[0], "away": k[1], "chance": p} for k, p in order]


def _first(app: Application, s: Selection) -> dict:
    data = app.answer("final", s)["data"]
    table = data["table"]
    source = {"from": {"view": "final", "simulation": table.get("simulation")}}
    if table["status"] == UNAVAILABLE:
        raise Unsupported(table["why"])
    groups = []
    for group in table["groups"]:
        name = _first_place(table, group)
        teams = [{"team": t["team"], "name": t["name"], **_first_of(t, name)}
                 for t in group["teams"]]  # fmt: skip
        teams.sort(key=lambda t: (-(t["chance"] or 0), t["team"]))
        groups.append({"group": group["group"], "place": name, "teams": teams})
    # Where only a tie-break would settle first place, it stays open, and such a season counts
    # for each team tied. ``unresolved`` is the share of seasons a tie leaves some place open.
    answer = {"groups": groups, "unresolved": table["unresolved"]}
    return {"status": table["status"], "why": table["why"], "answer": answer, **source}


def _first_place(table: Mapping, group: Mapping) -> str:
    """What a group calls its first place: ``first``, or what the competition names the place
    alone, as a league names its champion."""
    named = [o["name"] for o in table["outcomes"].get(group["group"], [])]
    if "first" in named:
        return "first"
    alone = [o["name"] for o in table["outcomes"].get(group["group"], [])
             if o.get("places") in ([1], [1, 1])]  # fmt: skip
    if not alone:
        raise Unsupported(f"{group['group']} tells no first place apart")
    return alone[0]


def _first_of(t: Mapping, name: str) -> dict:
    told = t["outcomes"][name]
    return {"chance": told["chance"], "error": told["error"], "proof": told.get("proof")}


def _team_of(app: Application, s: Selection, team: str, what: str | None):
    from .views import _ask, _team

    world = app.world(s)
    return world, _team(world, team), _ask(world, what)


def _next(remaining, id: str):
    """A team's next game with both sides known: the earliest, and of two at once the first by
    name. None where it has none."""
    left = [f for f in remaining if id in f.sides and None not in f.sides and f.starts is not None]
    return min(left, key=lambda f: (f.starts, f.id), default=None)


def _what_if(app: Application, s: Selection, team: str, what: str | None = None,
             game: str | None = None) -> dict:  # fmt: skip
    from .views import _told

    world, id, what = _team_of(app, s, team, what)
    season = world.future.season
    if game is None:
        found = _next(season.remaining, id)
        if found is None:
            raise Unsupported(f"{id} has no game left with both sides known")
        game = found.id
    f = season.fixture(game)
    if id not in f.sides:
        raise Unsupported(f"{id} does not play in {game}")
    o = app.answer("outcome", s, id=game, team=id, what=what)["data"]
    stake = o["stake"]
    source = {"from": {"view": "outcome", "simulation": world.after and world.after.id}}
    if stake.get("worth") is None:
        raise Unsupported(stake.get("why") or f"no result of {game} can be put in")
    zone = ZoneInfo(world.season.competition.zone)
    answer = {"game": game, "home": f.home, "away": f.away, "starts": stamp(f.starts),
              "day": f.starts.astimezone(zone).date().isoformat(), "team": id, "what": what,
              "now": _told(world, id, what)["chance"],
              "if": {"loses": stake["lost"], "wins": stake["won"]},
              "worth": stake["worth"], "error": stake["error"], "clear": stake["clear"]}  # fmt: skip
    return {"status": CONDITIONAL, "why": "the result is put in and the season played again from "
            "the same draws; everything else is played as before", "answer": answer, **source}  # fmt: skip


def _matters(app: Application, s: Selection, team: str, what: str | None = None,
             top: int | str = TOP) -> dict:  # fmt: skip
    from .timeline import _asked
    from .views import _told

    world, id, what = _team_of(app, s, team, what)
    future = world.future
    levers = future.leverage(_asked(future, id)[what], top=int(top))
    source = {"from": {"view": "simulate", "simulation": world.after and world.after.id}}
    if not levers:
        raise Unsupported("no game is left to move it")
    answer = {"team": id, "what": what, "now": _told(world, id, what)["chance"],
              "games": [x.to_dict() for x in levers],
              "note": "each game is told by how far its result moves the chance on average; of "
                      "many games the first is partly the luckiest, and clear says whether it "
                      "stands out from sampling error alone. A result is also news of who is "
                      "strong, where that is uncertain: to put one in instead, ask what-if"}  # fmt: skip
    return {"answer": answer, **source}


def _aim(rules, id: str, what: str) -> str:
    """A team's chance as the questions in words ask it."""
    id = _Teams(rules).called(id)
    if what == "champion":
        return f"champion({id})"
    if what.startswith("reaches "):
        return f"reaches({id}, {json.dumps(what[len('reaches ') :])})"
    return f"finishes({id}, {json.dumps(what)})"


def _path(app: Application, s: Selection, team: str, what: str | None = None,
          level: str = "0.9") -> dict:  # fmt: skip
    world, id, what = _team_of(app, s, team, what)
    aim = _aim(world.future.competition, id, what)
    t = app.answer("takes", s, question=aim, level=level)["data"]
    source = {"from": {"view": "takes", "simulation": world.after and world.after.id}}
    if not t["steps"]:
        raise Unsupported(t["why"] or "no result of a game left raises it")
    answer = {"team": id, "what": what, "question": t["question"], "level": t["level"],
              "now": t["now"], "reached": t["reached"], "steps": t["steps"],
              "combination": t["combination"], "after": t["after"], "rule": t["rule"]}  # fmt: skip
    return {"status": CONDITIONAL, "why": t["why"], "answer": answer, **source}


def _why(app: Application, s: Selection, team: str, what: str | None = None,
         back: int | str | None = None, top: int | str = TOP) -> dict:  # fmt: skip
    world, id, what = _team_of(app, s, team, what)
    t = app.answer("trace", s, team=id, what=what,
                   **({} if back is None else {"back": int(back)}))["data"]  # fmt: skip
    moved = [x for x in t["steps"] if x.get("change") is not None]
    moved.sort(key=lambda x: (-abs(x["change"]), x["at"], x.get("fixture") or ""))
    answer = {"team": id, "what": what, "now": t["now"]["chance"], "opening": t["opening"],
              "start": t["start"], "steps": len(t["steps"]), "most": moved[: int(top)]}  # fmt: skip
    return {"answer": answer,
            "from": {"view": "trace", "simulation": world.after and world.after.id}}  # fmt: skip


def _then(app: Application, s: Selection, days: int | str = 7, team: str | None = None,
          what: str | None = None) -> dict:  # fmt: skip
    from .views import _told

    days = int(days)
    if days < 1:
        raise ValueError("days is a whole number of days before the cutoff, 1 or more")
    try:
        at = s.cutoff - timedelta(days=days)
    except OverflowError:
        raise ValueError(f"{days} days before the cutoff is no time") from None
    then = app.select(s.to_dict() | {"cutoff": stamp(at), "date": None})
    if team is None:
        told = _first(app, then)
        rebuilt = {"first": told["answer"], "simulation": told["from"]["simulation"]}
    else:
        world, id, what = _team_of(app, then, team, what)
        rebuilt = {"team": id, "what": what, "chance": _told(world, id, what)["chance"],
                   "simulation": world.after and world.after.id}  # fmt: skip
    try:
        kept = app.answer("history", s, ago=days)["data"]["believed"]
    except Unsupported as why:
        kept = {"status": UNAVAILABLE, "why": str(why)}
    answer = {"at": stamp(at), "days": days,
              "rebuilt": {"selection": then.id, "cutoff": stamp(then.cutoff), **rebuilt,
                          "note": "the records as known by then, played again now by the same "
                                  "code, draws and seed"},
              "kept": kept}  # fmt: skip
    return {"answer": answer, "from": {"view": "history", "simulation": rebuilt["simulation"]}}


ANSWERS: dict[str, Callable[..., dict]] = {
    "winner": _winner, "score": _score, "first": _first, "what-if": _what_if,
    "matters": _matters, "path": _path, "why": _why, "then": _then,
}  # fmt: skip

__all__ = ["QUESTIONS", "Question", "ask", "catalogue"]
