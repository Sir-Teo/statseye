"""A question from some season gone by, without saying who it is about or when it was.

    app = Traveller([archived(...), archived(...)])
    app.act({"do": "deal"})                              # a team, a day and a question
    app.act({"do": "guess", "chance": 0.55})             # and the next thing to go by is told
    app.act({"do": "guess", "chance": 0.7, "last": True})
    app.act({"do": "names", "tell": True, "knew": "no"})

Somebody who knows how a season went cannot show how good they are at seeing
ahead in it. So here they are not told which one it is. They are told a thing
at a time instead: what each side has won, how their last games went, how good
they have been and against whom. They give a chance after each, so that it can
be seen what each thing told them was worth to them. Who it was is told if they
ask, then what the forecast said, and then what came of it.

What is dealt is picked by a number drawn for it (``salt``), from what was known
on the day and from nothing later. Every season that is over is as likely as any
other, then every day to begin on, and then every game or team. With the same
seasons and the same steps before it, the same number gives the same question
again, so anybody can check that nobody chose it. One game is dealt once, and
so is what became of one team in one season.

Nothing that is told before the names has a name, a date, a season or an ID in
it. What somebody could work out from the numbers is another matter, so they are asked
whether they knew who it was, before they are told anything that came after.
What they said counts only where they did not.

An answer stands, and the next thing is told after it. There is no way back.
While one of these is on, nothing else is shown, since it could say what is
hidden here.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import fsum, sqrt
from zoneinfo import ZoneInfo

from ...core import canonical, digest, instant, stamp
from ..future import Unsupported
from . import challenge
from .predictions import _Asker
from .settle import LINE, NO, OPEN, YES, ahead, came_about, listed, settled

KINDS = {"game": "one game", "season": "where a season ends"}
CLUES = {
    "start": "nothing but the question",
    "record": "what they have won and lost",
    "form": "how their last games went",
    "strength": "how good they have been, and against whom",
    "ahead": "the games they have left",
    "names": "who they are, and when it was",
    "forecast": "what the forecast said",
}
"""What is told, in the order it is told in. The last two can be left out."""
KNEW = ("no", "partly", "yes")
STEPS = ("deal", "guess", "names", "drop")
HIDES = ("a question without a name is on, and this could say who it is about. Finish it or leave it "
         "first")  # fmt: skip
LAST = 5
"""Games told of as the last ones."""
NEAR = 3
"""Places from where something is decided that a team is asked about it from."""
ENOUGH = 30
"""Rounds with two answers before anything is said of what the thing between them was worth."""
SURE = 10
"""Games left up to which forecasts of where a team's NBA season ends were as sure as they should have
been, over four seasons. With more left they were too sure. See ``docs/reach.md``."""
CLEAR = 3.0
"""Standard errors by which the one has to be nearer than the other before it is said."""


# A round of it.


@dataclass
class Blind:
    """What the steps of one of them come to."""

    id: int
    place: tuple[str, str, str, str]
    """Which season it is of. See ``travel.edition``."""
    at: datetime
    known: str
    """What was known then, by its name. See ``travel.known``."""
    kind: str
    ask: dict
    """What is asked, as ``challenge`` has it."""
    clues: tuple[str, ...]
    """What can be told before the names."""
    until: datetime
    """By when what came of it was known."""
    sides: tuple[str, ...]
    """Who it is about, the one that is asked about first."""
    begun: str
    said: list[dict] = field(default_factory=list)
    """Every answer, with the last thing that had been told."""
    shut: bool = False
    """Whether nothing more is told without the names."""
    knew: str | None = None
    """Whether they knew who it was, as they said before they were told."""
    named: str | None = None
    """``before`` the forecast or ``after`` it was all over. None while nobody was told."""
    remembers: str | None = None
    """Whether they remember how it went, once they know who it is."""
    over: bool = False
    left: bool = False
    seen: bool = False
    """Whether they had been on that day or a later one of the season in an open round."""
    heard: bool = False
    """Whether they had been told, knowing who it was, of something later that bears on it."""

    @property
    def season(self) -> tuple[str, str, str]:
        return self.place[:3]

    @property
    def known_to_them(self) -> bool:
        """Whether they know who it was, or have a guess: told of it, or by themselves."""
        return self.named is not None or self.knew in ("partly", "yes")

    @property
    def stage(self) -> str:
        """The last thing that is told, or what is waited for: ``who``, or ``came`` at the end."""
        if self.over:
            return "came"
        if not self.shut:
            return self.clues[len(self.said)]
        if self.knew is None:
            return "who"
        return "names" if self.named and self.said[-1]["clue"] != "names" else "forecast"

    @property
    def told(self) -> list[str]:
        """All that has been told, in order, without what is at the end."""
        found = [s["clue"] for s in self.said if s["clue"] in self.clues]
        if not self.shut:
            found.append(self.stage)
        if self.named:
            found.append("names")
        if self.over or self.stage == "forecast":
            found.append("forecast")
        return found

    def take(self, step: Mapping) -> None:
        """One more step of it."""
        do = step["do"]
        if do == "guess":
            clue = self.stage
            self.said.append({"clue": clue, "chance": step.get("chance"), "wall": step["wall"]})
            if clue == "names":
                self.remembers = step["remembers"]
            last = bool(step.get("last"))
            if clue in self.clues:
                self.shut = last or len(self.said) == len(self.clues)
            else:
                self.over = last or clue == "forecast"
        elif do == "names":
            if self.over:
                self.named = "after"
            else:
                self.knew = step["knew"]
                self.named = "before" if step["tell"] else None
        elif do == "drop":
            self.left = True
        else:
            raise ValueError(f"step {step['n']} is of no kind that is known: {do!r}")

    def counts(self, said: Mapping) -> str | None:
        """Why an answer is not counted: they ``knew``, had ``seen`` later days of it, or were
        ``unasked`` whether they did. None where it is."""
        if self.knew is None:
            return "unasked"
        if self.knew != "no":
            return "knew"
        if self.seen:
            return "seen"
        if said["clue"] in self.clues or self.named != "before":
            return None
        if self.remembers != "no":  # From here on they knew who it was.
            return "knew"
        return "seen" if self.heard else None


def begun(step: Mapping) -> Blind:
    """A new one, from the step that dealt it."""
    return Blind(
        step["blind"], (*step["place"], step["season"], step["mode"]), instant(step["at"]),
        step["known"], step["kind"], step["ask"], tuple(step["clues"]), instant(step["until"]),
        tuple(step["sides"]), step["wall"],
    )  # fmt: skip


def bears(x: Blind, season: tuple, kind: str, sides: Iterable[str], games: Iterable[str],
          at: datetime) -> bool:  # fmt: skip
    """Whether what somebody was told in one of these, knowing who it was of, tells them something
    of what they are asked.

    It does where it was of a later day than ``at`` or came after it, in the same season, and was
    about the same team or the same game. Where a season ended for one team is also some of where it
    ended for the others, so for that any team will do.
    """
    if not x.known_to_them or x.season != season:
        return False
    same = set(x.sides) & set(sides) or set(x.ask["games"]) & set(games)
    return bool(x.at > at and same
                or x.over and x.until > at and (same or x.kind == kind == "season"))  # fmt: skip


def foretold(x: Blind, season: tuple, sides: Iterable[str], at: datetime) -> bool:
    """Whether the forecast of that day or of a later one was told in one of these, where they knew
    who it was of."""
    return bool(x.known_to_them and x.season == season and x.at >= at and set(x.sides) & set(sides)
                and "forecast" in x.told)  # fmt: skip


# Dealing.


def _first(salt: str, held: Iterable, key: Callable = lambda x: x) -> list:
    """Some things in an order that only a drawn number decides."""
    return sorted(held, key=lambda x: digest(canonical([salt, key(x)])))


def decided(season) -> frozenset[str]:
    """What a season says the end of, for every team: each question, and ``games`` where none of the
    games before the postseason is left. Nothing else of it is dealt, whoever it might be about."""
    from .travel import questions

    rules = season.competition
    found = {q["what"] for q in questions(rules)
             if all(came_about(season, t, q["what"]) != OPEN for t in rules.ids)}  # fmt: skip
    if (
        rules.ranking is not None
        and not any(f.remaining for f in season.regular)
        and not any(season.audit().short.values())
    ):
        found.add("games")
    return frozenset(found)


def deal(app, salt: str, *, sport: str | None = None, kind: str | None = None) -> dict:
    """What a number deals: a season, a day of it and a question, and what can be told of them.

    Days that somebody has been past in an open round are dealt once there are no others.
    """
    from .travel import _noon, openings

    if kind is not None and kind not in KINDS:
        raise ValueError(f"what is dealt is one of: {', '.join(KINDS)}")
    whole = {k: p for k, p in app.whole.items() if sport in (None, p.sport)}
    if not whole:
        raise KeyError(f"nothing of {sport} is here")
    over = [k for k in _first(salt, whole) if app.decided(k)]
    if not over:
        raise Unsupported("no season here is over, so nothing could be said to have come of it")
    made, been = app.blinds, app.been
    for fresh in (True, False):
        for key in over:
            place = whole[key]
            zone = ZoneInfo(place.records.competition.zone)
            done = {x for b in made if b.season == key[:3] for x in (
                b.ask["games"] if b.kind == "game" else [b.ask["team"]])}  # fmt: skip
            for day in _first(salt, openings(place)):
                at = _noon(datetime.fromisoformat(day).date(), zone)
                if fresh is (key[:3] in been and been[key[:3]] >= at):
                    continue
                season = app._then(key, at)
                for k in _first(salt, [kind] if kind else KINDS):
                    asked = _question(season, salt, k, done, app.decided(key))
                    if asked is None:
                        continue
                    ask, sides = asked
                    until = (settled(ask, place.records, season, app._then(key, place.end))
                             if k == "game" else None)  # fmt: skip
                    return {
                        **app._stands(key, at), "at": stamp(at), "kind": k, "ask": ask,
                        "sides": list(sides), "until": until or stamp(place.end),
                        "clues": [c for c in CLUES if c in CLUE
                                  and CLUE[c](season, k, ask, sides) is not None],
                    }  # fmt: skip
    raise Unsupported("there is nothing of that to deal, or nothing that has not been dealt")


def _question(season, salt: str, kind: str, done: set, ends: frozenset) -> tuple | None:
    """A question of a season as it was known on a day, which nothing after it has a part in, and
    who it is about. ``ends`` is what the season says the end of. See ``decided``."""
    if kind == "game":
        if "games" not in ends:
            return None  # The matches of a draw are listed once they have begun.
        last = season.cutoff + timedelta(days=challenge.DAYS)
        held = [f for f in season.regular if f.remaining and f.starts and None not in f.sides
                and season.cutoff < f.starts <= last and f.id not in done]  # fmt: skip
        if not held:
            return None
        f = _first(salt, held, lambda f: f.id)[0]
        team = _first(salt, f.sides)[0]
        return ({"rule": "dealt", "kind": "games", "team": team, "games": [f.id], "least": 1},
                (team, f.away if team == f.home else f.home))  # fmt: skip
    for team in _first(salt, [t for t in season.competition.ids if t not in done]):
        asked = [w for w in _asked(season, team)
                 if ("games" if LINE.fullmatch(w) else w) in ends]  # fmt: skip
        if asked:
            what = _first(salt, asked)[0]
            return ({"rule": "dealt", "kind": "season", "team": team, "what": what, "games": []},
                    (team,))  # fmt: skip
    return None


def _asked(season, team: str) -> list[str]:
    """What can be asked of a team, of what is open for it. In a table: as many games as it is on
    the way to, the place it is in or better, whether it gets into the postseason, and whatever is
    decided by a place it is ``NEAR``. In a draw: each round it may still come to."""
    from .travel import lines, questions, table

    rules = season.competition
    if rules.ranking is None:
        found = [q["what"] for q in questions(rules)]
    else:
        found = [q["what"] for q in lines(season).get(team, ())]
        if rules.bracket is not None:
            found.append(f"reaches {rules.bracket.field}")
        place = next(x["place"] for x in table(season) if x["team"] == team)
        found += [name for name, held in rules.places.items()
                  if place and min(abs(place - p) for p in held) <= NEAR]  # fmt: skip
    return [w for w in dict.fromkeys(found) if came_about(season, team, w) == OPEN]


# What is told before the names. Nothing here may have a name, a date, a season or an ID in it.


def _row(season, team: str) -> dict:
    from .travel import table

    held = table(season)
    mine = next(x for x in held if x["team"] == team)
    return {**{k: mine[k] for k in ("won", "drew", "lost", "place", "points")},
            "of": sum(x["group"] == mine["group"] for x in held)}  # fmt: skip


def _over(season, team: str) -> list:
    held = [f for f in season.fixtures if f.status == "settled" and team in f.sides and f.starts]
    return sorted(held, key=lambda f: (f.starts, f.id))


def _went(f, team: str) -> tuple[int, float | None]:
    """Whether a team won a game, and by how much where the score is known."""
    way, r = 1 if f.home == team else -1, f.result
    return r.winner * way, None if r.home is None else (r.home - r.away) * way


def _share(season, team: str) -> float:
    return challenge.share(season.table()[team])


def _start(season, kind, ask, sides) -> dict:
    """The question, who is at home and when they play, or how much of the season is left."""
    if kind == "game":
        f = listed(season, ask["games"][0])
        before = [sum(x.starts < f.starts for x in ahead(season, t)) for t in sides]
        return {"home": None if f.neutral else f.home == sides[0], "before": before,
                "draws": season.competition.draws, "days": -_ago(season, f)}  # fmt: skip
    if season.competition.ranking is None:
        there = [t for t in season.competition.ids if came_about(season, t, "champion") == OPEN]
        return {"left": None, "there": len(there)}
    short = season.audit().short.get(sides[0], 0)
    return {"left": sum(sides[0] in f.sides for f in season.remaining) + short, "there": None}


def _ago(season, f) -> int:
    """How many days before this one a game is of, by the competition's own days."""
    zone = ZoneInfo(season.competition.zone)
    return (season.cutoff.astimezone(zone).date() - f.starts.astimezone(zone).date()).days


