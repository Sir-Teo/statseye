"""Who gives the chances of each game, real or imagined, from inputs fixed at the cutoff.

A provider answers for any two teams on either floor, also a pair with
no game between them on the schedule, since a later round may bring one.
It holds its inputs, says what it assumes and never sees a result the
simulator made. Games are independent given what it holds. ``Strengths``
can also draw each team's strength once per season, and then the games
of one team rise and fall together.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from math import erf, exp, fsum, sqrt

import numpy as np

from ...core import canonical, digest
from ..future import Unsupported
from .snapshot import Result

MISSING = "unavailable"
"""The change a provider names in ``handles`` if it can say what an absence does."""


@dataclass(frozen=True, slots=True)
class Matchup:
    """One game to give the chances of."""

    home: str
    away: str
    stage: str
    neutral: bool = False
    level: bool = False
    """Whether the game may end level. An elimination game may not."""
    starts: datetime | None = None
    """None in a later round, whose dates nobody knows."""
    fixture: str | None = None
    missing: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """Players a scenario takes out of this game, by team."""


@dataclass(frozen=True)
class Law:
    """Every way a game can end and the chance of each, from the away side's best up.

    The order matters: one number between 0 and 1 picks the outcome, so a
    game whose home side gets better keeps that number and moves only
    towards the home side.
    """

    winner: np.ndarray
    chance: np.ndarray
    home: np.ndarray | None = None
    away: np.ndarray | None = None
    margin: np.ndarray | None = None

    def __post_init__(self):
        winner = np.asarray(self.winner, np.int8)
        chance = np.asarray(self.chance, float)
        if winner.ndim != 1 or winner.shape != chance.shape or not len(winner):
            raise ValueError("give one chance for each outcome")
        if not (np.isfinite(chance).all() and (chance >= 0).all()):
            raise ValueError("a chance is a number from 0 to 1")
        if abs(chance.sum() - 1) > 1e-9:
            raise ValueError("the chances of a game add up to 1")
        if (np.diff(winner) < 0).any():
            raise ValueError("outcomes go from the away side's win to the home side's")
        object.__setattr__(self, "winner", winner)
        object.__setattr__(self, "chance", chance / chance.sum())
        if self.home is not None and self.margin is None:
            object.__setattr__(self, "margin", np.asarray(self.home) - np.asarray(self.away))
        if self.margin is not None:
            way = np.sign(self.margin)
            # A level score may still have a winner, settled by something else.
            if ((way != winner) & (way != 0)).any():
                raise ValueError("a margin and a winner disagree")

    @classmethod
    def of(cls, value) -> "Law":
        """From the home side's chance, from chances of win, draw and loss, or from itself."""
        if isinstance(value, Law):
            return value
        if isinstance(value, Result):
            if value.home is None:
                return cls([value.winner], [1.0])
            return cls([value.winner], [1.0], np.array([value.home]), np.array([value.away]))
        if isinstance(value, Sequence) and not isinstance(value, str):
            if len(value) != 3:
                raise ValueError("give the chances of a home win, a draw and an away win")
            return cls([-1, 0, 1], [float(v) for v in reversed(value)])
        p = float(value)
        if not 0 <= p <= 1:
            raise ValueError("a chance is a number from 0 to 1")
        return cls([-1, 1], [1 - p, p])

    def wins(self) -> float:
        """The home side's chance."""
        return float(self.chance[self.winner > 0].sum())

    def given(self, winner: int) -> "Law":
        """The same game once it is known who wins it."""
        keep = self.winner == winner
        if not self.chance[keep].sum() > 0:
            raise Unsupported("a result was forced that its provider gives no chance")
        cut = lambda held: None if held is None else np.asarray(held)[keep]  # noqa: E731
        share = self.chance[keep] / self.chance[keep].sum()
        return Law(self.winner[keep], share, cut(self.home), cut(self.away), cut(self.margin))

    def pick(self, u: np.ndarray) -> np.ndarray:
        """The outcome each number falls on."""
        # Taken from the top, so that the home side wins exactly when u is at least 1 - p.
        upper = 1 - np.cumsum(self.chance[::-1])[::-1]
        at = np.searchsorted(upper, u, side="right") - 1
        return np.clip(at, 0, len(upper) - 1)


class Provider:
    """What the simulator asks for. Subclass it, or match it."""

    name = "provider"
    assumptions: tuple[str, ...] = ()
    handles: frozenset[str] = frozenset()
    scores = False
    """Whether its outcomes have a margin."""

    def law(self, matchup: Matchup) -> Law:
        raise NotImplementedError

    def chance(self, matchup: Matchup) -> float:
        """The home side's chance of winning, over whatever this provider does not know."""
        return self.law(matchup).wins()

    def to_dict(self) -> dict:
        raise NotImplementedError

    @property
    def id(self) -> str:
        return digest(canonical(self.to_dict()))[:16]

    def refuse(self, matchup: Matchup) -> None:
        """Say that an absence is beyond this provider, where one is asked for."""
        if matchup.missing and MISSING not in self.handles:
            who = sorted(p for held in matchup.missing.values() for p in held)
            raise Unsupported(f"{self.name} does not say what a game is without {', '.join(who)}")


