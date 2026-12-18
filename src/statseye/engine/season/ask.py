"""Questions in words, with a grammar: read, checked against what is known, and answered.

    from statseye.engine.season.ask import World, ask

    world = World(future=season.simulate(20_000, seed=42), history=past, book=book)
    ask(world, "chance of champion(corran)")
    ask(world, "chance of wins(corran) >= 7 and not playoffs(dunmere) given beats(corran, g1)")
    ask(world, "average of wins(team) for each team if g1 = corran, cancel(g2) top 5")
    ask(world, "past share of home_win where lead(halftime) between -5 and 5 by overtime")
    ask(world, "rate of pts(corran-1) - pts(corran-2)")

A question is read into a tree of small parts, every part is checked for
what it is, and only then is it answered, by the same code that answers
it when asked in Python. Nothing typed is ever run as code. What cannot
be asked is refused at the word where it goes wrong.

``given`` and ``if`` are two questions. ``given`` keeps the simulated
seasons in which something happens. ``if`` changes the season and plays
it again, and its answer is set beside the season as it is.
"""

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from difflib import get_close_matches

from ...core import canonical, digest
from ..future import Unsupported
from ..past import FIELDS, Field, Query
from ..query import Event, Quantity
from .change import SeasonComparison, replay
from .workspace import Scenario, _clear

FORMAT = 1
LONGEST = 2_000
"""Characters in a question."""
DEEPEST = 40
"""Parentheses inside parentheses."""
LEVELS = (0.05, 0.25, 0.5, 0.75, 0.95)

WORDS = frozenset(
    "chance average spread distribution past share rate of given if for each top at by where "
    "and or not between".split()
)


class Mistake(ValueError):
    """A question that cannot be read, or asks for what is not there. ``at`` is the place."""

    def __init__(self, why: str, at: int = 0, text: str = ""):
        self.why, self.at, self.text = why, at, text
        super().__init__(why)

    def within(self, text: str) -> "Mistake":
        return self if self.text else Mistake(self.why, self.at, text)

    def __str__(self):
        if not self.text:
            return self.why
        return f"{self.why}\n  {self.text}\n  {' ' * self.at}^"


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


def _held(part) -> str:
    """A part as it stands inside another, with parentheses wherever two could be read."""
    return f"({part})" if isinstance(part, (Joined, Between, Not)) else str(part)


