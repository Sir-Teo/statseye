"""Questions in words, with a grammar: read, checked against what is known, and answered.

    from statseye.engine.season.ask import World, ask

    world = World(future=season.simulate(20_000, seed=42), history=past, book=book)
    ask(world, "chance of champion(corran)")
    ask(world, "chance of wins(corran) >= 7 and not playoffs(dunmere) given beats(corran, g1)")
    ask(world, "average of wins(team) for each team if g1 = corran, cancel(g2) top 5")
    ask(world, "past share of home_win where lead(halftime) between -5 and 5 by overtime")
    ask(world, "rate of pts(corran-1) - pts(corran-2)")
    ask(world, "P(champion(corran) | first(corran))")     # the same as: chance of … given …
    ask(world, "average of wins(corran, next(3))")
    ask(world, "stakes of champion(corran) top 3")        # the games left that say most of it
    ask(world, "path to champion(corran) at 60%")         # results that would take it there
    ask(world, "Which three remaining games most affect Corran's championship probability?")

A question is read into a tree of small parts, every part is checked for
what it is, and only then is it answered, by the same code that answers
it when asked in Python. Nothing typed is ever run as code. What cannot
be asked is refused at the word where it goes wrong.

``given`` and ``if`` are two questions. ``given`` keeps the simulated
seasons in which something happens. ``if`` changes the season and plays
it again, and its answer is set beside the season as it is.

Every part of a question of a season to come is read from the same
simulated seasons, however many it has. So each answer names the one
simulation, and says how many of its seasons the answer rests on: those a
condition kept, and those in which what was asked happened. Where two
things are asked together it gives each alone beside them. Where something
is given it gives the chance without it. A player's figures are no part of
those seasons, and are never joined to them.

A sentence in plain words is read by ``phrases`` into one of these
questions, and the answer gives the question it was read as.
"""

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from difflib import get_close_matches
from math import ceil, floor, fsum, prod, sqrt
from zoneinfo import ZoneInfo

from ...core import canonical, digest, stamp
from ..future import Unsupported
from ..past import FIELDS, Field, Query
from ..query import Event
from .change import SeasonComparison, replay
from .dashboard import ENOUGH, SEEN, THIN, standing
from .horizons import CONDITIONAL, SUPPORTED
from .workspace import Scenario, _clear

FORMAT = 1
LONGEST = 2_000
"""Characters in a question."""
DEEPEST = 40
"""Parentheses inside parentheses."""
LEVELS = (0.05, 0.25, 0.5, 0.75, 0.95)
TOP = 5
"""Games given for ``stakes`` where no number is."""
DIRECT, SAMPLED = "direct", "sampled"
"""How a chance was come by: the one a game is played with, or a count of simulated seasons."""

WORDS = frozenset(
    "chance average spread distribution past share rate of given if for each top at by where "
    "and or not between".split()
)


class Mistake(ValueError):
    """A question that cannot be read, or asks for what is not there. ``at`` is the place, and
    None where it is all of it."""

    def __init__(self, why: str, at: int | None = 0, text: str = ""):
        self.why, self.at, self.text = why, at, text
        super().__init__(why)

    def within(self, text: str) -> "Mistake":
        return self if self.text else type(self)(self.why, self.at, text)

    def __str__(self):
        if not self.text:
            return self.why
        where = "" if self.at is None else f"\n  {' ' * self.at}^"
        return f"{self.why}\n  {self.text}{where}"


class Lacking(Mistake):
    """A question that one team cannot be asked, as it has no such game, though another may."""


# The parts of a question. Where each was typed is kept, and is no part of what it says.


@dataclass(frozen=True)
class Name:
    """A word or a quoted text: a team, a game, a player, a field."""

    text: str
    at: int = field(default=0, compare=False)

    def __str__(self):
        plain = _PLAIN.fullmatch(self.text) and not _NUMBER.fullmatch(self.text)
        if plain and self.text not in WORDS:
            return self.text
        return json.dumps(self.text, ensure_ascii=False)

    def to_dict(self):
        return {"name": self.text}


@dataclass(frozen=True)
class Number:
    value: float
    at: int = field(default=0, compare=False)

    def __str__(self):
        return _figures(self.value)

    def to_dict(self):
        return {"number": self.value}


@dataclass(frozen=True)
class Call:
    """A named thing of some others: ``wins(corran)``."""

    name: str
    args: tuple
    at: int = field(default=0, compare=False)

    def __str__(self):
        return f"{self.name}({', '.join(map(str, self.args))})"

    def to_dict(self):
        return {"call": self.name, "of": [a.to_dict() for a in self.args]}


@dataclass(frozen=True)
class Not:
    of: object
    at: int = field(default=0, compare=False)

    def __str__(self):
        return f"not {_held(self.of)}"

    def to_dict(self):
        return {"not": self.of.to_dict()}


@dataclass(frozen=True)
class Joined:
    """Two sides and ``and``, ``or``, a sign or a comparison between them."""

    op: str
    left: object
    right: object
    at: int = field(default=0, compare=False)

    def __str__(self):
        return f"{_held(self.left)} {self.op} {_held(self.right)}"

    def to_dict(self):
        return {"op": self.op, "left": self.left.to_dict(), "right": self.right.to_dict()}


@dataclass(frozen=True)
class Between:
    of: object
    low: object
    high: object
    at: int = field(default=0, compare=False)

    def __str__(self):
        return f"{_held(self.of)} between {self.low} and {self.high}"

    def to_dict(self):
        return {"between": self.of.to_dict(), "low": self.low.to_dict(),
                "high": self.high.to_dict()}  # fmt: skip


def _figures(value: float) -> str:
    """A number written out in full, so that it reads back as itself."""
    whole = int(value)
    return str(whole) if value == whole else format(Decimal(repr(float(value))), "f")


def _shown(part, rules):
    """A question, or a part of one, with each team a source knows by a bare number by its name
    instead. It is the same question, for a person to read."""
    if isinstance(part, Question):
        keep = {k: v if v is None else _shown(v, rules) for k, v in (
            ("of", part.of), ("given", part.given))}  # fmt: skip
        return replace(part, **keep, changes=tuple(_shown(c, rules) for c in part.changes))
    if isinstance(part, Name):
        known = part.text.isdigit() and part.text in rules.ids
        return Name(rules.team(part.text).name, part.at) if known else part
    if isinstance(part, Call):
        return replace(part, args=tuple(_shown(a, rules) for a in part.args))
    if isinstance(part, Joined):
        return replace(part, left=_shown(part.left, rules), right=_shown(part.right, rules))
    if isinstance(part, (Not, Between)):
        return replace(part, of=_shown(part.of, rules))
    return part


def _held(part) -> str:
    """A part as it stands inside another, with parentheses wherever two could be read."""
    return f"({part})" if isinstance(part, (Joined, Between, Not)) else str(part)


@dataclass(frozen=True)
class Question:
    """One question, read. ``str`` writes it in one settled way, and that reads back as the same."""

    ask: str
    """``chance``, ``average``, ``spread``, ``distribution``, ``stakes``, ``path``,
    ``past share``, ``past average`` or ``rate``."""
    of: object
    given: object | None = None
    changes: tuple = ()
    each: tuple | None = None
    """``("team",)``, or ``("player", team)``."""
    top: int | None = None
    levels: tuple[float, ...] = ()
    where: object | None = None
    by: tuple = ()

    def __str__(self):
        text = f"{self.ask} {'to' if self.ask == 'path' else 'of'} {self.of}"
        if self.levels:
            text += " at " + ", ".join(f"{_figures(round(100 * q, 10))}%" for q in self.levels)
        if self.where is not None:
            text += f" where {self.where}"
        if self.by:
            text += " by " + ", ".join(map(str, self.by))
        if self.each:
            text += f" for each {self.each[0]}"
            text += f" of {self.each[1]}" if len(self.each) > 1 else ""
        if self.given is not None:
            text += f" given {self.given}"
        if self.changes:
            text += " if " + ", ".join(
                f"{c.left} = {c.right}" if isinstance(c, Joined) else str(c) for c in self.changes
            )
        return text + (f" top {self.top}" if self.top else "")

    @property
    def id(self) -> str:
        return digest(canonical({"format": FORMAT, **self.to_dict()}))

    def to_dict(self) -> dict:
        body = {
            "ask": self.ask,
            "of": self.of.to_dict(),
            "given": self.given and self.given.to_dict(),
            "if": [c.to_dict() for c in self.changes],
            "each": self.each and [x if isinstance(x, str) else x.to_dict() for x in self.each],
            "top": self.top,
            "at": list(self.levels),
            "where": self.where and self.where.to_dict(),
            "by": [f.to_dict() for f in self.by],
        }
        return {k: v for k, v in body.items() if v not in (None, [])}

    @classmethod
    def from_dict(cls, body: Mapping) -> "Question":
        """A question from its data. It is written out and read again, so it obeys the same rules."""
        known = {"ask", "of", "given", "if", "each", "top", "at", "where", "by"}
        if not isinstance(body, Mapping) or set(body) - known or not {"ask", "of"} <= set(body):
            raise Mistake("this is not a question's data")
        try:
            return cls._made(body)
        except Mistake:
            raise
        except (TypeError, ValueError, AttributeError, KeyError, RecursionError):
            raise Mistake("this is not a question's data") from None

    @classmethod
    def _made(cls, body: Mapping) -> "Question":
        part = lambda key: None if body.get(key) is None else _part(body[key])  # noqa: E731
        each = body.get("each")
        made = cls(
            ask=body["ask"], of=_part(body["of"]), given=part("given"), where=part("where"),
            changes=tuple(_part(c) for c in body.get("if", ())),
            each=each and (each[0], *(_part(x) for x in each[1:])), top=body.get("top"),
            levels=tuple(body.get("at", ())), by=tuple(_part(f) for f in body.get("by", ())),
        )  # fmt: skip
        if read(str(made)) != made:
            raise Mistake("this data does not write out as a question")
        return made


def _part(body):
    """One part of a question from its data."""
    if not isinstance(body, Mapping):
        raise Mistake("this is not a question's data")
    keys = set(body)
    if keys == {"name"} and isinstance(body["name"], str):
        return Name(body["name"])
    if keys == {"number"} and type(body["number"]) in (int, float):
        return Number(float(body["number"]))
    if keys == {"call", "of"} and isinstance(body["call"], str):
        return Call(body["call"], tuple(_part(a) for a in body["of"]))
    if keys == {"not"}:
        return Not(_part(body["not"]))
    if keys == {"op", "left", "right"}:
        return Joined(body["op"], _part(body["left"]), _part(body["right"]))
    if keys == {"between", "low", "high"}:
        return Between(*(_part(body[k]) for k in ("between", "low", "high")))
    raise Mistake(f"a question has no part with {', '.join(sorted(map(str, keys)))}")


# Reading.

