"""Questions about past games: choose games, group them and describe each group.

A ``Field`` is one value per finished game, such as the home side's lead
two minutes from the end. Comparing a field gives a ``Condition`` that
chooses games. A ``Measure`` adds a group of games up into one figure: a
rate or a mean. ``History.where``, ``group_by`` and ``describe`` put them
together, and the same question reads any sport with event rules.

    from statseye.engine.past import lead, final_margin, overtime_rate, win_rate

    past = engine.history("nba", until=timestamp)
    told = past.where(lead("4Q 02:00").between(-5, -1)).describe(
        win_rate, final_margin, overtime_rate
    )

Every figure says how many games it rests on, how many lacked the value,
and an interval. The answer carries its own definition, which rebuilds
the same question, and where its games came from.

These are descriptions of games already played. Nothing here fits a
model, issues a forecast or is scored. An interval says how far a figure
from this many games could lie from the figure of many more games like
them, were they drawn independently from one unchanging source. Games in
a league are neither, so read it as a guide to sample size.
"""

import operator
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from math import cos, exp, fsum, lgamma, pi, sqrt, tan
from numbers import Real
from statistics import NormalDist

from ..core import canonical, digest, stamp
from .analytics import History, Summary
from .sports import Sport

OPS = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
    "!=": operator.ne,
}
KINDS = ("number", "flag", "label")
LEVEL = 0.95


def _plain(value):
    """A value a definition can hold: text, a whole or real number, or a flag."""
    if isinstance(value, (str, bool)) or (isinstance(value, Real) and value == value):
        return value
    raise ValueError(f"expected text, a number or a flag, not {value!r}")


@dataclass(frozen=True, eq=False)
class Condition:
    """A test that chooses games. True, False, or None when a game lacks the value.

    Combine conditions with ``&``, ``|`` and ``~``. A game the test cannot
    judge is left out and counted, never guessed.
    """

    name: str
    bind: Callable[[Sport], Callable[[Summary], bool | None]]
    define: Callable[[Sport], dict] | None = None
    """The definition for one sport. None for a test built from your own function."""
    views: tuple = ()
    """The participants' views of the games this test reads, if any."""

    def __and__(self, other) -> "Condition":
        return _both(self, _condition(other), all, "all", " and ")

    def __or__(self, other) -> "Condition":
        return _both(self, _condition(other), any, "any", " or ")

    __rand__ = __and__
    __ror__ = __or__

    def __invert__(self) -> "Condition":
        def bind(sport):
            judge = self.bind(sport)

            def test(game):
                held = judge(game)
                return None if held is None else not held

            return test

        made = _spec(self, lambda s: {"not": s})
        return Condition(f"not ({self.name})", bind, made, self.views)

    def __bool__(self):
        raise TypeError(
            "a condition has no truth of its own. Combine conditions with & and |, "
            "and write a range as field.between(low, high)"
        )

    def __repr__(self):
        return f"Condition({self.name})"


def _spec(part, wrap):
    """A definition built from one part's, or None when the part has none."""
    if part.define is None:
        return None
    return lambda sport: wrap(part.define(sport))


def _both(first: Condition, second: Condition, rule, word, joiner) -> Condition:
    settles = rule is any  # One True settles "any". One False settles "all".

    def bind(sport):
        tests = (first.bind(sport), second.bind(sport))

        def test(game):
            held = [judge(game) for judge in tests]
            if settles in held:
                return settles
            return None if None in held else not settles

        return test

    define = None
    if first.define is not None and second.define is not None:

        def define(sport):
            parts = []
            for part in (first.define(sport), second.define(sport)):
                # Flatten a run of the same word, so (a & b) & c reads as one list.
                parts += part[word] if set(part) == {word} else [part]
            return {word: parts}

    views = (*first.views, *(v for v in second.views if v not in first.views))
    return Condition(f"({first.name}{joiner}{second.name})", bind, define, views)