@dataclass(frozen=True)
class Question:
    """One question, read. ``str`` writes it in one settled way, and that reads back as the same."""

    ask: str
    """``chance``, ``average``, ``spread``, ``distribution``, ``past share``, ``past average``
    or ``rate``."""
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
        text = f"{self.ask} of {self.of}"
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
    |(?P<sign>>=|<=|!=|==|[-+*=<>(),%]))""",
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
            ask = self.takes("chance", "average", "spread", "distribution", "rate")
            if not ask:
                raise Mistake(
                    "begin with chance, average, spread, distribution, rate, past share "
                    "or past average", start,
                )  # fmt: skip
        self.wants("of", f"after {ask!r}")
        told: dict = {"ask": ask, "of": self.either()}
        while self.held[self.n][0] != "end":
            at = self.at
            word = self.takes("at", "where", "by", "for", "given", "if", "top")
            if not word:
                raise Mistake(f"this does not belong here: {self.held[self.n][1]!r}", at)
            key = {"at": "levels", "for": "each", "if": "changes"}.get(word, word)
            if key in told:
                raise Mistake(f"{word!r} is said twice", at)
            told[key] = getattr(self, f"_{key}")()
            fits = {"levels": ("spread",), "where": ("past share", "past average"),
                    "by": ("past share", "past average"),
                    "given": SEASON, "changes": SEASON, "each": (*SEASON, "rate"),
                    "top": (*SEASON, "rate")}[key]  # fmt: skip
            if ask not in fits:
                raise Mistake(f"{word!r} is not for {ask!r}", at)
            if key == "each" and told["each"][0] != ("player" if ask == "rate" else "team"):
                raise Mistake(
                    f"{ask!r} is asked for each {'player' if ask == 'rate' else 'team'}", at
                )
        if "top" in told and ("each" not in told or ask not in ("chance", "average", "rate")):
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
    "playoffs": ("event", "it plays in the round that makes up the field"),
    "direct": ("event", "it has a place in the field by its seed alone"),
    "champion": ("event", "it wins the title"),
    "finishes": ("event", "it ends in the places called this", "places"),
    "reaches": ("event", "it plays in this round", "round"),
    "beats": ("event", "it wins this game", "game"),
    "meets": ("event", "it meets this team after the table, in any round or in one", "team"),
    "games": ("number", "games it plays in this round, those played already among them", "round"),
    "games_won": ("number", "games it wins in this round, those won already among them", "round"),
}
"""What can be asked of a team in a season to come, each with what it is and what it takes."""
MORE = {"meets": "round", "wins": "day", "losses": "day", "draws": "day", "points": "day"}
"""What some of them may also take: ``wins(corran, "2026-11-12")`` is its wins by the end of
that day, the competition's own."""
CHANGES = {
    "out": "out(player, team) or out(player, team, games)",
    "move": 'move(game, "2026-12-01T20:00:00Z")',
    "cancel": "cancel(game)",
    "withdraw": "withdraw(team)",
    "scenario": "scenario(name), one kept in a workspace",
}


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

    def __post_init__(self):
        self._made = {}

    def changed(self, scenario: Scenario):
        """The season played again with a scenario put in, made once."""
        if scenario.id not in self._made:
            self._made[scenario.id] = replay(self.future, scenario.apply(self.future.season))
        return self._made[scenario.id]

    def vocabulary(self) -> dict[str, dict[str, str]]:
        """Everything that can be named here, and what it is."""
        found: dict[str, dict[str, str]] = {}
        if self.future is not None:
            rules = self.future.competition
            found["of a season to come"] = {
                f"{k}({', '.join(('team', *v[2:]))})": v[1]
                + (f", or by the end of a day: {k}(team, day)" if MORE.get(k) == "day" else "")
                for k, v in TEAMS.items()
            }
            found["of a season to come"]["count(event, event, ...)"] = "how many of them happen"
            found["teams"] = {t.id: t.name for t in rules.teams}
            found["games to come"] = {
                f.id: f"{f.away} at {f.home}" for f in self.future.season.remaining
            }
            found["changes after 'if'"] = {"game = team": "or draw, or a score, home side first",
                                           **{v: "" for v in CHANGES.values()}}  # fmt: skip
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
        if part.name not in TEAMS:
            raise _near(part.name, TEAMS, "question", part.at)
        kind, _, *takes = TEAMS[part.name]
        more = MORE.get(part.name)
        if not 1 + len(takes) <= len(part.args) <= 1 + len(takes) + (more is not None):
            said = " and ".join(("a team", *(f"a {x}" for x in takes)))
            raise Mistake(f"{part.name} takes {said}" + (f", or that and a {more}" if more else ""),
                          part.at)  # fmt: skip
        name, id = self.team(part.args[0])
        held, rest = self.future.team(id), [_text(a, f"a {x}") for a, x in
                                            zip(part.args[1:], [*takes, more], strict=False)]  # fmt: skip
        args = [name, *(Name(t, at) for t, at in rest)]
        if more == "day" and rest:
            day, at = rest[0]
            try:
                made = getattr(held, f"{part.name}_by")(day)
            except Unsupported as why:
                raise Mistake(str(why), at) from None
            return Call(part.name, tuple(args), part.at), kind, made
        if part.name == "beats":
            game, at = rest[0]
            coming = {f.id: f for f in self.future.season.remaining if f.id in self.future._place}
            if game not in coming:
                raise _near(game, coming, "game still to come", at)
            if id not in coming[game].sides:
                raise Mistake(f"{id} does not play in {game}", at)
            made = self.future.wins_fixture(game, id)
        elif part.name == "meets":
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
        return Call(part.name, tuple(args), part.at), kind, made

    def _count(self, part):
        """How many of some things happen. The order they are given in makes no difference."""
        if len(part.args) < 2:
            raise Mistake("count takes two things that happen or not, or more", part.at)
        found = []
        for arg in part.args:
            inner, kind, event = self.settle(arg)
            _want(kind, "event", "count", arg)
            found.append((str(inner), inner, event))
        found.sort(key=lambda x: x[0])
        for one, two in zip(found, found[1:], strict=False):
            if one[0] == two[0]:
                raise Mistake(f"count takes each thing once, and {one[0]} is here twice", part.at)
        made = self.future.count(*(event for *_, event in found))
        return Call("count", tuple(inner for _, inner, _ in found), part.at), "number", made

    def _round(self, text, at) -> str:
        rounds = self.future.bracket.rounds
        if text not in rounds:
            raise _near(text, rounds, "round", at)
        return text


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
            raise Unsupported("no past games are given to ask about")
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
            "asked": self.question.to_dict(),
            "kind": self.kind,
            "rows": [dict(r) for r in self.rows],
            "basis": dict(self.basis),
            "notes": list(self.notes),
        }
        return {"id": digest(canonical(body)), **body}

    def __str__(self):
        lines = [str(self.question)]
        for row in self.rows:
            head = row.get("label", "")
            lines.append(f"  {head + '  ' if head else ''}{_line(self.question.ask, row)}")
        return "\n".join([*lines, *(f"  {note}" for note in self.notes)])