_PLAIN = re.compile(r"[A-Za-z0-9_](?:[A-Za-z0-9_:'-]|\.(?=[A-Za-z0-9_]))*")
_NUMBER = re.compile(r"(0|[1-9]\d*)(\.\d+)?", re.ASCII)
_TOKEN = re.compile(
    r"""\s*(?:(?P<quoted>"(?:[^"\\]|\\.)*")
    |(?P<word>[A-Za-z0-9_](?:[A-Za-z0-9_:'-]|\.(?=[A-Za-z0-9_]))*)
    |(?P<sign>>=|<=|!=|==|[-+*=<>(),%|]))""",
    re.VERBOSE,
)
COMPARES = {"=": "=", "==": "=", "!=": "!=", "<": "<", "<=": "<=", ">": ">", ">=": ">="}
FLIP = {"=": "=", "!=": "!=", "<": ">", "<=": ">=", ">": "<", ">=": "<="}


def _tokens(text: str) -> list[tuple[str, str, int]]:
    if not isinstance(text, str) or not text.strip():
        raise Mistake("ask something")
    if len(text) > LONGEST:
        raise Mistake(f"a question has at most {LONGEST:,} characters")
    found, at, end = [], 0, len(text.rstrip())
    while at < end:
        held = _TOKEN.match(text, at)
        if held is None:
            at += len(text[at:]) - len(text[at:].lstrip())
            why = "this quotation is not closed" if text[at] == '"' else "this cannot be read"
            raise Mistake(why, at)
        kind, start = held.lastgroup, held.start(held.lastgroup)
        token = held[kind]
        if kind == "quoted":
            try:
                token = json.loads(token)
            except ValueError:
                raise Mistake("this quotation cannot be read", start) from None
            if not token.strip():
                raise Mistake("there is nothing in these quotes", start)
        elif kind == "word" and _NUMBER.fullmatch(token):
            kind = "number"
            if len(token) > 15:
                raise Mistake("this number is too long. Put a name in quotes", start)
        found.append((kind, token, start))
        at = held.end()
    found.append(("end", "", end))
    return found


class _Reader:
    """Reads one question from left to right. ``and`` binds closer than ``or``, as usual."""

    def __init__(self, text: str):
        self.held, self.n, self.deep = _tokens(text), 0, 0

    @property
    def at(self) -> int:
        return self.held[self.n][2]

    def sees(self, *texts: str) -> bool:
        kind, text, _ = self.held[self.n]
        return kind in ("word", "sign") and text in texts

    def takes(self, *texts: str) -> str | None:
        if not self.sees(*texts):
            return None
        self.n += 1
        return self.held[self.n - 1][1]

    def wants(self, text: str, where: str) -> None:
        if not self.takes(text):
            got = self.held[self.n][1]
            raise Mistake(f"expected {text!r} {where}" + (f", not {got!r}" if got else ""), self.at)

    def whole(self) -> int:
        kind, text, at = self.held[self.n]
        if kind != "number" or "." in text or text == "0":
            raise Mistake("a whole number above zero belongs here", at)
        self.n += 1
        return int(text)

    def question(self) -> Question:
        start = self.at
        if self.takes("past"):
            ask = self.takes("share", "average")
            if not ask:
                raise Mistake("ask for a 'share' or an 'average' of past games", self.at)
            ask = f"past {ask}"
        else:
            ask = self.takes("chance", "average", "spread", "distribution", "rate", "stakes",
                             "path", "P", "E")  # fmt: skip
            if not ask:
                raise Mistake(
                    "begin with chance, average, spread, distribution, stakes, path, rate, "
                    "past share or past average", start,
                )  # fmt: skip
        if ask in ("P", "E"):
            # As it is written in books: P(this | that), and E(a number | that).
            self.wants("(", f"after {ask!r}")
            told: dict = {"ask": "chance" if ask == "P" else "average", "of": self.either()}
            if self.takes("|"):
                told["given"] = self.either()
            self.wants(")", f"to close {ask}(")
            ask = told["ask"]
        else:
            self.wants("to" if ask == "path" else "of", f"after {ask!r}")
            told = {"ask": ask, "of": self.either()}
        while self.held[self.n][0] != "end":
            at = self.at
            word = self.takes("at", "where", "by", "for", "given", "if", "top")
            if not word:
                raise Mistake(f"this does not belong here: {self.held[self.n][1]!r}", at)
            key = {"at": "levels", "for": "each", "if": "changes"}.get(word, word)
            if key in told:
                raise Mistake(f"{word!r} is said twice", at)
            told[key] = getattr(self, f"_{key}")()
            fits = {"levels": ("spread", "path"), "where": ("past share", "past average"),
                    "by": ("past share", "past average"),
                    "given": (*SEASON, "stakes"), "changes": (*SEASON, "stakes", "path"),
                    "each": (*SEASON, "rate"), "top": (*SEASON, "rate", "stakes")}[key]  # fmt: skip
            if ask not in fits:
                raise Mistake(f"{word!r} is not for {ask!r}", at)
            if key == "each" and told["each"][0] != ("player" if ask == "rate" else "team"):
                raise Mistake(
                    f"{ask!r} is asked for each {'player' if ask == 'rate' else 'team'}", at
                )
        if ask == "path" and len(told.get("levels", ())) != 1:
            raise Mistake("say the one chance to bring it to, as in path to champion(team) at 60%",
                          start)  # fmt: skip
        if "top" in told and ask != "stakes" and (
            "each" not in told or ask not in ("chance", "average", "rate")
        ):  # fmt: skip
            raise Mistake(
                "'top' orders a chance, an average or a rate 'for each' of several", start
            )
        return Question(**told)

    def _levels(self):
        found = []
        while True:
            kind, text, at = self.held[self.n]
            if kind != "number" or not 0 < float(text) < 100:
                raise Mistake("a level is between 0% and 100%", at)
            self.n += 1
            self.wants("%", "after a level")
            found.append(round(float(text) / 100, 12))
            if not self.takes(","):
                return tuple(sorted(set(found)))

    def _where(self):
        return self.either()

    _given = _where

    def _by(self):
        found = [self.single()]
        while self.takes(","):
            found.append(self.single())
        return tuple(found)

    def _each(self):
        self.wants("each", "after 'for'")
        if self.takes("team"):
            return ("team",)
        if self.takes("player"):
            self.wants("of", "and a team after 'each player'")
            return "player", self.name()
        raise Mistake("'for each' goes with 'team' or 'player of' a team", self.at)

    def _top(self):
        return self.whole()

    def _changes(self):
        found = [self._change()]
        while self.takes(","):
            found.append(self._change())
        return tuple(found)

    def _change(self):
        at, first = self.at, self.single()
        if isinstance(first, Call):
            return first
        if not isinstance(first, Name):
            raise Mistake("a change begins with a game, or with out, move, cancel or withdraw", at)
        at = self.at
        if not self.takes("=", "=="):
            raise Mistake("say how the game goes, as in game = team", at)
        return Joined("=", first, self.name(), at)

    def name(self) -> Name:
        kind, text, at = self.held[self.n]
        if kind not in ("quoted", "word", "number") or (kind == "word" and text in WORDS):
            raise Mistake("a name belongs here" + (f", not {text!r}" if text else ""), at)
        self.n += 1
        return Name(text, at)

    # What is asked about, the loosest binding first.

    def either(self):
        left = self.both()
        while (at := self.at) is not None and self.takes("or"):
            left = Joined("or", left, self.both(), at)
        return left

    def both(self):
        left = self.negated()
        while (at := self.at) is not None and self.takes("and"):
            left = Joined("and", left, self.negated(), at)
        return left

    def negated(self):
        at = self.at
        if self.takes("not"):
            self.deeper(at)
            made = Not(self.negated(), at)
            self.deep -= 1
            return made
        return self.compared()

    def compared(self):
        left, at = self.sum(), self.at
        if self.takes("between"):
            low = self.sum()
            self.wants("and", "between the two bounds")
            return Between(left, low, self.sum(), at)
        if op := self.takes(*COMPARES):
            right = self.sum()
            if self.sees(*COMPARES, "between"):
                raise Mistake("compare two things at a time, joined by 'and'", self.at)
            return Joined(COMPARES[op], left, right, at)
        return left

    def sum(self):
        left = self.product()
        while (at := self.at) is not None and (op := self.takes("+", "-")):
            left = Joined(op, left, self.product(), at)
        return left

    def product(self):
        left = self.single()
        while (at := self.at) is not None and self.takes("*"):
            left = Joined("*", left, self.single(), at)
        return left

    def deeper(self, at) -> None:
        self.deep += 1
        if self.deep > DEEPEST:
            raise Mistake("this goes too deep", at)

    def single(self):
        kind, text, at = self.held[self.n]
        if kind == "sign" and text == "-":
            self.n += 1
            kind, text, _ = self.held[self.n]
            if kind != "number":
                raise Mistake("a minus sign in front belongs to a number", at)
            self.n += 1
            return Number(-float(text), at)
        if kind == "number":
            self.n += 1
            return Number(float(text), at)
        if kind == "sign" and text == "(":
            self.n += 1
            self.deeper(at)
            held = self.either()
            self.deep -= 1
            self.wants(")", "to close this")
            return held
        first = self.name()
        if kind != "word" or not self.takes("("):
            return first
        self.deeper(at)
        args = []
        if not self.sees(")"):
            args.append(self.single())
            while self.takes(","):
                args.append(self.single())
        self.wants(")", f"after what {text!r} is of")
        self.deep -= 1
        return Call(text, tuple(args), at)


SEASON = ("chance", "average", "spread", "distribution")


def read(text: str) -> Question:
    """A question from its words. It is only read: nothing is looked up and nothing is answered."""
    try:
        return _Reader(text).question()
    except Mistake as why:
        raise why.within(text) from None
    except RecursionError:
        raise Mistake("this question is too involved") from None


# What can be asked about.

TEAMS = {
    "wins": ("number", "games it wins"),
    "losses": ("number", "games it loses"),
    "draws": ("number", "games it draws"),
    "points": ("number", "points in the table"),
    "margin": ("number", "points scored less points conceded"),
    "seed": ("number", "its place in its group, from 1"),
    "first": ("event", "it ends first in its group. The same as seed(team) = 1"),
    "playoffs": ("event", "it plays in the round that makes up the field"),
    "direct": ("event", "it has a place in the field by its seed alone"),
    "champion": ("event", "it wins the title"),
    "finishes": ("event", "it ends in the places called this", "places"),
    "reaches": ("event", "it plays in this round", "round"),
    "beats": ("event", "it wins this game, its next one, or its next against a team", "game"),
    "loses": ("event", "it loses this game, its next one, or its next against a team", "game"),
    "meets": ("event", "it meets this team after the table, in any round or in one", "team"),
    "games": ("number", "games it plays in this round, those played already among them", "round"),
    "games_won": ("number", "games it wins in this round, those won already among them", "round"),
}
"""What can be asked of a team in a season to come, each with what it is and what it takes."""
MORE = {"meets": "round", "wins": "time", "losses": "time", "draws": "time", "points": "time",
        "beats": "day", "loses": "day"}  # fmt: skip
