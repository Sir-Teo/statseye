"""Past games from one participant's side: how each went for them.

The fields in ``statseye.engine.past`` count the home side first. A
``Perspective`` turns each game to face one participant, whichever side
they had, so one question covers their home and away games alike.

    merged = engine.merged(reading, "nba")
    boston = merged.of(celtics)
    boston.describe(boston.win_rate, boston.margin)
    boston.where(boston.lead("halftime") < 0).describe(boston.win_rate)
    boston.group_by(boston.side).describe(boston.win_rate)
    boston.where(boston.against(knicks)).describe(boston.margin)

The participant is a team, or anyone who appeared: a player's side is
the side of the team they appeared for in that game, so a player's
games follow them through a trade. Which side that was comes from the
identity reading the games were merged with, and from nothing else. A
game whose sides or team are not on record has no value in any of these
fields. It is counted as missing, never as a loss or as an away game.

These are descriptions of games already played, as in ``past``. Nothing
here is a forecast.
"""

from collections.abc import Callable
from functools import cached_property

from .analytics import History, Summary
from .past import Condition, Field, Measure, View, _result, lead, rate

RESULTS = ("won", "drew", "lost")
STANDINGS = ("ahead", "level", "behind")


def _sign(value) -> int:
    return (value > 0) - (value < 0)


def _whole(read):
    """A figure of a whole game. One that ended early has none."""

    def value(game: Summary, way: int):
        return read(game, way) if game.whole else None

    return value


def _decided(read):
    def value(game: Summary, way: int):
        result = _result(game)
        return None if result is None else read(result * way)

    return value


def _share(game: Summary, way: int):
    if game.led is None or not sum(game.led):
        return None
    return game.led[way < 0] / sum(game.led)


# Each field by name: its kind, its value for a game turned to face the participant, and
# the order of its labels. ``way`` is 1 where they were the home side and -1 where away.
_FIELDS: dict[str, tuple[str, Callable, tuple | None]] = {
    "side": ("label", lambda g, way: ("home", "away")[way < 0], ("home", "away")),
    "at_home": ("flag", lambda g, way: way > 0, None),
    "result": ("label", _decided(lambda r: RESULTS[1 - r]), RESULTS),
    "won": ("flag", _decided(lambda r: r > 0), None),
    "lost": ("flag", _decided(lambda r: r < 0), None),
    "drew": ("flag", _decided(lambda r: r == 0), None),
    "points_for": ("number", _whole(lambda g, way: g.final[way < 0]), None),
    "points_against": ("number", _whole(lambda g, way: g.final[way > 0]), None),
    "margin": ("number", _whole(lambda g, way: way * (g.final[0] - g.final[1])), None),
    "largest_lead": ("number", _whole(lambda g, way: g.largest_lead[way < 0]), None),
    "largest_deficit": ("number", _whole(lambda g, way: g.largest_lead[way > 0]), None),
    "longest_run": ("number", _whole(lambda g, way: g.longest_run[way < 0]), None),
    "trailed": ("flag", _whole(lambda g, way: g.largest_lead[way > 0] > 0), None),
    "share_led": ("number", _whole(_share), None),
}
_TIMED: dict[str, tuple[str, Callable, tuple | None]] = {
    "lead": ("number", lambda ahead: ahead, None),
    "standing": ("label", lambda ahead: STANDINGS[1 - _sign(ahead)], STANDINGS),
}
_BEFORE = {
    "game_number": "number",
    "days_since_last": "number",
    "previous": "label",
    "streak": "number",
}
NAMES = (*_FIELDS, *_TIMED, *_BEFORE, "team", "opponent", "took_part")
"""Every field of a participant's view.

| Field | Value for one game |
|---|---|
| ``took_part`` | whether they took part. Never missing |
| ``side`` | ``home`` or ``away``, as the game lists its sides |
| ``at_home`` | whether that side was the home one |
| ``team`` | whose side it was: themselves, or the team a player appeared for |
| ``opponent`` | who had the other side |
| ``result`` | ``won``, ``drew`` or ``lost``. None for an early end with no result |
| ``won``, ``lost``, ``drew`` | flags |
| ``points_for``, ``points_against`` | final scores |
| ``margin`` | their final margin, negative for a defeat |
| ``largest_lead``, ``largest_deficit`` | the most they led and trailed by |
| ``longest_run`` | the most points they scored without reply |
| ``trailed`` | whether they were ever behind |
| ``share_led`` | share of regulation they led. None without clocks |
| ``lead(moment)`` | their lead at a moment of regulation, negative when behind |
| ``standing(moment)`` | ``ahead``, ``level`` or ``behind`` then |
| ``game_number`` | which of their games it was, counted from 1 by start time |
| ``days_since_last`` | days from their previous game's start to this one's |
| ``previous`` | the result of their previous game |
| ``streak`` | wins in a row coming into the game, or losses as a negative number |

The last four look back over their earlier games in the same history,
in order of the start times the sources recorded. They have no value
while any of their games lacks a start time, since it cannot be placed
among the others. The first game has no previous one. A streak is 0
after a draw and unknown after a game whose result for them is not.

Every field but ``took_part`` lacks a value where they took no part,
and where their side is not on record. Fields of the final score and of
the whole game lack one for a game that ended early, as in ``past``.
"""