def _line(ask: str, row: Mapping) -> str:
    if row.get("why"):
        return f"no answer: {row['why']}"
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
            return _ask(world, read(question))
        except Mistake as why:
            raise why.within(question) from None
        except RecursionError:
            raise Mistake("this question is too involved") from None
    asked = question if isinstance(question, Question) else Question.from_dict(question)
    text = str(asked)
    return ask(world, text)  # Read from its own words, so that a mistake has its place.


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


def _season(world: World, asked: Question) -> Answer:
    wanted = "event" if asked.ask == "chance" else "number"
    base = _Season(world)
    said, scenario = _scenario(world, base, asked.changes) if asked.changes else ((), None)
    before = world.future
    after = world.changed(scenario) if scenario else before
    teams = base.rules.ids if asked.each else (None,)
    rows, settled, given = [], None, None
    for team in teams:
        reader = _Season(world, team)
        of, kind, what = reader.settle(asked.of)
        if kind == "constant":
            raise Mistake("this does not depend on the season", _start(asked.of))
        _want(kind, wanted, f"{asked.ask} of", asked.of)
        condition = None
        if asked.given is not None:
            given, kind, condition = reader.settle(asked.given)
            _want(kind, "event", "given", asked.given)
        settled = of
        row = {} if team is None else {"team": team, "label": base.rules.team(team).name}
        try:
            row |= _told(asked, what, condition, before, after)
        except Unsupported as why:
            if team is None:
                raise
            row |= {"value": None, "why": str(why)}
        rows.append(row)
    notes = []
    if asked.top:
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
    return Answer(replace(asked, of=settled, given=given, changes=said), "simulated",
                  tuple(rows), basis, tuple(notes))  # fmt: skip


def _told(asked: Question, what: Event | Quantity, condition, before, after) -> dict:
    """One row: the figure, its error, and what it was without the changes."""
    for part in (what, condition) if condition is not None else (what,):
        for key in part.needs:
            if key[0] == "fixture" and key[1] not in after._place:
                raise Unsupported(f"{key[1]} is not played once the changes are made")
    if condition is not None:
        one = before.given(condition) if after is not before else None
        after = after.given(condition)
        before = after if one is None else one
    if asked.ask == "spread":
        held = after.distribution(what)
        return {"levels": [[q, float(held.quantile(q))] for q in asked.levels or LEVELS]}
    if asked.ask == "distribution":
        held = after.distribution(what)
        return {"chances": [[float(v), float(p)] for v, p in
                            zip(held.values, held.probabilities, strict=True)]}  # fmt: skip
    if asked.ask == "chance":
        held = after.estimate(what)
        low, high = held.interval
        row = {"value": held.probability, "error": held.standard_error, "low": low, "high": high,
               "n": held.draws, "unresolved": held.unresolved}  # fmt: skip
    else:
        held = after.mean(what)
        reach = 1.959963984540054 * held.standard_error
        row = {"value": held.value, "error": held.standard_error, "low": held.value - reach,
               "high": held.value + reach, "n": held.draws, "unresolved": held.unresolved}  # fmt: skip
    if after is not before:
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
        raise Unsupported("no players are given to ask about")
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