def _record(season, kind, ask, sides) -> dict:
    from .travel import table

    if kind == "game" or season.competition.ranking is None:
        return {"sides": [_row(season, t) for t in sides]}
    held = table(season)
    mine = next(x for x in held if x["team"] == sides[0])
    return {"sides": [_row(season, sides[0])],
            "table": [{k: x[k] for k in ("place", "won", "drew", "lost", "points")}
                      | {"mine": x is mine} for x in held if x["group"] == mine["group"]]}  # fmt: skip


def _form(season, kind, ask, sides) -> dict | None:
    """The last games of each, the latest last, without saying who they were against."""
    drawn = season.competition.ranking is None
    found = []
    for t in sides:
        held = _over(season, t)
        rows = []
        for f in held[-LAST:]:
            won, by = _went(f, t)
            other = f.away if f.home == t else f.home
            rows.append({"won": won, "by": by, "home": None if f.neutral else f.home == t,
                         "share": None if drawn else _share(season, other),
                         "met": len(sides) > 1 and other in sides})  # fmt: skip
        found.append({"games": rows, "ago": _ago(season, held[-1]) if held else None})
    return {"sides": found} if any(x["games"] for x in found) else None


def _strength(season, kind, ask, sides) -> dict | None:
    if season.competition.ranking is None:
        return None
    found = []
    for t in sides:
        held, places = _over(season, t), {"home": [0, 0, 0], "away": [0, 0, 0]}
        by = [m for f in held if (m := _went(f, t)[1]) is not None]
        met = [_share(season, f.away if f.home == t else f.home) for f in held]
        for f in held:
            if not f.neutral:
                places["home" if f.home == t else "away"][1 - _went(f, t)[0]] += 1
        found.append({"margin": fsum(by) / len(by) if by else None,
                      "faced": fsum(met) / len(met) if met else None, **places})  # fmt: skip
    return {"sides": found}