@dataclass(frozen=True, eq=False)
class Field:
    """One value per finished game. None where a game does not have it.

    ``kind`` is ``number``, ``flag`` or ``label``. Compare a field to
    choose games, pass it to ``group_by``, or describe it: a number by
    its mean and a flag by its rate.
    """

    name: str
    kind: str
    bind: Callable[[Sport], Callable[[Summary], object]]
    define: Callable[[Sport], dict] | None = None
    order: Callable[[object], object] | None = None
    """Sorts this field's values in a grouped answer. Their own order by default."""
    views: tuple = ()
    """The participant's view of the games this field belongs to, if any."""

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"a field is one of {KINDS}")

    def _test(self, op, value, name=None) -> Condition:
        value = _plain(value)
        compare = OPS[op]

        def bind(sport):
            read = self.bind(sport)

            def test(game):
                found = read(game)
                return None if found is None else bool(compare(found, value))

            return test

        return Condition(
            name or f"{self.name} {op} {value!r}",
            bind,
            _spec(self, lambda s: {**s, "op": op, "value": value}),
            self.views,
        )

    def __lt__(self, value):
        return self._test("<", value)

    def __le__(self, value):
        return self._test("<=", value)

    def __gt__(self, value):
        return self._test(">", value)

    def __ge__(self, value):
        return self._test(">=", value)

    def __eq__(self, value):
        return self._test("==", value)

    def __ne__(self, value):
        return self._test("!=", value)

    def __hash__(self):
        return hash((self.name, self.kind))

    def __invert__(self) -> Condition:
        return ~_condition(self)

    def __and__(self, other) -> Condition:
        return _condition(self) & other

    def __or__(self, other) -> Condition:
        return _condition(self) | other

    def between(self, low, high) -> Condition:
        """From ``low`` to ``high``, both included."""
        low, high = _plain(low), _plain(high)
        if low > high:
            raise ValueError("between takes the lower bound first")

        def bind(sport):
            read = self.bind(sport)

            def test(game):
                found = read(game)
                return None if found is None else low <= found <= high

            return test

        return Condition(
            f"{self.name} between {low!r} and {high!r}",
            bind,
            _spec(self, lambda s: {**s, "op": "between", "value": [low, high]}),
            self.views,
        )

    def isin(self, values: Iterable) -> Condition:
        """One of the listed values."""
        allowed = sorted({_plain(v) for v in values}, key=lambda v: (str(type(v)), v))
        if not allowed:
            raise ValueError("isin needs at least one value")

        def bind(sport):
            read = self.bind(sport)

            def test(game):
                found = read(game)
                return None if found is None else found in allowed

            return test

        return Condition(
            f"{self.name} in {allowed!r}",
            bind,
            _spec(self, lambda s: {**s, "op": "in", "value": allowed}),
            self.views,
        )

    def cut(self, *edges: Real) -> "Field":
        """This number sorted into bands at the given edges, for ``group_by``.

        ``lead("halftime").cut(-10, 0, 10)`` gives ``below -10``,
        ``-10 to below 0``, ``0 to below 10`` and ``10 and above``.
        """
        if self.kind != "number":
            raise ValueError(f"{self.name} is a {self.kind}. Only a number is cut into bands")
        if not edges or list(edges) != sorted(set(edges)) or any(e != e for e in edges):
            raise ValueError("give the edges in increasing order")
        edges = tuple(_plain(e) for e in edges)
        labels = [f"below {edges[0]:g}"]
        labels += [f"{a:g} to below {b:g}" for a, b in zip(edges, edges[1:], strict=False)]
        labels.append(f"{edges[-1]:g} and above")

        def bind(sport):
            read = self.bind(sport)

            def band(game):
                found = read(game)
                return None if found is None else labels[sum(found >= e for e in edges)]

            return band

        return Field(
            f"{self.name} cut at {', '.join(f'{e:g}' for e in edges)}",
            "label",
            bind,
            _spec(self, lambda s: {"field": "cut", "of": s, "edges": list(edges)}),
            order=labels.index,
            views=self.views,
        )

    def __repr__(self):
        return f"Field({self.name})"


class View:
    """One participant's side of the games: fields that say how each game went for them.

    A question that uses such a field names the view in its definition.
    To ask a stored question again, pass an equal view to ``Query.of``.
    """

    name: str

    def field(self, name: str, moment=None) -> Field:
        raise NotImplementedError