"""What some of them may also take. A time is a day or a number of games: ``wins(corran,
"2026-11-12")`` is its wins by the end of that day, the competition's own, with those it has
already, ``wins(corran, next(3))`` is how many of its next three games it wins, and
``wins(corran, left)`` how many of all it has left in the table."""
CHANGES = {
    "out": "out(player, team) or out(player, team, games)",
    "move": 'move(game, "2026-12-01T20:00:00Z")',
    "cancel": "cancel(game)",
    "withdraw": "withdraw(team)",
    "scenario": "scenario(name), one kept in a workspace",
}


PLAYERS = frozenset(
    "together pts reb oreb dreb ast stl blk tov pf min minutes fgm fga fg3m fg3a ftm fta shots "
    "assists rebounds plays status available".split()
)
"""Words for a player's own figures, with whatever else a book counts. They are told apart from
the season's, and joined to nothing of it."""


def _near(word: str, known: Iterable[str], what: str, at: int) -> Mistake:
    known = [str(k) for k in known]
    close = get_close_matches(word, known, 3, 0.6) or get_close_matches(
        word.lower(), [k.lower() for k in known], 3, 0.6
    )
    by = {k.lower(): k for k in known}
    close = [k if k in known else by[k] for k in close]
    hint = f". Did you mean {' or '.join(map(str, map(Name, close)))}?" if close else ""
    if not close and len(known) <= 12:
        hint = f". Known: {', '.join(map(str, map(Name, known)))}"
    return Mistake(f"no {what} is called {word!r}{hint}", at)


@dataclass
class World:
    """What questions are answered from. Each part may be missing, and then says so."""

    future: object | None = None
    """A season played out: ``season.simulate(...)``."""
    history: object | None = None
    """Past games: ``engine.history(...)``."""
    book: object | None = None
    """What is on record of the players: a ``people.Book``."""
    workspace: object | None = None
    """Where ``scenario(name)`` is looked up."""
    only: str | None = None
    """Why past games and players are not asked here, where that is meant so."""

    def __post_init__(self):
        self._made = {}

    def changed(self, scenario: Scenario):
        """The season played again with a scenario put in, made once."""
        if scenario.id not in self._made:
            self._made[scenario.id] = replay(
                self.future, scenario.apply(self.future.season),
                provider=scenario.chances(self.future.plan.provider),
            )  # fmt: skip
        return self._made[scenario.id]

    def vocabulary(self) -> dict[str, dict[str, str]]:
        """Everything that can be named here, and what it is."""
        found: dict[str, dict[str, str]] = {}
        if self.future is not None:
            rules = self.future.competition
            found["of a season to come"] = {
                f"{k}({', '.join(('team', *v[2:]))})": v[1]
                + (
                    f", with those so far. By the end of a day: {k}(team, day). Over its next "
                    f"games: {k}(team, next(3)). Over all it has left: {k}(team, left)"
                    if MORE.get(k) == "time"
                    else ""
                )
                + (
                    f". In place of a game: {k}(team, next), {k}(team, team) or "
                    f"{k}(team, team, day)"
                    if MORE.get(k) == "day"
                    else ""
                )
                for k, v in TEAMS.items()
            }
            found["of a season to come"]["count(event, event, ...)"] = "how many of them happen"
            found["teams"] = {t.id: t.name for t in rules.teams}
            found["games to come"] = {
                f.id: f"{f.away} at {f.home}" for f in self.future.season.remaining
            }
            found["changes after 'if'"] = {"game = team": "or draw, or a score, home side first",
                                           **dict.fromkeys(CHANGES.values(), "")}  # fmt: skip
        if self.history is not None:
            found["of past games"] = {
                k if isinstance(v, Field) else f"{k}(moment)":
                v.kind if isinstance(v, Field) else v("halftime").kind for k, v in FIELDS.items()
            }  # fmt: skip
        if self.book is not None:
            found["of players"] = {f"{c}(player)": f"in {self.book.exposure()[2]}"
                                   for c in self.book.counts()}  # fmt: skip
            found["of players"]["together(player, ...)"] = "the score with all of them on the floor"
        return found