def _ahead(season, kind, ask, sides) -> dict | None:
    if kind == "game" or season.competition.ranking is None:
        return None
    held = ahead(season, sides[0])
    to = [_share(season, f.away if f.home == sides[0] else f.home) for f in held]
    return {"games": len(held), "home": sum(f.home == sides[0] and not f.neutral for f in held),
            "faced": fsum(to) / len(to) if to else None,
            "owed": season.audit().short.get(sides[0], 0)}  # fmt: skip


CLUE: Mapping[str, Callable] = {
    "start": _start, "record": _record, "form": _form, "strength": _strength, "ahead": _ahead,
}  # fmt: skip


def title(text: str, sport: str) -> str:
    """What a season is called, without which one it is."""
    found = re.sub(r"( of)? ?\b\d{4}([–-]\d{2,4})?\b", "", text).strip()
    return found if found and not re.search(r"\d", found) else f"A season of {sport}"


# Looking at it.


def blind(app, s=None) -> dict:
    """The one that is on, as far as it has been told, and how somebody has done so far."""
    b, sports = _travelling(app).blind, {}
    for key, place in app.whole.items():
        row = sports.setdefault(place.sport, {"sport": place.sport, "seasons": 0, "over": 0})
        row["seasons"] += 1
        row["over"] += bool(app.decided(key))
    return {"after": len(app.journal.steps), "kinds": KINDS, "clues": CLUES, "knew": KNEW,
            "sports": list(sports.values()), "on": b and _on(app, b), "how": tally(app)}  # fmt: skip