def _condition(what) -> Condition:
    """A condition, or a flag read as the condition that it holds."""
    if isinstance(what, Condition):
        return what
    if isinstance(what, Field) and what.kind == "flag":
        return what._test("==", True, name=what.name)
    raise TypeError(f"expected a condition or a flag, not {what!r}")


def field(name: str, read: Callable[[Summary], object], kind: str = "number") -> Field:
    """A field of your own, from a function of one game's ``Summary``.

    Return None where a game lacks the value. A question that uses it
    cannot be rebuilt from its definition alone: pass the field again to
    ``Query.of`` under the same name.
    """
    return Field(str(name), kind, lambda sport: read)


def _simple(name, kind, read) -> Field:
    return Field(name, kind, lambda sport: read, lambda sport: {"field": name})


def _sign(value: int) -> int:
    return (value > 0) - (value < 0)


def _timed(name, kind, value) -> Callable[[str], Field]:
    """A field of the score at a moment of regulation play, named as a sport names it."""

    def make(moment) -> Field:
        text = str(moment).strip()

        def spot(sport):
            checkpoint = sport.checkpoint(moment)
            if checkpoint.pregame:
                raise ValueError(f"{name} needs a moment of play, not {text!r}")
            return checkpoint

        def bind(sport):
            elapsed = spot(sport).elapsed

            def read(game):
                # A game that ended early has the moments its play reached and no later one.
                if game.regulation is None and (game.whole or elapsed > game.reached):
                    return None
                # Without a clock on every score, only a period boundary can be placed.
                if game.led is None and elapsed not in game.spans:
                    return None
                home, away = game.at(elapsed)
                return value(game, home - away)

            return read

        return Field(
            f"{name}({text})",
            kind,
            bind,
            lambda sport: {"field": name, "moment": spot(sport).label},
        )

    make.__name__ = name
    return make


season = _simple("season", "label", lambda g: g.event.season)
competition = _simple("competition", "label", lambda g: g.event.competition)


def _result(game: Summary) -> int | None:
    """The winner as 1, -1 or 0, or None for an event that ended early with no result."""
    return None if game.early is not None and not game.winner else game.winner


def _decided(read):
    def value(game: Summary):
        result = _result(game)
        return None if result is None else read(result)

    return value


def _whole(read):
    """A figure of a whole game. One that ended early has none: its score stopped with play."""

    def value(game: Summary):
        return read(game) if game.whole else None

    return value


winner = _simple("winner", "label", _decided(lambda r: ("draw", "home", "away")[r]))
home_win = _simple("home_win", "flag", _decided(lambda r: r > 0))
away_win = _simple("away_win", "flag", _decided(lambda r: r < 0))
drawn = _simple("drawn", "flag", _decided(lambda r: r == 0))
completed = _simple("completed", "flag", lambda g: g.early is None)
ending = _simple("ending", "label", lambda g: g.early or "played")
overtime = _simple("overtime", "flag", _whole(lambda g: g.overtime))
home_points = _simple("home_points", "number", _whole(lambda g: g.final[0]))
away_points = _simple("away_points", "number", _whole(lambda g: g.final[1]))
points = _simple("points", "number", _whole(lambda g: g.final[0] + g.final[1]))
final_margin = _simple("final_margin", "number", _whole(lambda g: g.final[0] - g.final[1]))
winning_margin = _simple("winning_margin", "number", _whole(lambda g: abs(g.final[0] - g.final[1])))
lead_changes = _simple("lead_changes", "number", _whole(lambda g: g.lead_changes))
ties = _simple("ties", "number", _whole(lambda g: g.ties))
largest_lead = _simple("largest_lead", "number", _whole(lambda g: max(g.largest_lead)))
longest_run = _simple("longest_run", "number", _whole(lambda g: max(g.longest_run)))
comeback = _simple("comeback", "number", _whole(lambda g: g.comeback if g.winner else None))
trailed = _simple("trailed", "flag", _whole(lambda g: g.comeback > 0 if g.winner else None))
share_led = _simple(
    "share_led",
    "number",
    _whole(lambda g: g.led[0] / sum(g.led) if g.led is not None and sum(g.led) else None),
)