class Matrix(Provider):
    """Chances supplied for each pair, the home team first.

    ``chances[home, away]`` is the home side's chance of winning, or
    three chances for a win, a draw and a loss. ``neutral`` gives the
    same for a game on neither floor, or is ``"average"`` for the mean of
    the two floors. ``decided`` gives a side's chance in a game that may
    not end level, where ``chances`` has draws. A pair nobody gave a
    chance for is refused when it is needed, unless ``default`` is set.
    """

    name = "matrix"

    def __init__(
        self,
        chances: Mapping[tuple[str, str], object],
        *,
        neutral: Mapping[tuple[str, str], object] | str | None = None,
        decided: Mapping[tuple[str, str], float] | None = None,
        default=None,
        note: str = "supplied",
    ):
        plain = lambda held: {pair: Law.of(v) for pair, v in held.items()}  # noqa: E731
        self.chances = plain(chances)
        if isinstance(neutral, str) and neutral != "average":
            raise ValueError('neutral is a mapping, "average" or None')
        self.neutral = neutral if neutral is None or neutral == "average" else plain(neutral)
        self.decided = None if decided is None else plain(decided)
        self.default = None if default is None else Law.of(default)
        self.note = note
        self.assumptions = (
            "each game is independent of every other",
            "a pair's chances stay as supplied for the whole season",
        ) + (("a pair with no chance supplied has the default",) if default is not None else ())

    def law(self, matchup: Matchup) -> Law:
        self.refuse(matchup)
        pair = matchup.home, matchup.away
        whole = any(0 in v.winner for v in self.chances.values())
        if not matchup.level and whole and self.decided is None:
            raise Unsupported("chances of a draw say nothing of who goes through. Supply decided")
        held = self.decided if not matchup.level and whole else self.chances
        if matchup.neutral:
            if self.neutral == "average":
                one, two = self._at(held, pair), self._at(held, pair[::-1])
                if len(one.winner) == len(two.winner):
                    return Law(one.winner, (one.chance + two.chance[::-1]) / 2)
                raise Unsupported(f"the two floors of {pair} have different outcomes")
            if self.neutral is None:
                raise Unsupported(f"no chance is supplied for {pair} on neither floor")
            held = self.neutral
        return self._at(held, pair)

    def _at(self, held, pair) -> Law:
        found = held.get(pair, self.default)
        if found is None:
            raise Unsupported(f"no chance is supplied for {pair[1]} at {pair[0]}")
        return found

    def to_dict(self) -> dict:
        def said(held):
            if held is None or isinstance(held, str):
                return held
            return [[*pair, _plain(law)] for pair, law in sorted(held.items())]

        return {
            "provider": self.name,
            "chances": said(self.chances),
            "neutral": said(self.neutral),
            "decided": said(self.decided),
            "default": None if self.default is None else _plain(self.default),
            "note": self.note,
        }


def _plain(law: Law) -> list:
    return [[int(w), float(p)] for w, p in zip(law.winner, law.chance, strict=True)]


def phi(x):
    return 0.5 * (1 + erf(x / sqrt(2)))