def _travelling(app):
    if not hasattr(app, "blinds"):
        raise Unsupported("no season is being travelled here")
    return app


def _on(app, b: Blind) -> dict:
    from .travel import question

    place = app.whole[b.place]
    season = app._then(b.place, b.at)
    asks = None if b.kind == "game" else question(season.competition, b.ask["what"])["words"]
    told = {c: CLUE[c](season, b.kind, b.ask, b.sides) for c in b.told if c in CLUE}
    body = {
        "id": b.id, "kind": b.kind, "sport": place.sport, "title": title(place.title, place.sport),
        # How many it could be of. Where there is one of them, it is plain which one it is.
        "among": sum(k[:2] == b.place[:2] and bool(app.decided(k)) for k in app.whole),
        "asks": asks, "stage": b.stage, "clues": list(b.clues), "told": told,
        "said": [{k: x[k] for k in ("clue", "chance")} for x in b.said],
        "knew": b.knew, "named": b.named, "over": b.over, "seen": b.seen and b.over,
        "names": _names(place, season, b) if b.named else None,
        "came": _came(app, place, b) if b.over else None,
    }  # fmt: skip
    return body


def _names(place, season, b: Blind) -> dict:
    from .travel import Clock

    rules = season.competition
    f = listed(season, b.ask["games"][0]) if b.kind == "game" else None
    return {"sides": [place.names.get(t) or rules.team(t).name or t for t in b.sides],
            "title": place.title, "day": Clock(b.at, rules.zone).says(),
            "starts": f and stamp(f.starts), "zone": rules.zone}  # fmt: skip