lead = _timed("lead", "number", lambda g, ahead: ahead)
gap = _timed("gap", "number", lambda g, ahead: abs(ahead))
leader = _timed("leader", "label", lambda g, ahead: ("level", "home", "away")[_sign(ahead)])
came_back = _timed(
    "came_back",
    "flag",
    # Winning because the other side could not go on is no comeback.
    lambda g, ahead: g.winner == -_sign(ahead) if ahead and g.whole else None,
)

FIELDS: dict[str, Field | Callable[[str], Field]] = {
    f.name: f
    for f in (
        season,
        competition,
        winner,
        home_win,
        away_win,
        drawn,
        completed,
        ending,
        overtime,
        home_points,
        away_points,
        points,
        final_margin,
        winning_margin,
        lead_changes,
        ties,
        largest_lead,
        longest_run,
        comeback,
        trailed,
        share_led,
    )
} | {make.__name__: make for make in (lead, gap, leader, came_back)}
"""Every built-in field by name. Those that take a moment are functions of it.

| Field | Value for one game |
|---|---|
| ``season``, ``competition`` | from the event's key |
| ``winner`` | ``home``, ``away`` or ``draw``. None for an early end with no result |
| ``completed`` | whether the event ran its course, and did not end early |
| ``ending`` | ``played``, or how it ended early, such as ``retired`` |
| ``home_win``, ``away_win``, ``drawn``, ``overtime`` | flags |
| ``home_points``, ``away_points``, ``points`` | final scores and their sum |
| ``final_margin`` | the home side's final margin |
| ``winning_margin`` | the final margin without its sign |
| ``lead_changes``, ``ties`` | as in ``Summary`` |
| ``largest_lead``, ``longest_run`` | the larger of the two sides' |
| ``comeback`` | the largest deficit the winner faced. None for a draw |
| ``trailed`` | whether the winner was ever behind. None for a draw |
| ``share_led`` | share of regulation the home side led. None without clocks |
| ``lead(moment)`` | the home side's lead at a moment of regulation |
| ``gap(moment)`` | that lead without its sign |
| ``leader(moment)`` | ``home``, ``away`` or ``level`` |
| ``came_back(moment)`` | whether the side behind then won. None when level |

An event that ended early, by a retirement or a walkover, has no final
score, as in grading. It keeps its winner where it has one, and the
score at each moment its play reached. Every field of the final score or
of the whole game lacks a value for it: the points, the margins, the
lead changes, ties, runs and comebacks, ``overtime`` and ``share_led``,
and ``came_back``. So each figure counts it under ``missing`` and no
mean takes in a score that stopped part way, or one never played.
"""


@dataclass(frozen=True, eq=False)
class Measure:
    """One figure for a group of games: the rate of a condition or the mean of a number."""

    name: str
    kind: str
    of: Field | Condition

    def define(self, sport: Sport) -> dict | None:
        inner = self.of.define
        return None if inner is None else {"name": self.name, self.kind: inner(sport)}

    def __repr__(self):
        return f"Measure({self.name})"


def rate(what: Condition | Field, name: str | None = None) -> Measure:
    """The share of games in which a condition or a flag holds, among those it can judge."""
    test = _condition(what)
    return Measure(name or test.name, "rate", test)


def mean(what: Field, name: str | None = None) -> Measure:
    """The mean of a number over the games that have it."""
    if not isinstance(what, Field) or what.kind != "number":
        raise TypeError(f"a mean needs a number field, not {what!r}")
    return Measure(name or what.name, "mean", what)


def _measure(what) -> Measure:
    if isinstance(what, Measure):
        return what
    if isinstance(what, Field) and what.kind == "number":
        return mean(what)
    if isinstance(what, Condition) or (isinstance(what, Field) and what.kind == "flag"):
        return rate(what)
    raise TypeError(f"{what!r} is a label. Describe a number, a flag, a condition or a measure")