class _Season:
    """Gives each part of a question about a season to come its type, and makes it answerable."""

    def __init__(self, world: World, each: str | None = None):
        if world.future is None:
            raise Unsupported("no season to come is given to ask about")
        self.future, self.rules, self.each = world.future, world.future.competition, each
        self.players = PLAYERS | set(world.book.counts() if world.book is not None else ())
        self.reads: dict[str, dict] = {}
        """Which games each part was read as, where the question does not name them."""
        self.counts: dict[str, dict] = {}
        """Of each total over the table, how much of it there is already."""
        self.known: dict[str, tuple] = {}
        """What each part that can be said in more than one way is of."""
        self.counted: list[tuple[str, object]] = []
        """The things a count is of, as they were said."""

    def team(self, part) -> tuple[Name, str]:
        text, at = _text(part, "a team")
        if text == "team" and self.each is not None:
            return Name("team", at), self.each
        try:
            id = self.rules.team(text).id
        except KeyError:
            if text == "team":
                raise Mistake("add 'for each team' to ask this of every team", at) from None
            known = [x for t in self.rules.teams for x in dict.fromkeys((t.id, t.name))]
            raise _near(text, known, "team", at) from None
        return Name(id, at), id

    def settle(self, part):
        """The part with its names settled, its type and what answers it."""
        if isinstance(part, Number):
            return part, "constant", part.value
        if isinstance(part, Name):
            if part.text in TEAMS:
                raise Mistake(f"say whose: {part.text}(team)", part.at)
            raise _near(part.text, TEAMS, "question", part.at)
        if isinstance(part, Call) and part.name == "count":
            return self._count(part)
        if isinstance(part, Call):
            return self._call(part)
        if isinstance(part, Not):
            inner, kind, event = self.settle(part.of)
            _want(kind, "event", "not", part.of)
            return Not(inner, part.at), "event", ~event
        if isinstance(part, Between):
            return self._between(part)
        one, kind1, a = self.settle(part.left)
        two, kind2, b = self.settle(part.right)
        if part.op in ("and", "or"):
            _want(kind1, "event", part.op, part.left)
            _want(kind2, "event", part.op, part.right)
            return Joined(part.op, one, two, part.at), "event", a & b if part.op == "and" else a | b
        _want(kind1, "number", part.op, part.left)
        _want(kind2, "number", part.op, part.right)
        if part.op in FLIP:
            if kind1 == kind2 == "constant":
                raise Mistake("neither side of this depends on the season", part.at)
            op = part.op
            if kind1 == "constant":
                one, two, a, b, op = two, one, b, a, FLIP[op]
            return Joined(op, one, two, part.at), "event", _OPS[op](a, b)
        if part.op == "*" and "constant" not in (kind1, kind2):
            raise Mistake("only a number multiplies here", part.at)
        made = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b}[part.op]()
        kind = "constant" if kind1 == kind2 == "constant" else "number"
        return Joined(part.op, one, two, part.at), kind, made

    def _between(self, part):
        of, kind, a = self.settle(part.of)
        _want(kind, "number", "between", part.of)
        if kind == "constant":
            raise Mistake("this does not depend on the season", part.at)
        low, high = _bounds(part)
        return Between(of, Number(low), Number(high), part.at), "event", (a >= low) & (a <= high)

    def _call(self, part):
        if part.name in self.players:
            raise Mistake(f"{part.name} is of players, whose figures are estimated apart: they are "
                          "no part of the simulated seasons, so the two have no joint or "
                          "conditional chance here. Ask of players alone", part.at)  # fmt: skip
        if part.name not in TEAMS:
            raise _near(part.name, TEAMS, "question", part.at)
        kind, _, *takes = TEAMS[part.name]
        more = MORE.get(part.name)
        if not 1 + len(takes) <= len(part.args) <= 1 + len(takes) + (more is not None):
            said = " and ".join(("a team", *(f"a {x}" for x in takes)))
            raise Mistake(f"{part.name} takes {said}" + (f", or that and a {more}" if more else ""),
                          part.at)  # fmt: skip
        name, id = self.team(part.args[0])
        if part.name == "first":
            # Asked either way, it is one question.
            return self.settle(Joined("=", Call("seed", (name,), part.at), Number(1.0), part.at))
        if part.name in ("beats", "loses"):
            return self._game(part, name, id)
        if more == "time" and len(part.args) == 2 and isinstance(part.args[1], Call):
            return self._next(part, name, id)
        if more == "time" and len(part.args) == 2 and _text(part.args[1], "a time")[0] == "left":
            return self._left(part, name, id)
        held, rest = self.future.team(id), [_text(a, f"a {x}") for a, x in
                                            zip(part.args[1:], [*takes, more], strict=False)]  # fmt: skip
        args = [name, *(Name(t, at) for t, at in rest)]
        if more == "time" and rest:
            day, at = rest[0]
            try:
                made = getattr(held, f"{part.name}_by")(day)
            except Unsupported as why:
                raise Mistake(str(why), at) from None
            return Call(part.name, tuple(args), part.at), kind, made
        if part.name == "meets":
            other, two = self.team(part.args[1])
            if two == id:
                raise Mistake("a team does not meet itself", part.at)
            args[1] = other
            round = None
            if len(rest) > 1:
                round = self._round(*rest[1])
            made = self.future.meets(id, two, round=round)
        elif part.name == "reaches":
            made = held.reaches(self._round(*rest[0]))
        elif part.name in ("games", "games_won"):
            made = getattr(held, f"{part.name}_in")(self._round(*rest[0]))
        elif part.name == "finishes":
            if rest[0][0] not in self.rules.places:
                raise _near(rest[0][0], self.rules.places, "set of places", rest[0][1])
            made = held.finishes(rest[0][0])
        else:
            made = getattr(held, {"playoffs": "makes_playoffs", "direct": "qualifies_directly"}
                           .get(part.name, part.name))  # fmt: skip
            if more == "time":
                self._total(part.name, id)
        return Call(part.name, tuple(args), part.at), kind, made

    def _total(self, what: str, id: str) -> None:
        """Keeps how much of a total over the table there is already, for the answer to say."""
        says = str(_shown(Call(what, (Name(id),)), self.rules))
        sides = [(f.result.winner * (1 if f.home == id else -1)) for f in
                 self.future.season.settled if id in f.sides and f.counts]  # fmt: skip
        worth = {"wins": (1, 0, 0), "draws": (0, 1, 0), "losses": (0, 0, 1),
                 "points": self.rules.points or (0, 0, 0)}[what]  # fmt: skip
        given = self.future._now[id].given if what == "points" else 0
        self.counts[says] = {"says": says, "so_far": sum(worth[1 - x] for x in sides) + given,
                             "left": len(self.future.team(id).games_left()),
                             **({"given": given} if given else {})}  # fmt: skip

    def _read(self, said: Call, games, left: int | None = None) -> None:
        """Keeps which games a part was read as, for the answer to name."""
        says = str(_shown(said, self.rules))
        self.reads[says] = {"says": says, "left": left, "games": [
            {"game": f.id, "label": _between(self.rules, f.home, f.away), "home": f.home,
             "away": f.away, "starts": f.starts and stamp(f.starts),
             "under_way": f.status == "in_progress"} for f in games]}  # fmt: skip

    def _left(self, part, name, id):
        """``wins(team, left)``: counted over all it has left in the table, and none so far."""
        at = part.args[1].at
        if self.rules.bracket is not None and not self.future.season.remaining:
            raise Lacking("the table is over, so no game of it is left to count. Of a round, ask "
                          f"games_won({Name(id)}, {Name(self.future.bracket.rounds[-1])})",
                          at)  # fmt: skip
        held = self.future.team(id)
        try:
            made = getattr(held, f"{part.name}_left")()
        except Unsupported as why:
            raise Lacking(str(why), at) from None
        said = Call(part.name, (name, Name("left", at)), part.at)
        games = held.games_left()
        self._read(Call(part.name, (Name(id), said.args[1])), games)
        self._over(said, part.name, id, games)
        return said, "number", made

    def _over(self, said, what: str, id: str, games) -> None:
        """Keeps what a count over some games is of. Of one game it is who wins it."""
        one = None
        if len(games) == 1 and what in ("wins", "losses"):
            (other,) = {*games[0].sides} - {id}
            one = self._won(games[0], id if what == "wins" else other)
        self.known[str(said)] = ("over", what, id, frozenset(f.id for f in games), one)

    def _won(self, f, winner: str) -> tuple:
        """One side winning a game. Where none is drawn, the other losing it is the same, except
        for a game after the table, which may not be played at all."""
        if self.rules.draws or winner == f.home or f.id in self.future._knocked:
            return "wins", f.id, winner
        return _not(("wins", f.id, f.home))

    def _next(self, part, name, id):
        """``wins(team, next(3))``: counted over those games alone."""
        window = part.args[1]
        n = window.args[0] if len(window.args) == 1 else None
        whole = isinstance(n, Number) and n.value == int(n.value) and n.value >= 1
        if window.name != "next" or not whole:
            raise Mistake("a time is a day, or next(3) for the next three games", window.at)
        held = self.future.team(id)
        try:
            games = held.next_games(int(n.value))
            made = getattr(held, f"{part.name}_next")(int(n.value))
        except Unsupported as why:
            raise Lacking(str(why), window.at) from None
        said = Call(part.name, (name, Call("next", (n,), window.at)), part.at)
        self._read(Call(part.name, (Name(id), *said.args[1:])), games)
        self._over(said, part.name, id, games)
        return said, "number", made

    def _game(self, part, name, id):
        """A team winning or losing one game: one named, its next, or its next against a team, on
        a day where one is given."""
        text, at = _text(part.args[1], "a game, a team or next")
        # Of the table, or a listed game after it between two known teams.
        coming = {f.id: f for f in self.future.season.fixtures if f.remaining
                  and (f.id in self.future._place or f.id in self.future._knocked)}  # fmt: skip
        wins = part.name == "beats"
        if text in coming and len(part.args) == 2:
            f = coming[text]
            if id not in f.sides:
                raise Mistake(f"{id} does not play in {text}", at)
            other = next(x for x in f.sides if x != id)
            # A game one side loses is one the other wins: asked either way, it is one question.
            said = (name if wins else Name(other, name.at), Name(text, at))
            made = self.future.wins_fixture(text, id if wins else other)
            told = Call("beats", said, part.at)
            self.known[str(told)] = self._won(f, id if wins else other)
            return told, "event", made
        try:
            if text == "next" and len(part.args) == 2:
                left = [f for f in coming.values() if id in f.sides]
                if left and not any(f.id in self.future._place for f in left):
                    # The table is over for it: the next of its games after that.
                    # One with no time yet comes after those that have one, as the bracket has it.
                    f = min(left, key=lambda f: (f.starts is None, f.starts or f.id, f.id))
                    if f.starts is None and len(left) > 1:
                        raise Unsupported(f"no game of {id}'s after the table has a start time, so "
                                          "which is its next is not known. Name the game")  # fmt: skip
                else:
                    (f,) = self.future.team(id).next_games(1)
                said, left = (name, Name("next", at)), None
            else:
                try:
                    rival, two = self.team(part.args[1])
                except Mistake:
                    known = [*coming, *(x for t in self.rules.teams for x in (t.id, t.name))]
                    raise _near(text, dict.fromkeys(known), "game still to come, or team",
                                at) from None  # fmt: skip
                if two == id:
                    raise Mistake("a team does not play itself", at)
                said = (name, rival)
                f, left = self._between_them(id, two, part.args[2] if len(part.args) > 2 else None)
                if len(part.args) > 2:
                    said = (*said, Name(_text(part.args[2], "a day")[0], part.args[2].at))
        except Unsupported as why:
            raise Lacking(str(why), at) from None
        other = next(x for x in f.sides if x != id)
        made = self.future.wins_fixture(f.id, id if wins else other)
        told = Call(part.name, said, part.at)
        self.known[str(told)] = self._won(f, id if wins else other)
        own = Call(part.name, (Name(id), *said[1:]))
        self._read(own, [f], left)
        return told, "event", made

    def _between_them(self, one: str, two: str, day):
        """The next game of the table between two teams, or theirs on a day, and how many they
        have left."""
        left = [f for f in self.future.season.remaining if {one, two} == set(f.sides)]
        if not left:
            raise Unsupported(f"{one} and {two} have no game of the table left between them")
        if day is None:
            for f in left:
                if f.starts is None or f.status == "unresolved":
                    raise Unsupported(f"{f.id} between {one} and {two} has no time or result on "
                                      "record, so which of theirs is next is not known. Name the "
                                      "game")  # fmt: skip
            return left[0], len(left)
        text, at = _text(day, "a day")
        zone = ZoneInfo(self.rules.zone)
        try:
            wanted = date.fromisoformat(text)
        except ValueError:
            raise Mistake(f"{text!r} is not a day: write one as 2026-11-12", at) from None
        found = [f for f in left if f.starts and f.starts.astimezone(zone).date() == wanted]
        if len(found) != 1:
            many = "no game" if not found else f"{len(found)} games"
            raise Mistake(f"{one} and {two} have {many} still to come on {text}", at)
        return found[0], len(left)

    def _count(self, part):
        """How many of some things happen. The order they are given in makes no difference. One
        thing said in two ways, as a game by its name and as a team's next, is still one."""
        if len(part.args) < 2:
            raise Mistake("count takes two things that happen or not, or more", part.at)
        found = []
        for arg in part.args:
            inner, kind, event = self.settle(arg)
            _want(kind, "event", "count", arg)
            found.append((str(inner), inner, event))
        found.sort(key=lambda x: x[0])
        same: dict[tuple, str] = {}
        for text, inner, _ in found:
            was = same.setdefault(self._thing(inner), text)
            if was is not text:
                # Of every team in turn, it may be one thing for some and two for the rest.
                raise (Mistake if self.each is None else Lacking)(
                    f"count takes each thing once, and {text} is here twice" if was == text else
                    f"count takes each thing once, and {was} and {text} are the same thing",
                    part.at)  # fmt: skip
        self.counted += [(text, event) for text, _, event in found]
        made = self.future.count(*(event for *_, event in found))
        return Call("count", tuple(inner for _, inner, _ in found), part.at), "number", made

    def _thing(self, part) -> tuple:
        """What a settled part is of, the same for every way of saying it that is known here: a
        game by its name, a team's next or its next against another; a team losing it or the other
        winning; over 2 or at least 3; and things joined in any order."""
        if isinstance(part, Number):
            return "number", part.value
        if isinstance(part, Call):
            if part.name == "count":
                return "count", tuple(sorted((self._thing(x) for x in part.args), key=repr))
            own = replace(part, args=tuple(
                Name(self.each) if isinstance(a, Name) and a.text == "team" and self.each else a
                for a in part.args))  # fmt: skip
            return self.known.get(str(part)) or self._defined(own)
        if isinstance(part, Not):
            return _not(self._thing(part.of))
        if isinstance(part, Between):
            return _all_of(
                "and",
                [
                    _more(self._thing(part.of), part.low.value, False),
                    _not(_more(self._thing(part.of), part.high.value, True)),
                ],
            )
        one, two = self._thing(part.left), self._thing(part.right)
        if part.op in ("and", "or"):
            return _all_of(part.op, [one, two])
        if part.op not in FLIP:
            return part.op, *(sorted((one, two), key=repr) if part.op in "+*" else (one, two))
        if two[0] != "number":
            if part.op in ("=", "!="):
                told = "=", *sorted((one, two), key=repr)
                return told if part.op == "=" else _not(told)
            if part.op in ("<", "<="):
                return {"<": ">", "<=": ">="}[part.op], two, one
            return part.op, one, two
        n = two[1]
        if part.op in (">", ">="):
            return _more(one, n, part.op == ">")
        if part.op in ("<", "<="):
            return _not(_more(one, n, part.op == "<="))
        told = _all_of("and", [_more(one, n, False), _not(_more(one, n, True))])
        return told if part.op == "=" else _not(told)

    def _defined(self, part: Call) -> tuple:
        """One thing asked of a team, by what it is defined as where that is another."""
        if part.name == "playoffs":
            part = Call("reaches", (*part.args, Name(self.future.bracket.field)))
        if part.name == "champion" and self.rules.bracket is None:
            part = Call("finishes", (*part.args, Name("champion")))
        if part.name == "meets":
            part = replace(part, args=(*sorted(part.args[:2], key=str), *part.args[2:]))
        return "call", str(part)

    def _round(self, text, at) -> str:
        rounds = self.future.bracket.rounds
        if text not in rounds:
            raise _near(text, rounds, "round", at)
        return text


def _one_game(thing: tuple | None) -> tuple | None:
    """The game, some of its sides and whether one of them wins it, where something is how one
    game ends and no more: a side wins it, or does not, or neither does."""
    if not thing:
        return None
    if thing[0] == "wins":
        return thing[1], frozenset({thing[2]}), True
    if thing[0] == "not":
        found = _one_game(thing[1])
        return found and (found[0], found[1], not found[2])
    if thing[0] in ("and", "or"):
        # Either side wins it, or neither does. That both win it is nothing that can be.
        parts, any_of = [_one_game(x) for x in thing[1]], thing[0] == "or"
        if all(p and p[2] is any_of for p in parts) and len({p[0] for p in parts}) == 1:
            return parts[0][0], frozenset().union(*(p[1] for p in parts)), any_of
    return None