def _came(app, place, b: Blind) -> dict:
    """What came of it, by the results alone, and the score of every answer."""
    end = app._then(b.place, place.end)
    stands = app.stood(b.place, b.ask, place.end)["stands"]
    known = stands in (YES, NO)
    told = {"stands": stands, "scores": [
        challenge.score(x, stands == YES)["low"] if known and x["chance"] is not None else None
        for x in b.said]}  # fmt: skip
    if b.kind == "game":
        f = listed(end, b.ask["games"][0])
        if f is not None and f.result is not None:
            won, _ = _went(f, b.sides[0])
            score = f.result.home, f.result.away
            told |= {"won": won, "score": None if score[0] is None else
                     list(score if f.home == b.sides[0] else score[::-1])}  # fmt: skip
    elif end.competition.ranking is not None:
        told["record"] = _row(end, b.sides[0])
    return told


def foretell(app, s=None) -> dict:
    """What the forecast of that day said, once it is to be told. Its ID is told with the names."""
    b = _travelling(app).blind
    if b is None or "forecast" not in b.told:
        raise Unsupported("the forecast is told after your own chances")
    told = app._job(*forecast(app, b))
    if "refused" in told:  # Why there is none can have names in it.
        return dict(told) if b.named else {"refused": "there is none of that day"}
    # Its ID is the one the open rounds show.
    return {k: v for k, v in told.items() if b.named or k != "simulation"} | {
        "too_sure": too_sure(app, b)}  # fmt: skip