class Strengths(Provider):
    """Points each team is better than an average one, with the points a home floor is worth.

    A game's margin is normal around the difference, with standard
    deviation ``sd``, taken to the next whole point away from zero, so
    nobody draws. The home side wins with exactly the chance the normal
    gives it. With an ``error``, the strengths are not known for sure,
    and each simulated season draws them once, before its first game.
    ``players`` says what a team loses, in points, without each player.
    It is supplied, never worked out here.
    """

    name = "strengths"
    scores = True

    def __init__(
        self,
        rating: Mapping[str, float],
        *,
        home: float,
        sd: float,
        error: Mapping[str, float] | None = None,
        players: Mapping[str, float] | None = None,
        margins: bool = True,
        note: str = "supplied",
    ):
        self.rating = {t: float(v) for t, v in rating.items()}
        self.home, self.sd = float(home), float(sd)
        self.error = None if error is None else {t: float(v) for t, v in error.items()}
        self.players = None if players is None else {p: float(v) for p, v in players.items()}
        self.scores = margins
        self.note = note
        numbers = [*self.rating.values(), self.home, *(self.error or {}).values()]
        if not (np.isfinite(numbers).all() and np.isfinite(self.sd) and self.sd > 0):
            raise ValueError("ratings are finite, and sd is above zero")
        if self.error is not None and (set(self.error) != set(self.rating)):
            raise ValueError("give an error for each rated team")
        if any(v < 0 for v in (self.error or {}).values()):
            raise ValueError("an error is not below zero")
        self.handles = frozenset({MISSING}) if players is not None else frozenset()
        self.assumptions = (
            "each team's strength stays as it is for the rest of the season",
            "each game's margin is independent of every other given the strengths",
        ) + (
            ("the strengths are exactly as given",)
            if error is None
            else ("each season draws the strengths once, from what is known of them",)
        )

    @classmethod
    def learned(cls, season, *, scale: float, home: float, before=(), **more) -> "Strengths":
        """The repository's own rating filter, read off at the season's cutoff.

        ``statseye.strength`` is run over the results settled by then,
        oldest first, with the parameters given here and none fitted.
        ``before`` has earlier seasons to start from. Each game keeps the
        chance the filter itself gives it, and its doubt about a team is
        shared by all that team's games.
        """
        from datetime import timedelta

        from ...core import Scope
        from ...online import Forecast, Key, Question, Resolution
        from ...strength import Rating, Rules, Strength

        model, games = Strength(Rules(scale, home)), 0
        for held in (*before, season):
            if held.cutoff > season.cutoff:
                raise ValueError("a season to start from was read at a later time")
            c = held.competition
            scope = Scope(c.sport, c.key, c.season)
            played = [f for f in held.fixtures if f.status == "settled" and f.starts is not None]
            for f in sorted(played, key=lambda f: (f.starts, f.id)):
                if f.result.margin is None:
                    raise Unsupported(f"{f.id} has no score to learn from")
                key = Key(scope, f.id, "result")
                inputs = {"participants": [f.home, f.away], "neutral": f.neutral}
                q = Question(key, f.starts, model.rules.classes, inputs)
                won = model.rules.classes[-1 if f.result.margin > 0 else 0]
                info = {"margin": f.result.margin}
                end = Resolution(key, f.starts + timedelta(hours=3), won, 1, info)
                model.learn(Forecast(q, model.predict(q), games, "", ""), end)
                games += 1
        c = season.competition
        fresh = Rating(c.season)
        found = {
            t: model.ratings.get((c.sport, c.key, t), fresh).for_season(c.season) for t in c.ids
        }
        return cls(
            {t: r.mean * scale for t, r in found.items()},
            home=home,
            sd=scale,
            error={t: sqrt(r.variance) * scale for t, r in found.items()},
            note=f"statseye.strength filter, scale {scale:g}, home {home:g}, {games} results",
            **more,
        )

    def bonus(self, matchup: Matchup) -> float:
        """Points to the home side that are not either team's strength."""
        self.refuse(matchup)
        edge = 0.0 if matchup.neutral else self.home
        for team, way in ((matchup.home, -1), (matchup.away, 1)):
            for player in matchup.missing.get(team, ()):
                if player not in self.players:
                    raise Unsupported(f"nothing says what {team} loses without {player}")
                edge += way * self.players[player]
        return edge

    def _rated(self, team) -> float:
        if team not in self.rating:
            raise Unsupported(f"no strength is given for {team}")
        return self.rating[team]

    def chance(self, matchup: Matchup) -> float:
        mean = self._rated(matchup.home) - self._rated(matchup.away) + self.bonus(matchup)
        doubt = [(self.error or {}).get(t, 0.0) for t in (matchup.home, matchup.away)]
        return phi(mean / sqrt(self.sd**2 + doubt[0] ** 2 + doubt[1] ** 2))

    def law(self, matchup: Matchup) -> Law:
        if self.error is not None:
            raise Unsupported(
                "the strengths are drawn anew for each season. Set them to list chances"
            )
        mean = self._rated(matchup.home) - self._rated(matchup.away) + self.bonus(matchup)
        won = phi(mean / self.sd)
        if not self.scores:
            return Law.of(won)
        most = int(abs(mean) + 9 * self.sd) + 1
        up = np.array([phi((mean - m) / self.sd) for m in range(most + 1)])
        down = np.array([phi((-mean - m) / self.sd) for m in range(most + 1)])
        # What lies beyond the last whole point goes with it.
        home = np.append(up[:-2] - up[1:-1], up[-2])
        away = np.append(down[:-2] - down[1:-1], down[-2])
        margin = np.concatenate([-np.arange(most, 0, -1), np.arange(1, most + 1)])
        chance = np.maximum(np.concatenate([away[::-1], home]), 0)
        return Law(np.sign(margin), chance / chance.sum(), margin=margin)

    def to_dict(self) -> dict:
        ordered = lambda held: None if held is None else dict(sorted(held.items()))  # noqa: E731
        return {
            "provider": self.name,
            "rating": ordered(self.rating),
            "home": self.home,
            "sd": self.sd,
            "error": ordered(self.error),
            "players": ordered(self.players),
            "margins": self.scores,
            "note": self.note,
        }