win_rate = rate(home_win, "win_rate")
"""The home side's share of wins."""
away_win_rate = rate(away_win, "away_win_rate")
draw_rate = rate(drawn, "draw_rate")
overtime_rate = rate(overtime, "overtime_rate")
comeback_rate = rate(trailed, "comeback_rate")
"""The share of decided games won by a side that had been behind at some point."""


@lru_cache(maxsize=512)
def _t(df: int, level: float) -> float:
    """The two-sided critical value of Student's t."""
    z = NormalDist().inv_cdf(0.5 + level / 2)
    if df > 200:
        return z + (z**3 + z) / (4 * df) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * df * df)
    # With t = sqrt(df) tan(u), the density integrates to c * integral of cos(u)^(df-1).
    c = exp(lgamma((df + 1) / 2) - lgamma(df / 2)) / sqrt(pi)

    def mass(angle):
        # Simpson's rule: the integrand is smooth and bounded on [0, pi/2).
        steps = 256
        h = angle / steps
        inner = fsum((4 if i % 2 else 2) * cos(i * h) ** (df - 1) for i in range(1, steps))
        return c * h / 3 * (1 + inner + cos(angle) ** (df - 1))

    low, high = 0.0, pi / 2
    for _ in range(52):
        middle = (low + high) / 2
        if mass(middle) < level / 2:
            low = middle
        else:
            high = middle
    return sqrt(df) * tan((low + high) / 2)


def wilson(held: int, n: int, level: float = LEVEL) -> tuple[float, float]:
    """The Wilson score interval for a rate of ``held`` in ``n``."""
    z = NormalDist().inv_cdf(0.5 + level / 2)
    p = held / n
    scale = 1 + z * z / n
    middle = (p + z * z / (2 * n)) / scale
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / scale
    return (0.0 if held == 0 else max(0.0, middle - half)), (
        1.0 if held == n else min(1.0, middle + half)
    )


@dataclass(frozen=True)
class Figure:
    """One measure of one group of games.

    ``n`` games had the value and ``missing`` did not. ``low`` and ``high``
    bound the interval at the answer's level, by ``method``: ``wilson``
    for a rate and ``t`` for a mean. A rate also has ``held``, the games
    in which it held, and a mean its sample standard deviation ``sd``. The
    value is None without a game to go on, and a mean of one game has no
    interval.
    """

    kind: str
    value: float | None
    n: int
    missing: int
    low: float | None = None
    high: float | None = None
    method: str | None = None
    held: int | None = None
    sd: float | None = None

    def to_dict(self) -> dict:
        body = {
            "kind": self.kind,
            "value": self.value,
            "n": self.n,
            "missing": self.missing,
            "low": self.low,
            "high": self.high,
            "method": self.method,
        }
        if self.kind == "rate":
            body["held"] = self.held
        else:
            body["sd"] = self.sd
        return body


def _figure(measure: Measure, read, games, level: float) -> Figure:
    values = [read(game) for game in games]
    known = [v for v in values if v is not None]
    n, missing = len(known), len(values) - len(known)
    if measure.kind == "rate":
        held = sum(bool(v) for v in known)
        if not n:
            return Figure("rate", None, 0, missing, held=0)
        low, high = wilson(held, n, level)
        return Figure("rate", held / n, n, missing, low, high, "wilson", held=held)
    if not n:
        return Figure("mean", None, 0, missing)
    middle = fsum(known) / n
    if n == 1:
        return Figure("mean", middle, 1, missing)
    sd = sqrt(fsum((v - middle) ** 2 for v in known) / (n - 1))
    half = _t(n - 1, level) * sd / sqrt(n)
    return Figure("mean", middle, n, missing, middle - half, middle + half, "t", sd=sd)


@dataclass(frozen=True)
class Row:
    """One group of games: its key, how many games it holds and each measure's figure."""

    key: tuple
    games: int
    figures: Mapping[str, Figure]

    def __getitem__(self, measure: str) -> Figure:
        return self.figures[measure]