def _not(thing: tuple) -> tuple:
    return thing[1] if thing[0] == "not" else ("not", thing)


def _all_of(op: str, things: list[tuple]) -> tuple:
    """Things joined by one word, each once and in no order."""
    held = {y for x in things for y in (x[1] if x[0] == op else (x,)) if y != SURE or op == "or"}
    return next(iter(held)) if len(held) == 1 else (op, frozenset(held)) if held else SURE


def _played(f, game: tuple | None) -> float | None:
    """The chance that one game of the table ends some way (see ``_one_game``), as every one of
    a future's seasons is played with it. Where strengths are drawn for each season, it is the
    chance over all of them, if the provider's law is that. None where no one chance says it."""
    if game is None:
        return None
    id, sides, yes = game
    plan = f.plan
    if (id not in f._place or f.conditions or f.season.changes
            or plan.pace and id not in plan.live):  # fmt: skip
        return None
    try:
        law = plan.ends(id)
    except Unsupported:
        return None
    game = f.season.fixture(id)
    if not sides <= set(game.sides):
        return None
    ways = [1 if t == game.home else -1 for t in sorted(sides)]
    p = float(fsum(float(law.chance[law.winner == way].sum()) for way in ways))
    return p if yes else 1 - p


SURE = ("sure",)


def _more(thing: tuple, n: float, past: bool) -> tuple:
    """At least a number, or past it. What is counted is whole, so past 2 is at least 3. Of one
    game, at least one win of it is winning it."""
    if thing[0] not in ("over", "call", "count"):
        return (">" if past else ">="), thing, ("number", n)
    n = floor(n) + 1 if past else ceil(n)
    if thing[0] == "over" and thing[4] is not None:
        return SURE if n <= 0 else thing[4] if n == 1 else _not(SURE)
    return ">=", thing, ("number", float(n))


_OPS = {
    "=": lambda a, b: a == b, "!=": lambda a, b: a != b, "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
}  # fmt: skip


def _text(part, what: str) -> tuple[str, int]:
    """A name where one belongs. A number can be one, since some sources number everything."""
    if isinstance(part, Name):
        return part.text, part.at
    if isinstance(part, Number) and part.value >= 0:
        return str(part), part.at
    raise Mistake(f"{what} belongs here", getattr(part, "at", 0))


def _want(kind: str, wanted: str, word: str, part) -> None:
    if kind == wanted or (wanted == "number" and kind == "constant"):
        return
    said = {"event": "something that happens or not", "number": "a number",
            "constant": "a number", "flag": "something that happens or not",
            "label": "a name"}  # fmt: skip
    raise Mistake(f"{word!r} needs {said[wanted]}, and this is {said[kind]}", _start(part))


def _start(part) -> int:
    for name in ("left", "of"):
        if hasattr(part, name):
            return min(part.at, _start(getattr(part, name)))
    return part.at


def _bounds(part) -> tuple[float, float]:
    for bound in (part.low, part.high):
        if not isinstance(bound, Number):
            raise Mistake("'between' takes two numbers", _start(bound))
    if part.low.value > part.high.value:
        raise Mistake("'between' takes the lower number first", part.low.at)
    return part.low.value, part.high.value


class _Past:
    """The same for a question about past games. It becomes a definition that ``Query.of`` reads."""

    def __init__(self, world: World):
        if world.history is None:
            raise Unsupported(world.only or "no past games are given to ask about")
        self.sport = world.history.sport

    def field(self, part):
        """A field with its definition, or None where the part is no field."""
        if isinstance(part, Name) and part.text in FIELDS:
            made = FIELDS[part.text]
            if not isinstance(made, Field):
                raise Mistake(f'say when: {part.text}("4Q 02:00")', part.at)
            return part, made.kind, {"field": part.text}
        if isinstance(part, Call) and part.name == "cut":
            if len(part.args) < 2 or not all(isinstance(a, Number) for a in part.args[1:]):
                raise Mistake("cut takes a number of each game and where to cut it", part.at)
            held = self.field(part.args[0])
            edges = [a.value for a in part.args[1:]]
            if held is None or held[1] != "number":
                raise Mistake("only a number is cut into bands", part.at)
            if edges != sorted(set(edges)):
                raise Mistake("give the cuts in increasing order", part.args[1].at)
            return (Call("cut", (held[0], *part.args[1:]), part.at), "label",
                    {"field": "cut", "of": held[2], "edges": edges})  # fmt: skip
        if isinstance(part, Call):
            if part.name not in FIELDS:
                raise _near(part.name, [*FIELDS, "cut"], "figure of a past game", part.at)
            made = FIELDS[part.name]
            if isinstance(made, Field) or len(part.args) != 1:
                raise Mistake(f"{part.name} takes {'nothing' if isinstance(made, Field) else 'one moment'}",
                              part.at)  # fmt: skip
            moment, at = _text(part.args[0], "a moment")
            try:
                held = made(moment)
                label = held.define(self.sport)["moment"]
                held.bind(self.sport)
            except ValueError as why:
                raise Mistake(str(why), at) from None
            return (Call(part.name, (Name(label, at),), part.at), held.kind,
                    {"field": part.name, "moment": label})  # fmt: skip
        return None

    def settle(self, part):
        """A condition on games, with its definition."""
        if isinstance(part, Not):
            inner, told = self.settle(part.of)
            return Not(inner, part.at), {"not": told}
        if isinstance(part, Between):
            held = self._field(part.of)
            _want(held[1], "number", "between", part.of)
            low, high = _bounds(part)
            return Between(held[0], Number(low), Number(high), part.at), {
                **held[2], "op": "between", "value": [low, high],
            }  # fmt: skip
        if isinstance(part, Joined) and part.op in ("and", "or"):
            one, two = self.settle(part.left), self.settle(part.right)
            word = "all" if part.op == "and" else "any"
            return Joined(part.op, one[0], two[0], part.at), {word: [one[1], two[1]]}
        if isinstance(part, Joined) and part.op in FLIP:
            return self._compared(part)
        if isinstance(part, Joined):
            raise Mistake("figures of past games are compared here, and not added up", part.at)
        held = self._field(part)
        _want(held[1], "flag", "a condition", part)
        return held[0], {**held[2], "op": "==", "value": True}

    def _field(self, part):
        held = self.field(part)
        if held is None:
            if isinstance(part, Name):
                raise _near(part.text, FIELDS, "figure of a past game", part.at)
            raise Mistake("a figure of a past game belongs here", _start(part))
        return held

    def _compared(self, part):
        left, right, op = part.left, part.right, part.op
        if isinstance(left, Number):
            left, right, op = right, left, FLIP[op]
        name, kind, told = self._field(left)
        if kind == "number":
            if not isinstance(right, Number):
                raise Mistake("compare this with a number", _start(right))
            value = right.value
        elif kind == "label":
            if op not in ("=", "!="):
                raise Mistake("a name is the same or not. Use = or !=", part.at)
            value, at = _text(right, "a name")
            right = Name(value, at)
        else:
            raise Mistake("this happens or not. Say it alone, or with 'not'", part.at)
        return Joined(op, name, right, part.at), {
            **told, "op": "==" if op == "=" else op, "value": value,
        }  # fmt: skip


# Answering.


@dataclass(frozen=True)
class Answer:
    """What came of a question: one row, or one for each team, group or player."""

    question: Question
    """As it was settled: with the IDs of what it names, in one way of writing."""
    kind: str
    """``simulated`` for a season to come, ``description`` for what is over."""
    rows: tuple[Mapping, ...]
    basis: Mapping
    """What it rests on: the simulation, the past games or the book, by ID."""
    notes: tuple[str, ...] = ()
    reasoning: tuple[str, ...] = ("description",)
    """How it was come by, each of: ``probability`` or ``average``; ``joint``, several things
    asked of the same seasons; ``conditional``, on something given; and ``intervention``, with
    something put in and the rest played again."""
    status: str = SUPPORTED
    why: str | None = None
    """Why it is not supported outright, where it is not."""
    detail: Mapping = field(default_factory=dict)
    """For ``path``, how far the results found take the chance."""
    said: str | None = None
    """The sentence it was read from, where it was one."""
    shown: str = ""
    """The question with teams by name, where a source knows them by bare numbers."""

    @property
    def value(self):
        """The figure, where there is one."""
        if len(self.rows) != 1 or "value" not in self.rows[0]:
            raise ValueError(f"this answer has {len(self.rows)} rows. Read them")
        return self.rows[0]["value"]

    def to_dict(self) -> dict:
        body = {
            "question": str(self.question),
            "question_id": self.question.id,
            "shown": self.shown or str(self.question),
            "asked": self.question.to_dict(),
            "kind": self.kind,
            "reasoning": list(self.reasoning),
            "status": self.status,
            "why": self.why,
            "rows": [dict(r) for r in self.rows],
            "detail": dict(self.detail),
            "basis": dict(self.basis),
            "notes": list(self.notes),
        }
        if self.said is not None:
            body["said"] = self.said
        return {"id": digest(canonical(body)), **body}

    def __str__(self):
        lines = [self.shown or str(self.question)]
        for row in self.rows:
            head = row.get("label", "")
            lines.append(f"  {head + '  ' if head else ''}{_line(self.question.ask, row)}")
            if len(self.rows) == 1:
                lines += [f"    {x}" for x in _beside(row)]
        return "\n".join([*lines, *(f"  {note}" for note in self.notes)])


def _beside(row: Mapping) -> list[str]:
    """What stands beside one figure: what it rests on, and what it is without what was given or
    asked together."""
    found, support = [], row.get("support") or {}
    told = lambda x: f"(error {x['error']:.4f})" + ("" if x["clear"] else ", not clear")  # noqa: E731
    for read in row.get("reads", ()):
        games = ", ".join(f"{g['label']} ({g['game']}{', under way' if g['under_way'] else ''})"
                          for g in read["games"])  # fmt: skip
        found.append(f"{read['says']}: {games or 'no game, as none is left'}")
    for count in row.get("counts", ()):
        left = "1 game" if count["left"] == 1 else f"{count['left']} games"
        found.append(f"{count['says']} is over the whole table: {count['so_far']} so far"
                     + (f", {abs(given)} {'taken away' if given < 0 else 'given'} among them"
                        if (given := count.get("given")) else "")
                     + f", and {left} left")  # fmt: skip
    if given := support.get("given"):
        found.append(f"{given['says']} in {given['seasons']:,} of {support['seasons']:,} seasons"
                     if given["seasons"] is not None else
                     f"{given['says']}: {given['chance']:.4f} of all there is")  # fmt: skip
    if without := row.get("without"):
        found.append(f"without it {without['value']:.4f}, so it moves {without['by']:+.4f} "
                     f"{told(without)}")  # fmt: skip
    if joint := row.get("joint"):
        found += [f"{p['says']} alone {p['chance']:.4f}" for p in joint["parts"]]
        found.append(f"were they unrelated {joint['apart']:.4f}, so together {joint['by']:+.4f} "
                     f"{told(joint)}")  # fmt: skip
    if support.get("word") in ("thin", "none"):
        found.append(f"thin: {support['why']}")
    return found