class Margins(Provider):
    """Margins for a provider that gives only a winner, around the same chance of winning.

    Each game's margin is normal with standard deviation ``sd`` around
    the mean that gives the home side the chance it was given.
    """

    name = "margins"
    scores = True

    def __init__(self, chances: Provider, *, sd: float):
        if not sd > 0:
            raise ValueError("sd is above zero")
        self.chances, self.sd = chances, float(sd)
        self.handles = chances.handles
        self.assumptions = (
            *chances.assumptions,
            f"margins are normal with standard deviation {sd:g}, which is assumed",
        )

    def law(self, matchup: Matchup) -> Law:
        from .streams import normal

        given = self.chances.law(matchup)
        if 0 in given.winner:
            raise Unsupported("a normal margin leaves no room for a draw")
        p = given.wins()
        if p in (0.0, 1.0):
            return (
                given
                if given.margin is not None
                else Law([1 if p else -1], [1.0], margin=[1 if p else -1])
            )
        edge = float(normal(p)) * self.sd
        return Strengths({"home": edge, "away": 0.0}, home=0.0, sd=self.sd).law(
            Matchup("home", "away", matchup.stage)
        )

    def to_dict(self) -> dict:
        return {"provider": self.name, "sd": self.sd, "chances": self.chances.to_dict()}


class Goals(Provider):
    """Goals for two sides, each a Poisson count of its own, so that games can end level.

    ``attack`` is how many times an average side's goals a team scores,
    and ``concede`` how many times an average side's it lets in. The away
    side of an average game scores ``base`` and the home side ``home``
    times that. The two counts are independent given these. Real scores
    are a little less so, with more low draws than this gives.
    """

    name = "goals"
    scores = True

    def __init__(
        self,
        attack: Mapping[str, float],
        concede: Mapping[str, float],
        *,
        base: float,
        home: float,
        note: str = "supplied",
    ):
        self.attack = {t: float(v) for t, v in attack.items()}
        self.concede = {t: float(v) for t, v in concede.items()}
        self.base, self.home, self.note = float(base), float(home), note
        numbers = [*self.attack.values(), *self.concede.values(), self.base, self.home]
        if set(self.attack) != set(self.concede):
            raise ValueError("give each team an attack and what it concedes")
        if not (np.isfinite(numbers).all() and min(numbers) > 0):
            raise ValueError("every rate is above zero")
        self.assumptions = (
            "each team's rates stay as they are for the rest of the season",
            "the two sides' goals are independent Poisson counts given their rates",
            "the rates are exactly as given",
        )

    def rates(self, matchup: Matchup) -> tuple[float, float]:
        """Goals the home and the away side score on average."""
        self.refuse(matchup)
        for team in (matchup.home, matchup.away):
            if team not in self.attack:
                raise Unsupported(f"no rates are given for {team}")
        edge = 1.0 if matchup.neutral else self.home
        return (
            self.base * edge * self.attack[matchup.home] * self.concede[matchup.away],
            self.base * self.attack[matchup.away] * self.concede[matchup.home],
        )

    def policy(self, matchup: Matchup):
        """The same match a minute at a time, with at most one goal in each.

        Its chances are close to these and not equal to them, since a
        Poisson count may put two goals in one minute.
        """
        from ..trajectory import Minutes

        return Minutes(*self.rates(matchup), note=self.note)

    def law(self, matchup: Matchup) -> Law:
        if not matchup.level:
            raise Unsupported(
                "goals in normal time do not say who goes through. Nothing here plays extra time"
            )
        found = []
        for rate in self.rates(matchup):
            chance, k = [exp(-rate)], 0
            # Until what is left out is too little to matter. It goes with the last count.
            while k < rate or chance[-1] > 1e-12:
                k += 1
                chance.append(chance[-1] * rate / k)
            chance[-1] += max(0.0, 1 - fsum(chance))
            found.append(np.array(chance))
        one, two = found
        home, away = (held.ravel() for held in np.indices((len(one), len(two))))
        order = np.lexsort((home, home - away))
        home, away = home[order], away[order]
        chance = one[home] * two[away]
        return Law(np.sign(home - away), chance / chance.sum(), home, away)

    def to_dict(self) -> dict:
        return {
            "provider": self.name,
            "attack": dict(sorted(self.attack.items())),
            "concede": dict(sorted(self.concede.items())),
            "base": self.base,
            "home": self.home,
            "note": self.note,
        }


__all__ = ["MISSING", "Goals", "Law", "Margins", "Matchup", "Matrix", "Provider", "Strengths"]