def too_sure(app, b: Blind) -> bool:
    """Whether forecasts like this one were found to be too sure of themselves. It is said where that
    was counted and nowhere else, so False is no word that they were not."""
    if b.kind == "game" or b.place[:2] != ("basketball", "nba"):
        return False
    return _start(app._then(b.place, b.at), b.kind, b.ask, b.sides)["left"] > SURE


def forecast(app, b: Blind) -> tuple[tuple, Callable]:
    """The chance that the season played out from that day gives it, by the clock of that day, as a
    job for ``Application._job``: by what it is told apart, and how it is made.

    It is worked out apart from what the application is at, since that would tell the day.
    """
    from .application import Application
    from .travel import Clock, _counted, clocked, happens

    place = app.whole[b.place]

    def make(tell) -> dict:
        apart = Application([clocked(place, Clock(b.at, place.records.competition.zone))])
        s = apart.select({"cutoff": stamp(b.at)})
        try:
            world = apart.world(s)
            if world.refused:
                return {"refused": _counted(world.refused)}
            made = _Asker(world.future)
            told = made("chance", happens(made, b.ask) if b.kind == "game"
                        else made.outcome(b.ask["team"], b.ask["what"]))  # fmt: skip
        except Unsupported as why:
            return {"refused": str(why)}
        return {"value": told["value"], "error": told["error"], "draws": s.draws,
                "simulation": world.future.id}  # fmt: skip

    return ("blind", b.place, stamp(b.at), canonical(b.ask)), make


# How somebody does.


def tally(app) -> dict:
    """How near somebody's chances were after each thing they were told, over every round of these.

    One that was left counts as far as it went, if it was said before whether they
    knew who it was. What came of it is told at the very end, so nobody can have
    left it for that. The one that is on is left out, since counting its
    answers would tell how it went.
    """
    from .record import steps

    out = dict.fromkeys(("knew", "seen", "unasked", "void", "passed", "elsewhere"), 0)
    rows: list[dict] = []
    on = app.blind
    made = [b for b in app.blinds if b.over or on is None or b.id != on.id]
    asked = [b.knew for b in made if b.knew is not None]
    for b in made:
        if app.here(b) is None:
            out["elsewhere"] += 1
            continue
        stands = app.stood(b.place, b.ask, app.whole[b.place].end)["stands"]
        why = "void" if stands not in (YES, NO) else None
        row: dict[str, dict] = {}
        for x in b.said:
            if x["chance"] is None:
                out["passed"] += 1
            elif left := why or b.counts(x):
                out[left] += 1
            else:
                row[x["clue"]] = {"chance": x["chance"], "came": stands == YES,
                                  "score": (x["chance"] - (stands == YES)) ** 2}  # fmt: skip
        if row:
            rows.append({"kind": b.kind, "own": len(b.clues), "by": row})
    after = []
    for clue in CLUES:
        held = [r["by"][clue] for r in rows if clue in r["by"]]
        if held:
            after.append({"clue": clue, "answers": len(held),
                          "score": fsum(x["score"] for x in held) / len(held),
                          "due": fsum(x["chance"] * (1 - x["chance"]) for x in held) / len(held),
                          "worth": _worth(rows, clue)})  # fmt: skip
    # The last chance somebody gave without knowing who it was. One for each round.
    last = [x for r in rows if (x := _unnamed(r))]
    return {"rounds": len(made), "left": out, "after": after, "enough": ENOUGH,
            "asked": len(asked), "knew": sum(k != "no" for k in asked), "answers": len(last),
            "steps": steps({**x, "ask": {"kind": "games"}} for x in last)}  # fmt: skip