def _line(ask: str, row: Mapping) -> str:
    if row.get("why"):
        return f"no answer: {row['why']}"
    if ask == "stakes":
        way = lambda w: f"{w['name']} win" if w["winner"] else "drawn"  # noqa: E731
        ways = ", ".join(f"{w['then']:.4f} if {way(w)}" if w["then"] is not None
                         else f"no season has {way(w)}" for w in row["ways"])  # fmt: skip
        return f"moves it {row['value']:.4f}: {ways}" + ("" if row["clear"] else ", not clear")
    if ask == "path":
        won = f"{row['name']} win" if row["result"] else "drawn"
        return f"{won}, as {row['chance']:.4f} of those seasons have it"
    if "levels" in row:
        return ", ".join(f"{100 * float(q):g}%: {v:g}" for q, v in row["levels"])
    if "chances" in row:
        return ", ".join(f"{v:g}: {p:.4f}" for v, p in row["chances"])
    digits = 4 if ask in ("chance", "past share") else 3
    text = f"{row['value']:.{digits}f}"
    if row.get("low") is not None:
        text += f"  (95% {row['low']:.{digits}f} to {row['high']:.{digits}f})"
    if row.get("n") is not None:
        text += f"  n={row['n']:,}"
    if "change" in row:
        text += f"  was {row['now']:.{digits}f}, change {row['change']:+.{digits}f}"
        text += f" (error {row['change_error']:.{digits}f})" + (
            "" if row["clear"] else ", not clear"
        )
    return text


def ask(world: World, question: str | Mapping | Question) -> Answer:
    """One question answered, from its words, its data or one already read."""
    if isinstance(question, str):
        try:
            asked, said = _understood(world, question)
        except Mistake as why:
            raise why.within(question) from None
        text = question if said is None else str(asked)
        try:
            return replace(_ask(world, asked), said=said)
        except Mistake as why:
            raise why.within(text) from None
        except RecursionError:
            raise Mistake("this question is too involved") from None
    asked = question if isinstance(question, Question) else Question.from_dict(question)
    text = str(asked)
    return ask(world, text)  # Read from its own words, so that a mistake has its place.


def early(text: str) -> Question | None:
    """A text read before there is a season to find its teams in, to know what it needs. None
    where it may be a sentence, which ``ask`` reads once there is one."""
    try:
        return read(text)
    except Mistake as why:
        if not text.strip() or len(text) > LONGEST or _OWN.match(text):
            raise why.within(text) from None
        from .phrases import past

        held = past(text)
        return None if held is None else read(held)


def _understood(world: World, text: str) -> tuple[Question, str | None]:
    """A text as a question: in the language or, where it is none, as a sentence, which is then
    given back with it."""
    try:
        return read(text), None
    except Mistake as why:
        first = why
    if len(text) > LONGEST or not text.strip():
        raise first
    from . import phrases

    if held := phrases.past(text):
        return read(held), text
    if world.future is None:
        raise first
    try:
        return read(phrases.read(world.future.competition, text)), text
    except phrases.Unknown:
        if _OWN.match(text):
            raise first from None
        raise Mistake(f"{first.why}. Or say it in words, as in: "
                      f"{phrases.examples(world.future.competition)[1][0]}",
                      first.at) from None  # fmt: skip
    except Mistake:
        # A text in the language's own words is told what is wrong with it as that.
        if _OWN.match(text):
            raise first from None
        raise


_OWN = re.compile(r"\s*(?:chance|average|spread|distribution|stakes|rate|past\s+(?:share|average)) "
                  r"?of\b|\s*path\s+to\b")  # fmt: skip


def _ask(world: World, asked: Question) -> Answer:
    if asked.ask.startswith("past"):
        return _past(world, asked)
    return _rate(world, asked) if asked.ask == "rate" else _season(world, asked)


def _scenario(world: World, reader: _Season, changes) -> tuple[tuple, Scenario]:
    """What follows ``if``, as one scenario."""
    season = world.future.season
    said, parts = [], []

    def game(part):
        text, at = _text(part, "a game")
        if text not in season._by_id:
            raise _near(text, [f.id for f in season.remaining], "game", at)
        return Name(text, at)

    for change in changes:
        if isinstance(change, Joined):
            id, way = game(change.left), change.right
            score = re.fullmatch(r"(\d{1,4})-(\d{1,4})", way.text)
            if score:
                told = {"home": int(score[1]), "away": int(score[2])}
            elif way.text == "draw":
                told = {"winner": None}
            else:
                way, team = reader.team(way)
                if team not in season.fixture(id.text).sides:
                    raise Mistake(f"{team} does not play in {id.text}", way.at)
                told = {"winner": team}
            said.append(Joined("=", id, way, change.at))
            parts.append(Scenario(force={id.text: told}))
            continue
        name, args = change.name, change.args
        sizes = {"out": (2, 3), "move": (2,), "cancel": (1,), "withdraw": (1,), "scenario": (1,)}
        if name not in sizes:
            raise _near(name, CHANGES, "change", change.at)
        if len(args) not in sizes[name]:
            raise Mistake(f"write it as {CHANGES[name]}", change.at)
        if name == "out":
            player, at = _text(args[0], "a player")
            team, id = reader.team(args[1])
            games = None
            if len(args) == 3:
                if not isinstance(args[2], Number) or args[2].value != int(args[2].value) or (
                    args[2].value < 1
                ):  # fmt: skip
                    raise Mistake("for how many games: a whole number above zero", args[2].at)
                games = int(args[2].value)
            parts.append(Scenario(out={player: {"team": id, "games": games}}))
            args = (Name(player, at), team, *args[2:])
        elif name == "move":
            id, (when, at) = game(args[0]), _text(args[1], "a time")
            try:
                parts.append(Scenario(move={id.text: when}))
            except ValueError as why:
                raise Mistake(str(why), at) from None
            args = (id, Name(parts[-1].move[id.text], at))
        elif name == "cancel":
            id = game(args[0])
            parts.append(Scenario(cancel=(id.text,)))
            args = (id,)
        elif name == "withdraw":
            team, id = reader.team(args[0])
            parts.append(Scenario(withdrawn=(id,)))
            args = (team,)
        else:
            text, at = _text(args[0], "a scenario's name")
            if world.workspace is None:
                raise Mistake("no workspace is given to look scenarios up in", change.at)
            if text not in world.workspace.names:
                raise _near(text, world.workspace.names, "scenario", at)
            parts.append(world.workspace.scenario(text))
            args = (Name(text, at),)
        said.append(Call(name, args, change.at))
    whole = parts[0].combined(*parts[1:])
    return tuple(said), whole


def _together(things: list[tuple[str, object]], future) -> list[str]:
    """A word on any two things that are told apart here, and yet happen in the very same
    seasons: they may be one thing said in two ways, which a reader should know."""
    held, found = {}, []
    for text, event in things:
        inside = event.holds(future.columns)[future._share > 0]
        if inside.all() or not inside.any():
            continue
        was = held.setdefault(inside.tobytes(), text)
        if was != text:
            found.append(f"{was} and {text} happen in the very same simulated seasons. They are "
                         "taken as two things, and may be one")  # fmt: skip
    return found


def event(world: World, text: str) -> tuple[str, object]:
    """Something that happens or not in a season to come, from its words, in its settled form and
    as the engine's own event: ``event(world, "playoffs(DEN)")``. Nothing else may come with it."""
    try:
        asked = read(f"chance of {text}")
    except Mistake as why:
        # The words given start after "chance of ", and their places with them.
        raise Mistake(why.why, max(why.at - 10, 0), text) from None
    if asked.given is not None or asked.changes or asked.each or asked.top:
        raise Mistake("say only what happens: no given, if, for each or top", 0, text)
    try:
        of, kind, made = _Season(world).settle(asked.of)
        _want(kind, "event", "what it would take", asked.of)
    except Mistake as why:
        raise Mistake(why.why, max(why.at - 10, 0), text) from None
    return str(of), made


PUT = ("what follows 'if' is put in and the season played again from the same draws; everything "
       "else is played as before")  # fmt: skip
HOW = {"chance": "probability", "average": "average", "spread": "distribution",
       "distribution": "distribution", "stakes": "conditional", "path": "intervention"}  # fmt: skip


def _reasoning(asked: Question) -> tuple[str, ...]:
    """The kinds of reasoning one question takes, the plainest first."""
    found = [HOW[asked.ask]]
    if isinstance(asked.of, Joined) and asked.of.op in ("and", "or"):
        found.append("joint")
    if asked.given is not None:
        found.append("conditional")
    if asked.changes:
        found.append("intervention")
    return tuple(dict.fromkeys(found))


def _season(world: World, asked: Question) -> Answer:
    wanted = "event" if asked.ask in ("chance", "stakes", "path") else "number"
    base = _Season(world)
    said, scenario = _scenario(world, base, asked.changes) if asked.changes else ((), None)
    before = world.future
    after = world.changed(scenario) if scenario else before
    teams = base.rules.ids if asked.each else (None,)
    rows, settled, given, notes, detail, lacks = [], None, None, [], {}, None
    for team in teams:
        reader = _Season(world, team)
        row = {} if team is None else {"team": team, "label": base.rules.team(team).name}
        try:
            of, kind, what = reader.settle(asked.of)
            if kind == "constant":
                raise Mistake("this does not depend on the season", _start(asked.of))
            _want(kind, wanted, f"{asked.ask} of", asked.of)
            condition = None
            if asked.given is not None:
                given, kind, condition = reader.settle(asked.given)
                _want(kind, "event", "given", asked.given)
        except Lacking as why:
            # One team has no such game. That is no mistake where others have.
            if team is None:
                raise
            lacks = lacks or why
            rows.append(row | {"value": None, "why": why.why})
            continue
        settled = of
        parts = [(str(_shown(x, base.rules)), reader.settle(x)[2]) for x in _parts(of)]
        says = given and str(_shown(given, base.rules))
        try:
            case = _Case(what, condition, says, parts, before, after)
            case.game = _one_game(reader._thing(of))
            if asked.ask == "stakes":
                rows, more = _stakes(case, base.rules, asked.top or TOP)
                notes += more
            elif asked.ask == "path":
                rows, detail, more = _path(case, base.rules, asked.levels[0])
                notes += more
            else:
                row |= _told(asked, case)
        except Unsupported as why:
            if team is None:
                raise
            row |= {"value": None, "why": str(why)}
        read_ = {k: list(v.values()) for k, v in (("reads", reader.reads),
                                                  ("counts", reader.counts)) if v}  # fmt: skip
        notes += [x for x in _together([*reader.counted, *parts], before) if x not in notes]
        if asked.ask in ("stakes", "path"):
            detail = detail | read_
            continue
        rows.append(row | read_)
    if settled is None:
        raise lacks
    if asked.top and asked.each:
        # Those with an answer first, the largest of them leading.
        rows.sort(key=lambda r: (r["value"] is None, -(r["value"] or 0), r["team"]))
        rows = rows[: asked.top]
    if asked.each and asked.changes:
        notes.append(
            "The more teams are looked through, the likelier one change stands out by luck."
        )
    if any(r.get("unresolved") for r in rows):
        notes.append("Some seasons leave this open because a tie stands. They are not counted.")
    held = after.provenance()
    basis = {k: held[k] for k in ("simulation_id", "snapshot_id", "provider_id", "seed", "draws",
                                  "exact", "assumptions")}  # fmt: skip
    if held["conditions"]:
        # Learned before anything was asked. What the question itself gives is in its words.
        basis["conditions"] = held["conditions"]
    if scenario:
        basis |= {"before_id": before.id, "scenario_id": scenario.id}
    told = replace(asked, of=settled, given=given, changes=said)
    put = [PUT] if scenario else []
    if asked.ask == "path":
        put.append("the results found are put in, not foretold")
    return Answer(told, "simulated", tuple(rows), basis, tuple(notes), _reasoning(told),
                  CONDITIONAL if put else SUPPORTED, "; ".join(put) or None, detail,
                  shown=str(_shown(told, base.rules)))  # fmt: skip


