"""Questions about a sporting event, written as expressions over possible futures.

A Quantity is a number in every possible future, such as a team score or
a player's rebounds. Comparing quantities gives an Event, which is true or
false in each future. Combine events with ``&``, ``|`` and ``~``.
"""

import operator
from collections.abc import Callable, Mapping
from numbers import Real

import numpy as np

from ..core import identifier

Key = tuple[str, ...]
RESULT: Key = ("game", "result")
"""Signed result. Positive one is a home win, zero a draw, negative one an away win."""


def _name(key: Key) -> str:
    return ".".join(key[1:]) if key[0] in ("side", "player") else ".".join(key)


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, Real) or not np.isfinite(value):
        raise TypeError("expected a quantity or a finite number")
    return float(value)


class Event:
    """A yes/no question. Its probability comes from a forecast."""

    __slots__ = ("label", "needs", "family", "_fn")

    def __init__(self, label: str, needs, fn: Callable, *, family: str | None = None):
        self.label = label
        self.needs = frozenset(needs)
        self.family = family
        self._fn = fn

    def holds(self, columns: Mapping[Key, np.ndarray]) -> np.ndarray:
        mask = np.asarray(self._fn(columns))
        if mask.dtype != bool:
            raise TypeError(f"{self.label} did not evaluate to true or false")
        return mask

    def _pair(self, other, op, word):
        if not isinstance(other, Event):
            return NotImplemented
        return Event(
            f"({self.label} {word} {other.label})",
            self.needs | other.needs,
            lambda c: op(self.holds(c), other.holds(c)),
            family="compound",
        )

    def __and__(self, other):
        return self._pair(other, operator.and_, "and")

    def __or__(self, other):
        return self._pair(other, operator.or_, "or")

    def __invert__(self):
        return Event(f"not {self.label}", self.needs, lambda c: ~self.holds(c), family=self.family)

    def __bool__(self):
        raise TypeError("an event has no truth value before the game. Combine with &, | and ~")

    def __repr__(self):
        return f"Event({self.label})"


class Quantity:
    """A number defined in every possible future."""

    __slots__ = ("label", "needs", "family", "linear", "_fn")

    def __init__(self, label: str, needs, fn: Callable, *, family=None, linear=None):
        self.label = label
        self.needs = frozenset(needs)
        self.family = family
        # Coefficients per column plus a constant, when the quantity is a weighted sum.
        self.linear = linear
        self._fn = fn

    @classmethod
    def column(cls, key: Key, *, label: str | None = None, family: str | None = None):
        return cls(
            label or _name(key), {key}, lambda c: c[key], family=family, linear=({key: 1.0}, 0.0)
        )

    @property
    def key(self) -> Key | None:
        """The single column this quantity reads, if it is not derived."""
        if self.linear and self.linear[1] == 0 and list(self.linear[0].values()) == [1.0]:
            return next(iter(self.linear[0]))
        return None

    def values(self, columns: Mapping[Key, np.ndarray]) -> np.ndarray:
        return np.asarray(self._fn(columns))

    def named(self, label: str, family: str | None = None):
        return Quantity(label, self.needs, self._fn, family=family, linear=self.linear)

    def _arithmetic(self, other, op, symbol, sign):
        if isinstance(other, Quantity):
            linear = None
            if self.linear and other.linear:
                terms = dict(self.linear[0])
                for k, v in other.linear[0].items():
                    terms[k] = terms.get(k, 0.0) + sign * v
                linear = (terms, self.linear[1] + sign * other.linear[1])
            return Quantity(
                f"({self.label} {symbol} {other.label})",
                self.needs | other.needs,
                lambda c: op(self.values(c), other.values(c)),
                linear=linear,
            )
        try:
            number = _finite(other)
        except TypeError:
            return NotImplemented
        linear = self.linear and (self.linear[0], self.linear[1] + sign * number)
        return Quantity(
            f"({self.label} {symbol} {number:g})",
            self.needs,
            lambda c: op(self.values(c), number),
            linear=linear,
        )

    def __add__(self, other):
        return self._arithmetic(other, operator.add, "+", 1)

    __radd__ = __add__

    def __sub__(self, other):
        return self._arithmetic(other, operator.sub, "-", -1)

    def __rsub__(self, other):
        return (-self) + other

    def __neg__(self):
        return self * -1

    def __mul__(self, other):
        try:
            number = _finite(other)
        except TypeError:
            return NotImplemented
        linear = self.linear and (
            {k: v * number for k, v in self.linear[0].items()},
            self.linear[1] * number,
        )
        return Quantity(
            f"({number:g} * {self.label})",
            self.needs,
            lambda c: self.values(c) * number,
            linear=linear,
        )

    __rmul__ = __mul__

    def _compare(self, other, op, symbol):
        family = f"{self.family} threshold" if self.family else None
        if isinstance(other, Quantity):
            return Event(
                f"{self.label} {symbol} {other.label}",
                self.needs | other.needs,
                lambda c: op(self.values(c), other.values(c)),
                family="compound",
            )
        try:
            number = _finite(other)
        except TypeError:
            return NotImplemented
        return Event(
            f"{self.label} {symbol} {number:g}",
            self.needs,
            lambda c: op(self.values(c), number),
            family=family,
        )

    def __ge__(self, other):
        return self._compare(other, operator.ge, ">=")

    def __gt__(self, other):
        return self._compare(other, operator.gt, ">")

    def __le__(self, other):
        return self._compare(other, operator.le, "<=")

    def __lt__(self, other):
        return self._compare(other, operator.lt, "<")

    def __eq__(self, other):
        return self._compare(other, operator.eq, "==")

    def __ne__(self, other):
        return self._compare(other, operator.ne, "!=")

    __hash__ = object.__hash__

    def __repr__(self):
        return f"Quantity({self.label})"