def _unnamed(row: Mapping) -> dict | None:
    return next((row["by"][c] for c in reversed(CLUES) if c in CLUE and c in row["by"]), None)


def _worth(rows: Iterable[Mapping], clue: str) -> dict:
    """What one more thing was worth: how much nearer the chances were after it than before it,
    over the rounds that have both."""
    order, apart = list(CLUES), []
    for r in rows:
        before = [c for c in order[: order.index(clue)] if c in r["by"]]
        if clue in r["by"] and before:
            apart.append(r["by"][before[-1]]["score"] - r["by"][clue]["score"])
    n = len(apart)
    told = {"rounds": n, "nearer": fsum(apart) / n if n else None, "error": None, "says": None}
    if n < 2:
        return told
    error = sqrt(fsum((x - told["nearer"]) ** 2 for x in apart) / (n - 1) / n)
    clear = n >= ENOUGH and abs(told["nearer"]) > CLEAR * error
    return told | {"error": error,
                   "says": ("nearer" if told["nearer"] > 0 else "further") if clear else None}  # fmt: skip


# Taking a step of it.


def steps_of(app) -> dict[str, Callable]:
    """The ``STEPS`` somebody can take, by name. Each gives what is written down of it."""
    made = _deal(app), _guess(app), _tell(app), _drop(app)
    return dict(zip(STEPS, made, strict=True))


def _deal(app) -> Callable:
    def take(sport=None, kind=None) -> dict:
        if app.hides:
            raise Unsupported("one is dealt already. Finish it, or leave it")
        salt = app.salt()
        return {"blind": len(app.blinds) + 1, "salt": salt,
                **deal(app, salt, sport=sport, kind=kind)}  # fmt: skip

    return take


def _open(app) -> Blind:
    if app.blind is None:
        raise Unsupported("nothing is dealt")
    return app.blind


def _guess(app) -> Callable:
    def take(chance=None, last=False, remembers=None) -> dict:
        from .travel import _given

        b = _open(app)
        if b.over:
            raise Unsupported("that one is over. Have another dealt")
        if b.stage == "who":
            raise Unsupported("say first whether you know who they are")
        if type(last) is not bool:
            raise ValueError("say whether it is your last word, yes or no")
        given = {} if chance is None else {"chance": _given(chance=chance)["chance"]}
        if b.stage == "names":
            if remembers not in KNEW:
                raise ValueError(f"say whether you remember how it went: {', '.join(KNEW)}")
            given["remembers"] = remembers
        elif remembers is not None:
            raise ValueError("nobody can remember it before they know who it is")
        return {"blind": b.id, **given, **({"last": True} if last else {})}

    return take


def _tell(app) -> Callable:
    def take(tell=True, knew=None) -> dict:
        b = _open(app)
        if type(tell) is not bool:
            raise ValueError("say whether you want to be told, yes or no")
        if b.over:
            if b.named:
                raise Unsupported("you have been told")
            if not tell or knew is not None:
                raise ValueError("it is over. All there is to ask for is who it was")
            return {"blind": b.id, "tell": True}
        if b.stage != "who":
            raise Unsupported("give your chance first, or pass")
        if knew not in KNEW:
            raise ValueError(f"say whether you know who they are: {', '.join(KNEW)}")
        return {"blind": b.id, "tell": tell, "knew": knew}

    return take


def _drop(app) -> Callable:
    def take() -> dict:
        b = _open(app)
        if b.over:
            raise Unsupported("that one is over")
        return {"blind": b.id}

    return take


__all__ = ["CLUES", "KINDS", "KNEW", "Blind", "bears", "begun", "blind", "deal", "decided",
           "forecast", "foretell", "foretold", "steps_of", "tally", "title"]  # fmt: skip