def against(before: World, after: World, question: str | Mapping | Question,
            names: Mapping[str, str] | None = None) -> dict:  # fmt: skip
    """One chance or average asked of two seasons to come, an earlier one and a later, each read
    by its own. The difference is told season by season where both drew the same random numbers.
    Where the question means other games at each time, such as a team's next three, the two are
    given and no difference is. ``names`` has the earlier name of each game renamed since.

    Asked for the top few teams, it is of those that lead at the later time, as ``ask`` has them
    then, and of the same ones at the earlier: ``ranked`` says so."""
    if isinstance(question, str):
        try:
            asked, said = _understood(after, question)
        except Mistake as why:
            raise why.within(question) from None
    else:
        asked = question if isinstance(question, Question) else Question.from_dict(question)
        said = None
    if asked.ask not in ("chance", "average"):
        raise Unsupported(f"{asked.ask!r} is not asked of two times: a chance or an average is")
    if asked.changes:
        raise Unsupported("'if' is not asked of two times: what it puts in is no part of what "
                          "moved between them. Ask it of one")  # fmt: skip
    rules = after.future.competition
    rows = []
    for team in rules.ids if asked.each else (None,):
        row = {} if team is None else {"team": team, "label": rules.team(team).name}
        found, wrong = [], []
        for world in (before, after):
            reader = _Season(world, team)
            try:
                of, kind, what = reader.settle(asked.of)
                if kind == "constant":
                    raise Mistake("this does not depend on the season", _start(asked.of))
                _want(kind, "event" if asked.ask == "chance" else "number", f"{asked.ask} of",
                      asked.of)  # fmt: skip
                future = world.future
                if asked.given is not None:
                    _, kind, condition = reader.settle(asked.given)
                    _want(kind, "event", "given", asked.given)
                    future = future.given(condition)
                told = future.estimate(what) if asked.ask == "chance" else future.mean(what)
                value = told.probability if asked.ask == "chance" else told.value
                error, direct = told.standard_error, None
                if asked.ask == "chance" and asked.given is None:
                    # One game by itself has one chance, here as wherever it is asked of.
                    direct = _played(future, _one_game(reader._thing(of)))
                if direct is not None:
                    value, error = direct, 0.0
                found.append((value, error, future, what, reader, None, direct is not None))
            except (Mistake, Unsupported) as why:
                # A game over by the later time is none still to come there. One wrong at both is.
                if isinstance(why, Mistake) and not isinstance(why, Lacking):
                    wrong.append(why)
                text = why.why if isinstance(why, Mistake) else str(why)
                found.append((None, None, None, None, None, text, False))
        if len(wrong) == 2:
            raise wrong[0].within(question) if isinstance(question, str) else wrong[0]
        (was, error1, one, then, by1, why1, sure1), (now, error2, two, here, by2, why2, sure2) = (
            found
        )
        read1, read2 = (x.reads if x else {} for x in (by1, by2))
        row |= {"was": was, "was_error": error1, "now": now, "now_error": error2, "by": None,
                "error": None, "clear": None, "reads": [list(read1.values()), list(read2.values())],
                "counts": [list(x.counts.values()) if x else [] for x in (by1, by2)],
                "why": "; ".join(f"{when}: {w}" for when, w in (("then", why1), ("now", why2))
                                 if w) or None}  # fmt: skip
        if row["why"] is None:
            games = [[[(names or {}).get(g["game"], g["game"]) for g in r["games"]]
                      for r in read.values()] for read in (read1, read2)]  # fmt: skip
            if games[0] != games[1]:
                row["why"] = "it is of other games at each time, so there is no move to tell"
            else:
                pair = SeasonComparison(one, two)
                tell = pair.probability if asked.ask == "chance" else pair.mean
                x = tell(here, then)
                row |= {"by": x.delta, "error": x.standard_error,
                        "clear": _clear(x.delta, x.standard_error)}  # fmt: skip
                if sure1 and sure2:  # Two chances that are known, and so is how far apart.
                    row |= {"by": now - was, "error": 0.0, "clear": _clear(now - was, 0.0)}
        rows.append(row)
    if all(r["was"] is None and r["now"] is None for r in rows):
        raise Unsupported(rows[0]["why"])
    if asked.top:
        # As ``ask`` has them at the later time, and the same teams at the earlier.
        rows.sort(key=lambda r: (r["now"] is None, -(r["now"] or 0), r["team"]))
        rows = rows[: asked.top]
    return {"question": str(asked), "shown": str(_shown(asked, rules)), "said": said,
            "ask": asked.ask, "rows": rows,
            "ranked": asked.top and {"top": asked.top, "by": "now", "of": len(rules.ids)}}  # fmt: skip


def _parts(of) -> list:
    """The things a joint question asks together: those its outermost and, or or, is between."""
    if not isinstance(of, Joined) or of.op not in ("and", "or"):
        return []

    def flat(x):
        one = isinstance(x, Joined) and x.op == of.op
        return [*flat(x.left), *flat(x.right)] if one else [x]

    return flat(of)


class _Case:
    """One thing asked, of the season as it is and as it was changed, with what is given."""

    def __init__(self, what, condition, given: str | None, parts, before, after):
        self.what, self.condition, self.given, self.parts = what, condition, given, parts
        for part in (what, condition) if condition is not None else (what,):
            for key in part.needs:
                if (key[0] == "fixture" and key[1] not in after._place
                        and key[1] not in after._knocked):  # fmt: skip
                    raise Unsupported(f"{key[1]} is not played once the changes are made")
        self.changed = after is not before
        self.whole, self.after, self.before = after, after, before
        self.game: tuple | None = None
        """The one game the answer is of, who wins it, and whether that is what is asked."""
        if condition is not None:
            self.after = after.given(condition)
            self.before = before.given(condition) if self.changed else self.after

    def support(self) -> dict:
        """How many of the simulated seasons the answer rests on, and whether they are enough to
        read it by; and how many of them have what was given."""
        f, what = self.after, self.what
        if isinstance(what, Event):
            held = standing(f, what)
            found = {"word": held["word"], "why": held["why"], "seasons": self.whole.draws,
                     "answered": held["draws"], "with": held["seasons"]}  # fmt: skip
        else:
            n = None if f.exact else int(((f._share > 0) & ~f._unknown(what.needs)).sum())
            few = n is not None and n < SEEN
            why = (f"only {n} seasons answer it, fewer than {SEEN}" if few else
                   "every way the season can go was followed" if n is None else
                   "its error is that of sampling, as given")  # fmt: skip
            found = {"word": THIN if few else ENOUGH, "why": why, "seasons": self.whole.draws,
                     "answered": n, "with": None}  # fmt: skip
        if self.condition is not None:
            told = self.whole.estimate(self.condition)
            found["given"] = {"says": self.given, "chance": told.probability,
                              "error": told.standard_error, "seasons": told.successes,
                              "unresolved": told.unresolved}  # fmt: skip
        return found

    def direct(self) -> float | None:
        """The chance a side wins one game of the table, as every season is played with it.

        Where one winner is asked of and nothing is given, put in or learned, the seasons only
        count out a chance that is known beforehand, and that one is told: the same wherever the
        game is asked of, and the one a forecast of it is held to. None where no one chance says
        it: a later round, which may not be played, or strengths drawn anew for each season by a
        provider with no law over all of them.
        """
        if self.changed or self.condition is not None:
            return None
        # Also where it is said in two parts, such as that neither side wins it: it is one game.
        return _played(self.after, self.game)

    def without(self) -> dict | None:
        """The same without what was given, and how far that moves it, season by season."""
        if self.condition is None:
            return None
        pair = SeasonComparison(self.whole, self.after)
        x = pair.probability(self.what) if isinstance(self.what, Event) else pair.mean(self.what)
        return {"value": x.before, "by": x.delta, "error": x.standard_error,
                "clear": _clear(x.delta, x.standard_error)}  # fmt: skip

    def joint(self, op: str, value: float) -> dict | None:
        """Each thing asked together by itself, what they would come to were they unrelated, and
        how far from it they are, with the error of that: all from the same seasons."""
        if not self.parts:
            return None
        f = self.after
        held = [f.estimate(event) for _, event in self.parts]
        sides = [x.probability if op == "and" else 1 - x.probability for x in held]
        apart = prod(sides) if op == "and" else 1 - prod(sides)
        pull = f._pulls(self.what)
        for k, (_, event) in enumerate(self.parts):
            pull = pull - prod(sides[:k] + sides[k + 1 :]) * f._pulls(event)
        error = 0.0 if f.exact else sqrt(float((pull**2).sum()))
        return {"parts": [{"says": says, "chance": x.probability, "error": x.standard_error}
                          for (says, _), x in zip(self.parts, held, strict=True)],
                "apart": apart, "by": value - apart, "error": error,
                "clear": _clear(value - apart, error)}  # fmt: skip