@dataclass(frozen=True)
class Description:
    """The answer to one question about past games.

    ``rows`` holds one row per group, or a single row without ``group_by``.
    ``definition`` is the question itself in plain data: pass it to
    ``Query.of`` to ask it again. ``id`` names that definition. ``source``
    says where the games came from and how many were finished, chosen,
    unfinished, or left out because a condition could not judge them.
    """

    definition: Mapping
    source: Mapping
    groups: tuple[str, ...]
    rows: tuple[Row, ...]
    level: float

    @property
    def id(self) -> str:
        """A short name for the question. The same question has the same one.

        It covers what is chosen, grouped and measured and the interval
        level, in the sport's own words for each moment. The names given
        to measures do not change it.
        """
        asked = dict(self.definition)
        asked["describe"] = [
            {k: v for k, v in measure.items() if k != "name"}
            for measure in self.definition["describe"]
        ]
        return digest(canonical(asked))[:16]

    def row(self, *key) -> Row:
        """One group's row by its key. Without ``group_by`` there is one row and no key."""
        for row in self.rows:
            if row.key == key:
                return row
        raise KeyError(f"no group {key!r}. Groups: {[r.key for r in self.rows]}")

    def figure(self, measure: str, *key) -> Figure:
        return self.row(*key)[measure]

    def table(self) -> list[dict]:
        """One flat record per group and measure, ready for a data frame."""
        return [
            {
                **dict(zip(self.groups, row.key, strict=True)),
                "games": row.games,
                "measure": name,
                **figure.to_dict(),
            }
            for row in self.rows
            for name, figure in row.figures.items()
        ]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "definition": dict(self.definition),
            "source": dict(self.source),
            "level": self.level,
            "groups": list(self.groups),
            "rows": [
                {
                    "key": list(row.key),
                    "games": row.games,
                    "figures": {name: f.to_dict() for name, f in row.figures.items()},
                }
                for row in self.rows
            ],
        }

    def __str__(self):
        source = self.source
        lines = [
            f"{source['sport']}: {source['selected']} of {source['finished']} finished games"
            + (f", {source['unknown']} could not be judged" if source["unknown"] else "")
            + f" · question {self.id}"
        ]
        if source["where"]:
            lines.append("where " + " and ".join(source["where"]))
        percent = f"{100 * self.level:g}%"
        width = max((len(name) for row in self.rows for name in row.figures), default=0)
        for row in self.rows:
            if self.groups:
                named = ", ".join(f"{g} = {v}" for g, v in zip(self.groups, row.key, strict=True))
                lines.append(f"{named} ({row.games} games)")
            for name, f in row.figures.items():
                if f.value is None:
                    told = "no games to go on"
                else:
                    told = f"{f.value:.3f}" if f.kind == "rate" else f"{f.value:.2f}"
                    if f.low is not None:
                        digits = 3 if f.kind == "rate" else 2
                        told += f"  {percent} {f.low:.{digits}f} to {f.high:.{digits}f}"
                    told += f"  n={f.n}"
                if f.missing:
                    told += f"  missing={f.missing}"
                lines.append(f"  {name:<{width}}  {told}")
        return "\n".join(lines)


def _ordered(fields, keys):
    """Group keys in each field's order, with games that lack a value last."""

    def place(key):
        return tuple(
            (value is None, 0 if value is None else (f.order(value) if f.order else value))
            for f, value in zip(fields, key, strict=True)
        )

    return sorted(keys, key=place)