class Side:
    """The home or away competitor, whatever the sport calls its score."""

    def __init__(self, name: str):
        if name not in ("home", "away"):
            raise ValueError("expected home or away")
        self.name = name

    @property
    def score(self) -> Quantity:
        return Quantity.column(("side", self.name, "score"), family="score")

    points = goals = score

    def stat(self, name: str) -> Quantity:
        return Quantity.column(("side", self.name, identifier(name)), family=f"team.{name}")

    def wins(self) -> Event:
        sign = 1 if self.name == "home" else -1
        return Event(
            f"{self.name} wins", {RESULT}, lambda c: c[RESULT] == sign, family=f"{self.name} win"
        )

    def __repr__(self):
        return self.name


_ALIASES = {
    "points": "pts",
    "rebounds": "reb",
    "assists": "ast",
    "threes": "fg3m",
    "minutes": "min",
    "goals": "goals",
    "shots": "shots",
}


class Player:
    """One participant, addressed by the stable ID used in the source feed."""

    def __init__(self, player_id: str):
        self.id = identifier(player_id)

    def stat(self, name: str) -> Quantity:
        name = identifier(name)
        return Quantity.column(
            ("player", self.id, name), label=f"{self.id}.{name}", family=f"player {name}"
        )

    def plays(self) -> Event:
        key = ("player", self.id, "plays")
        return Event(f"{self.id} plays", {key}, lambda c: c[key] == 1, family="player appearance")

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return self.stat(_ALIASES.get(name, name))

    def __repr__(self):
        return f"player({self.id!r})"


home = Side("home")
away = Side("away")
player = Player
result = Quantity.column(RESULT, label="result", family="result")
total = (home.score + away.score).named("total", "total")
margin = (home.score - away.score).named("margin", "margin")
OVERTIMES: Key = ("game", "overtimes")
overtimes = Quantity.column(OVERTIMES, label="overtimes", family="overtime")
"""Extra periods played, where the model forecasts them."""


def draw() -> Event:
    return Event("draw", {RESULT}, lambda c: c[RESULT] == 0, family="draw")