class Perspective(View):
    """A merged history's games as one participant saw them.

    Make one with ``Merged.of``. Its fields are attributes: ``won``,
    ``margin``, ``side``, ``opponent`` and the rest of ``NAMES``, with
    ``lead(moment)`` and ``standing(moment)``. ``win_rate``,
    ``loss_rate`` and ``draw_rate`` are measures. ``games`` is the
    history of the games they took part in, and ``where``, ``group_by``
    and ``describe`` start from it.
    """

    def __init__(self, merged, participant):
        self.merged = merged
        self.who: str = merged.reading.identity(participant)
        """The participant, as the identity reading names them."""
        self.name = f"{self.who} (identity {merged.reading.id})"
        """Names the participant and what was known of who is who. A stored
        question carries it, and is asked again only of an equal view."""
        self.sport = merged.history.sport

    def __repr__(self):
        return f"Perspective({self.name})"

    def _way(self, game: Summary) -> int | None:
        side = self.merged.side(self.who, game)
        return None if side is None else (1 if side == "home" else -1)

    def _make(self, name, kind, value, order=None, moment=None) -> Field:
        spec = {"view": self.name, "field": name}
        shown = name
        if moment is not None:
            spec["moment"] = moment
            shown = f"{name}({moment})"
        return Field(
            f"{shown} for {self.who}",
            kind,
            lambda sport: value,
            lambda sport: dict(spec),
            None if order is None else order.index,
            (self,),
        )

    def _sided(self, name, kind, read, order=None, moment=None) -> Field:
        def value(game: Summary):
            way = self._way(game)
            return None if way is None else read(game, way)

        return self._make(name, kind, value, order, moment)

    def field(self, name: str, moment=None) -> Field:
        """One of this view's fields by name, with its moment where it takes one."""
        if name in _TIMED:
            if moment is None:
                raise ValueError(f"{name} needs a moment")
            return self._timed(name, moment)
        if moment is not None:
            raise ValueError(f"{name} takes no moment")
        if name in _FIELDS:
            kind, read, order = _FIELDS[name]
            return self._sided(name, kind, read, order)
        if name == "took_part":
            return self._make(name, "flag", lambda game: self.merged.took_part(self.who, game))
        if name in _BEFORE:
            index = list(_BEFORE).index(name)
            order = RESULTS if name == "previous" else None

            def before(game: Summary):
                found = self._before
                return (
                    None if found is None or game.event not in found else found[game.event][index]
                )

            return self._make(name, _BEFORE[name], before, order)
        if name in ("team", "opponent"):
            other = name == "opponent"

            def whose(game: Summary, way: int):
                return self.merged.sides(game).get(("home", "away")[(way < 0) != other])

            return self._sided(name, "label", whose)
        raise ValueError(f"unknown field {name!r}. A participant's view has: {sorted(NAMES)}")

    def _timed(self, name, moment) -> Field:
        kind, read, order = _TIMED[name]
        base = lead(moment)
        # The moment in the sport's own words, however it was typed.
        label = base.define(self.sport)["moment"]
        ahead = lead(label).bind(self.sport)

        def value(game: Summary, way: int):
            found = ahead(game)
            return None if found is None else read(found * way)

        return self._sided(name, kind, value, order, label)

    @cached_property
    def _before(self) -> dict | None:
        """For each of their games: its number, the days since the last, that one's
        result and the streak coming in. None while a game of theirs has no start time."""
        merged = self.merged
        games = [g for g in merged.history.games if merged.took_part(self.who, g)]
        starts = {g.event: merged.starts(g) for g in games}
        if any(start is None for start in starts.values()):
            return None
        result = _FIELDS["result"][1]
        found, last, run = {}, None, 0
        for number, game in enumerate(sorted(games, key=lambda g: (starts[g.event], g.event)), 1):
            start = starts[game.event]
            way = self._way(game)
            went = None if way is None else result(game, way)
            if last is None:
                found[game.event] = (number, None, None, 0)
            else:
                days = (start - last[0]).total_seconds() / 86400
                found[game.event] = (number, days, last[1], run)
            # The streak after this game: unknown when its result is, and 0 after a draw.
            if went is None:
                run = None
            elif went == "drew":
                run = 0
            else:
                sign = 1 if went == "won" else -1
                run = sign * (abs(run) + 1) if run is not None and run * sign > 0 else sign
            last = (start, went)
        return found

    def __getattr__(self, name):
        # Only called for names not set in __init__: the fields that take no moment.
        if name in _FIELDS or name in _BEFORE or name in ("team", "opponent", "took_part"):
            return self.field(name)
        raise AttributeError(name)

    def lead(self, moment) -> Field:
        """Their lead at a moment of regulation play. Negative when behind."""
        return self._timed("lead", moment)

    def standing(self, moment) -> Field:
        """Whether they were ``ahead``, ``level`` or ``behind`` at a moment of regulation."""
        return self._timed("standing", moment)

    def against(self, other) -> Condition:
        """The games in which a named participant had the other side."""
        return self.field("opponent") == self.merged.reading.identity(other)

    @property
    def win_rate(self) -> Measure:
        return rate(self.field("won"), f"win_rate for {self.who}")

    @property
    def loss_rate(self) -> Measure:
        return rate(self.field("lost"), f"loss_rate for {self.who}")

    @property
    def draw_rate(self) -> Measure:
        return rate(self.field("drew"), f"draw_rate for {self.who}")

    @property
    def games(self) -> History:
        """The games they took part in, whether or not their side is on record."""
        return self.merged.history.where(self.field("took_part"))

    def where(self, *conditions) -> History:
        """Their games that meet every condition."""
        return self.games.where(*conditions)

    def group_by(self, *fields):
        return self.games.group_by(*fields)

    def describe(self, *measures, level: float = 0.95):
        """Their games described by rates and means, as ``History.describe`` does."""
        return self.games.describe(*measures, level=level)


__all__ = ["NAMES", "RESULTS", "STANDINGS", "Perspective"]