@dataclass(frozen=True, eq=False)
class Query:
    """A question about past games, apart from any games: choose, group and describe.

    ``run`` answers it for one ``History``. ``definition`` writes it down
    as plain data for one sport, and ``Query.of`` reads that back.
    """

    where: tuple[Condition, ...] = ()
    group_by: tuple[Field, ...] = ()
    describe: tuple[Measure, ...] = ()
    level: float = LEVEL

    def __post_init__(self):
        object.__setattr__(self, "where", tuple(_condition(c) for c in self.where))
        for grouping in self.group_by:
            if not isinstance(grouping, Field):
                raise TypeError(f"group by a field, not {grouping!r}")
        object.__setattr__(self, "group_by", tuple(self.group_by))
        object.__setattr__(self, "describe", tuple(_measure(m) for m in self.describe))
        names = [m.name for m in self.describe]
        if len(set(names)) != len(names):
            raise ValueError(f"two measures share a name: {sorted(names)}")
        if not isinstance(self.level, Real) or not 0 < self.level < 1:
            raise ValueError("the interval level lies between 0 and 1")

    def definition(self, sport: Sport) -> dict:
        """The question as plain data for one sport, with each moment in that sport's words.

        A part built from your own function appears by name only.
        """
        return {
            "sport": sport.key,
            "where": [_told(c, sport) for c in self.where],
            "group_by": [_told(f, sport) for f in self.group_by],
            "describe": [_told(m, sport) for m in self.describe],
            "level": self.level,
        }

    def run(self, history: History) -> Description:
        """Answer the question for one history's finished games."""
        chosen = history.where(*self.where) if self.where else history
        return _describe(chosen, self.group_by, self.describe, self.level)

    @classmethod
    def of(cls, definition: Mapping, *, custom: Iterable[Field | Condition] = ()) -> "Query":
        """Rebuild a question from its definition.

        ``custom`` supplies again, under the same names, the fields and
        conditions that were built from your own functions, and each
        participant's view of the games the question reads.
        """
        own = {part.name: part for part in custom}
        return cls(
            where=tuple(_read_condition(c, own) for c in definition.get("where", ())),
            group_by=tuple(_read_field(f, own) for f in definition.get("group_by", ())),
            describe=tuple(_read_measure(m, own) for m in definition.get("describe", ())),
            level=definition.get("level", LEVEL),
        )


def _told(part, sport) -> dict:
    """One part's definition, or its name alone when it was built from a function."""
    if isinstance(part, Measure):
        made = part.define(sport)
        return {"name": part.name, part.kind: {"custom": part.of.name}} if made is None else made
    return {"custom": part.name} if part.define is None else part.define(sport)


def _own(spec, own, kind):
    name = spec["custom"]
    if name not in own or not isinstance(own[name], kind):
        raise ValueError(f"{name!r} was built from a function. Pass it again as custom=[...]")
    return own[name]


def _read_field(spec: Mapping, own: Mapping) -> Field:
    if "custom" in spec:
        return _own(spec, own, Field)
    if "view" in spec:
        view = own.get(spec["view"])
        if not isinstance(view, View):
            raise ValueError(
                f"{spec['view']!r} is one participant's view of the games. Make it again "
                "from an identity reading that knew the same, and pass it as custom=[...]"
            )
        return view.field(spec.get("field"), spec.get("moment"))
    name = spec.get("field")
    if name == "cut":
        return _read_field(spec["of"], own).cut(*spec["edges"])
    if name not in FIELDS:
        raise ValueError(f"unknown field {name!r}. Fields: {sorted(FIELDS)}")
    made = FIELDS[name]
    if isinstance(made, Field):
        return made
    if "moment" not in spec:
        raise ValueError(f"{name} needs a moment")
    return made(spec["moment"])


def _read_condition(spec: Mapping, own: Mapping) -> Condition:
    if "custom" in spec and "op" not in spec:
        return _condition(_own(spec, own, (Condition, Field)))
    for word, rule in (("all", operator.and_), ("any", operator.or_)):
        if word in spec:
            parts = [_read_condition(part, own) for part in spec[word]]
            if not parts:
                raise ValueError(f"{word!r} needs at least one condition")
            made = parts[0]
            for part in parts[1:]:
                made = rule(made, part)
            return made
    if "not" in spec:
        return ~_read_condition(spec["not"], own)
    if "op" not in spec:
        raise ValueError(f"not a condition: {dict(spec)!r}")
    rest = {k: v for k, v in spec.items() if k not in ("op", "value")}
    read, op, value = _read_field(rest, own), spec["op"], spec.get("value")
    if op == "between":
        return read.between(*value)
    if op == "in":
        return read.isin(value)
    if op not in OPS:
        raise ValueError(f"unknown comparison {op!r}")
    if read.kind == "flag" and op == "==" and value is True:
        return _condition(read)
    return read._test(op, value)