def _stakes(case: _Case, rules, top: int) -> tuple[list[dict], list[str]]:
    """The games left by how far learning each result moves a chance."""
    levers = case.after.leverage(case.what, top=top)
    if not levers:
        raise Unsupported("no game is left to move it")
    support, rows = case.support(), []
    for x in levers:
        ways = [{"winner": b.winner, "name": b.winner and rules.team(b.winner).name,
                 "chance": b.chance, "then": b.then, "error": b.standard_error,
                 "seasons": b.draws} for b in x.branches]  # fmt: skip
        few = min((b.draws for b in x.branches if b.draws is not None), default=None)
        thin = few is not None and few < SEEN
        rows.append({
            "game": x.fixture, "label": _between(rules, x.home, x.away), "home": x.home,
            "away": x.away, "starts": x.starts and stamp(x.starts), "value": x.moves,
            "swing": x.swing, "error": x.error, "clear": x.clear, "ways": ways,
            "support": support | ({"word": THIN, "why": f"one way it can go comes about in only "
                                   f"{few} seasons, fewer than {SEEN}"} if thin else {}),
        })  # fmt: skip
    return rows, [
        "Each is told by how far learning its result moves the chance, on average over the ways "
        "it can go. A result is also news of who is strong, where that is uncertain: to put one "
        "in instead, ask with if.",
        "Of many games the first is partly the luckiest. One not clear may move nothing.",
    ]


def _path(case: _Case, rules, level: float) -> tuple[list[dict], dict, list[str]]:
    """Results that, put in together, bring a chance to a level: see ``takes``."""
    from .takes import takes

    body = takes(case.after, case.what, level)
    steps, after, now = body.pop("steps"), body["after"], body["now"]
    rows = [{"game": x["game"], "label": _between(rules, x["home"], x["away"]), "home": x["home"],
             "away": x["away"], "starts": x["starts"], "result": x["result"],
             "name": x["result"] and rules.team(x["result"]).name, "chance": x["chance"],
             "then": x["then"]} for x in steps]  # fmt: skip
    notes = [f"It is at {now['chance']:.4f} (error {now['error']:.4f}) now."]
    if after is not None:
        notes.append(f"Put in together and played again, they bring it to {after['chance']:.4f} "
                     f"(error {after['error']:.4f}), which "
                     f"{'reaches' if body['reached'] else 'falls short of'} {level:.0%}.")  # fmt: skip
    if body["why"]:
        notes.append(f"{body['why'][0].upper()}{body['why'][1:]}.")
    notes.append("It is one way there, not the only one, and not proved the likeliest.")
    return rows, body, notes


def _between(rules, home: str, away: str) -> str:
    return f"{rules.team(away).name} at {rules.team(home).name}"


def _told(asked: Question, case: _Case) -> dict:
    """One row: the figure, its error, what it rests on, and what it was without the changes."""
    after, before, what = case.after, case.before, case.what
    if asked.ask == "spread":
        held = after.distribution(what)
        return {"levels": [[q, float(held.quantile(q))] for q in asked.levels or LEVELS],
                "support": case.support()}  # fmt: skip
    if asked.ask == "distribution":
        held = after.distribution(what)
        return {"chances": [[float(v), float(p)] for v, p in
                            zip(held.values, held.probabilities, strict=True)],
                "support": case.support()}  # fmt: skip
    if asked.ask == "chance":
        held = after.estimate(what)
        low, high = held.interval
        row = {"value": held.probability, "error": held.standard_error, "low": low, "high": high,
               "n": held.draws, "unresolved": held.unresolved, "how": SAMPLED}  # fmt: skip
        if (p := case.direct()) is not None:
            row |= {"value": p, "error": 0.0, "low": p, "high": p, "how": DIRECT,
                    "sampled": {"value": held.probability, "error": held.standard_error}}  # fmt: skip
    else:
        held = after.mean(what)
        reach = 1.959963984540054 * held.standard_error
        row = {"value": held.value, "error": held.standard_error, "low": held.value - reach,
               "high": held.value + reach, "n": held.draws, "unresolved": held.unresolved}  # fmt: skip
    row["support"] = case.support()
    if row.get("how") == DIRECT:
        plan = after.plan
        why = ("it is the chance over all the strengths a season may draw for the two sides, and "
               "no count of the seasons" if plan.drawn and case.game[0] not in plan.live else
               "it is the chance the game is played with in every season, and no count of them")  # fmt: skip
        row["support"] |= {"word": ENOUGH, "why": why}
    if case.condition is not None:
        row["without"] = case.without()
    if case.parts:
        # The parts are counted over the seasons, and so is what they are set against.
        row["joint"] = case.joint(asked.of.op, (row.get("sampled") or row)["value"])
    if case.changed:
        pair = SeasonComparison(before, after)
        moved = pair.probability(what) if asked.ask == "chance" else pair.mean(what)
        row |= {"now": moved.before, "change": moved.delta, "change_error": moved.standard_error,
                "clear": _clear(moved.delta, moved.standard_error)}  # fmt: skip
    return row


def _past(world: World, asked: Question) -> Answer:
    reader = _Past(world)
    where = None
    if asked.where is not None:
        where, test = reader.settle(asked.where)
    by, groups = [], []
    for part in asked.by:
        name, _, told = reader._field(part)
        by.append(name)
        groups.append(told)
    if asked.ask == "past share":
        of, told = reader.settle(asked.of)
        measure = {"name": "value", "rate": told}
    else:
        of, kind, told = reader._field(asked.of)
        _want(kind, "number", "past average of", asked.of)
        measure = {"name": "value", "mean": told}
    definition = {"where": [test] if where is not None else [], "group_by": groups,
                  "describe": [measure]}  # fmt: skip
    told = Query.of(definition).run(world.history)
    rows = []
    for row in told.rows:
        f = row["value"]
        held = {"value": f.value, "low": f.low, "high": f.high, "n": f.n, "missing": f.missing,
                "games": row.games}  # fmt: skip
        if f.value is None:
            held["why"] = "no game has it"
        if by:
            named = zip(by, row.key, strict=True)
            held = {
                "key": list(row.key),
                "label": ", ".join(f"{n} = {v}" for n, v in named),
                **held,
            }
        rows.append(held)
    source = told.source
    notes = ["This describes games that are over. It forecasts nothing."]
    if source["unknown"]:
        notes.insert(0, f"{source['unknown']} games could not be judged and are left out.")
    basis = {k: source[k] for k in ("sport", "finished", "selected", "unknown")}
    return Answer(replace(asked, of=of, where=where, by=tuple(by)), "description", tuple(rows),
                  {"definition_id": told.id, **basis}, tuple(notes))  # fmt: skip


def _rate(world: World, asked: Question) -> Answer:
    book = world.book
    if book is None:
        raise Unsupported(world.only or "no players are given to ask about")
    each, team = [None], None
    if asked.each:
        team, id = _Team(book).team(asked.each[1])
        each = list(book.roster(id))
    rows = []
    for who in each:
        of, estimate = _measured(book, asked.of, who)
        row = {} if who is None else {"player": who, "label": book.name(who)}
        row |= {"value": estimate.value, "error": estimate.error, "low": estimate.low,
                "high": estimate.high, "n": estimate.n, "games": estimate.clusters.get("event"),
                "thin": estimate.thin}  # fmt: skip
        if estimate.value is None:
            row["why"] = estimate.why
        rows.append(row)
    if asked.top:
        rows.sort(key=lambda r: (r["value"] is None, -(r["value"] or 0), r["player"]))
        rows = rows[: asked.top]
    notes = [f"In {book.exposure()[2]}. This describes games that are over, not the players."]
    if asked.top:
        notes.append("Whoever comes first among several is partly the luckiest.")
    settled = replace(asked, of=of, each=asked.each and ("player", team))
    return Answer(settled, "description", tuple(rows),
                  {"season": book.season.id, "cutoff": book.to_dict()["cutoff"]}, tuple(notes))  # fmt: skip


class _Team:
    """Looks a team up by its competition alone."""

    each = None
    team = _Season.team

    def __init__(self, book):
        self.rules = book.season.competition


def _measured(book, part, each):
    """A player's rate, one less another's, or the score with a group on the floor."""
    if isinstance(part, Joined) and part.op == "-":
        one, two = part.left, part.right
        if not (isinstance(one, Call) and isinstance(two, Call) and one.name == two.name):
            raise Mistake("set the same count of two players against each other", part.at)
        if one.name == "together":
            raise Mistake("groups overlap, and are not set against each other", part.at)
        (a, first), (b, second) = _player(book, one, each), _player(book, two, each)
        if first == second:
            if each is None:
                raise Mistake("name two players", part.at)
            from ..panel import Estimate

            none = Estimate(None, 0, 0, {"event": 0}, why="this is the same player")
            return Joined("-", a, b, part.at), none
        return Joined("-", a, b, part.at), book.compare(first, second, one.name)
    if not isinstance(part, Call):
        raise Mistake("ask for a count of a player, as in pts(player)", _start(part))
    if part.name == "together":
        found = [_who(book, a, each) for a in part.args]
        ids = sorted({id for _, id in found})
        if len(ids) < 1 or len(ids) != len(found):
            raise Mistake("name each player once", part.at)
        name = Call("together", tuple(n for n, _ in found), part.at)
        teams = {book.team(w) for w in ids}
        if len(teams) > 1:
            raise Mistake("these players are not on one team", part.at)
        held = book.combinations(teams.pop(), len(ids), having=ids)
        if not held:
            from ..panel import Estimate

            return name, Estimate(None, 0, 0, {"event": 0}, why="they were never on together")
        return name, held[0].margin
    name, id = _player(book, part, each)
    per, scale, _ = book.exposure()
    return name, book.panel.where(participant=id).rate(
        part.name, per=per, scale=scale, by=("event",)
    )


def _player(book, part, each):
    if part.name not in book.counts():
        raise _near(part.name, [*book.counts(), "together"], "count", part.at)
    if len(part.args) != 1:
        raise Mistake(f"{part.name} takes one player", part.at)
    name, id = _who(book, part.args[0], each)
    return Call(part.name, (name,), part.at), id


def _who(book, part, each):
    text, at = _text(part, "a player")
    if text == "player" and each is not None:
        return Name("player", at), each
    if text in book.participants:
        return Name(text, at), text
    found = [w for w in book.participants if book.name(w) == text]
    if len(found) == 1:
        return Name(found[0], at), found[0]
    if found:
        raise Mistake(f"{len(found)} players are called {text}. Use an ID: {', '.join(found)}", at)
    if text == "player":
        raise Mistake("add 'for each player of' a team to ask this of them all", at)
    known = [x for w in book.participants for x in dict.fromkeys((w, book.name(w)))]
    raise _near(text, known, "player", at)


def demo(*, draws: int = 20_000, seed: int = 42) -> World:
    """An invented season half played, with its past games and its players. Needs no data."""
    from ..analytics import history
    from ..rules import BASKETBALL_RULES
    from . import people, synthetic

    book = people.invented(known=6)
    future = book.season.simulate(draws, seed=seed, provider=synthetic.four().provider)
    past = history(BASKETBALL_RULES, [floor.actions for floor in book.floors.values()])
    return World(future=future, history=past, book=book)


__all__ = ["Answer", "Mistake", "Question", "World", "ask", "demo", "read"]