def _read_measure(spec: Mapping, own: Mapping) -> Measure:
    if "rate" in spec:
        return rate(_read_condition(spec["rate"], own), spec.get("name"))
    if "mean" in spec:
        return mean(_read_field(spec["mean"], own), spec.get("name"))
    raise ValueError(f"not a measure: {dict(spec)!r}")


def settled(part, sport: Sport):
    """The same condition, field or measure, named in the sport's own words for each moment.

    ``lead("4q 2:00")`` and ``lead("Q4 02:00")`` both become
    ``lead(4Q 02:00)`` in basketball, so an answer's names do not depend
    on how a moment was typed. A part built from your own function is
    returned as it is.
    """
    if isinstance(part, Measure):
        inner = settled(part.of, sport)
        name = inner.name if part.name == part.of.name else part.name
        return Measure(name, part.kind, inner)
    if part.define is None:
        return part
    own = {view.name: view for view in part.views}
    if isinstance(part, Field):
        return _read_field(part.define(sport), own)
    return _read_condition(part.define(sport), own)


def _describe(history: History, fields, measures, level) -> Description:
    sport = history.sport
    query = Query(history.filters, fields, measures, level)
    query = Query(
        query.where,
        tuple(settled(f, sport) for f in query.group_by),
        tuple(settled(m, sport) for m in query.describe),
        level,
    )
    readers = [f.bind(sport) for f in query.group_by]
    figures = [(m, m.of.bind(sport)) for m in query.describe]
    groups: dict[tuple, list[Summary]] = {} if readers else {(): list(history.games)}
    for game in history.games if readers else ():
        groups.setdefault(tuple(read(game) for read in readers), []).append(game)
    rows = tuple(
        Row(
            key,
            len(groups[key]),
            {m.name: _figure(m, read, groups[key], level) for m, read in figures},
        )
        for key in _ordered(query.group_by, groups)
    )
    source = {
        "sport": sport.key,
        "until": stamp(history.until) if history.until else None,
        "finished": len(history.games) if history.pool is None else history.pool,
        "unfinished": len(history.unfinished),
        "selected": len(history.games),
        "unknown": history.unknown,
        "where": [c.name for c in query.where],
        "ledgers": [dict(origin) for origin in history.origin],
    }
    return Description(
        definition=query.definition(sport),
        source=source,
        groups=tuple(f.name for f in query.group_by),
        rows=rows,
        level=level,
    )


class Groups:
    """A history's finished games split by one or more fields, ready to describe."""

    def __init__(self, history: History, fields: Iterable[Field]):
        self.history = history
        self.fields = Query(group_by=tuple(fields)).group_by
        if not self.fields:
            raise ValueError("group by at least one field")

    def sizes(self) -> dict[tuple, int]:
        """How many games each group holds. A game that lacks a value has None in its key."""
        sport = self.history.sport
        readers = [settled(f, sport).bind(sport) for f in self.fields]
        found: dict[tuple, int] = {}
        for game in self.history.games:
            key = tuple(read(game) for read in readers)
            found[key] = found.get(key, 0) + 1
        return {key: found[key] for key in _ordered(self.fields, found)}  # In the fields' order.

    def describe(self, *measures, level: float = LEVEL) -> Description:
        """Each measure for each group, with its sample size, missing count and interval."""
        return _describe(self.history, self.fields, measures, level)


__all__ = [
    "FIELDS",
    "Condition",
    "Description",
    "Field",
    "Figure",
    "Groups",
    "Measure",
    "Query",
    "Row",
    "View",
    "away_points",
    "away_win",
    "away_win_rate",
    "came_back",
    "completed",
    "comeback",
    "comeback_rate",
    "competition",
    "draw_rate",
    "ending",
    "drawn",
    "field",
    "final_margin",
    "gap",
    "home_points",
    "home_win",
    "largest_lead",
    "lead",
    "lead_changes",
    "leader",
    "longest_run",
    "mean",
    "overtime",
    "overtime_rate",
    "points",
    "rate",
    "season",
    "share_led",
    "ties",
    "trailed",
    "wilson",
    "win_rate",
    "winner",
    "winning_margin",
]
