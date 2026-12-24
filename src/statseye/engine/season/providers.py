"""Who gives the chances of each game, real or imagined, from inputs fixed at the cutoff.

A provider answers for any two teams on either floor, also a pair with
no game between them on the schedule, since a later round may bring one.
It holds its inputs, says what it assumes and never sees a result the
simulator made. Games are independent given what it holds. ``Strengths``
can also draw each team's strength once per season, and then the games
of one team rise and fall together.
"""

from collections.abc import Iterable, Mapping, Sequence
from copy import copy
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


def _scored(held) -> tuple[list[tuple], int]:
    """A season's results to learn strengths from, oldest first, each as a fixture and by how
    much its home side won. With them, how many walkovers were left out.

    Nobody played in a walkover, so it tells nothing. Where the loser could not go on, the score
    may have it ahead or level. It lost all the same, so that counts as the narrowest win.
    """
    found, walkovers = [], 0
    played = [f for f in held.fixtures if f.status == "settled" and f.starts is not None]
    for f in sorted(played, key=lambda f: (f.starts, f.id)):
        r = f.result
        if r.how == "walkover":
            walkovers += 1
            continue
        if r.margin is None:
            raise Unsupported(f"{f.id} has no score to learn from")
        found.append((f, r.winner if r.how and r.margin * r.winner < 1 else r.margin))
    return found, walkovers


def _left_out(walkovers: int) -> str:
    """What a note adds, and nothing where there was no walkover."""
    if not walkovers:
        return ""
    return f", {walkovers} {'walkover' if walkovers == 1 else 'walkovers'} left out"


MOST = 30_000
"""The largest margin a season keeps room for."""


def _whole(value, what: str) -> np.ndarray:
    """Whole numbers as given. One that is not is refused and never cut to one."""
    held = np.array(value)
    if held.dtype.kind not in "iu":
        as_float = held.astype(float)
        if not (np.isfinite(as_float).all() and (as_float == np.floor(as_float)).all()):
            raise ValueError(f"{what} is a whole number")
    return held.astype(np.int64)


@dataclass(frozen=True)
class Law:
    """Every way a game can end and the chance of each, from the away side's best up.

    The order matters: one number between 0 and 1 picks the outcome, so a
    game whose home side gets better keeps that number and moves only
    towards the home side. An ending with no chance is left out, so two
    laws that say the same are the same.
    """

    winner: np.ndarray
    chance: np.ndarray
    home: np.ndarray | None = None
    away: np.ndarray | None = None
    margin: np.ndarray | None = None

    def __post_init__(self):
        winner = _whole(self.winner, "a winner")
        chance = np.array(self.chance, float)
        if winner.ndim != 1 or winner.shape != chance.shape or not len(winner):
            raise ValueError("give one chance for each outcome")
        if not (np.isfinite(chance).all() and (chance >= 0).all()):
            raise ValueError("a chance is a number from 0 to 1")
        if abs(chance.sum() - 1) > 1e-9:
            raise ValueError("the chances of a game add up to 1")
        if (np.diff(winner) < 0).any():
            raise ValueError("outcomes go from the away side's win to the home side's")
        if not np.isin(winner, (-1, 0, 1)).all():
            raise ValueError("a winner is 1, 0 or -1, from the home side")
        if (self.home is None) != (self.away is None):
            raise ValueError("give both scores or neither")
        held = {"winner": winner.astype(np.int8), "chance": chance / chance.sum()}
        for name in ("home", "away", "margin"):
            value = getattr(self, name)
            held[name] = None if value is None else _whole(value, f"a {name} score")
            if value is not None and held[name].shape != winner.shape:
                raise ValueError("give one score for each outcome")
        if held["home"] is not None:
            if min(held["home"].min(), held["away"].min()) < 0:
                raise ValueError("a score is not below zero")
            gap = held["home"] - held["away"]
            if held["margin"] is not None and (gap != held["margin"]).any():
                raise ValueError("a margin is the home score less the away score")
            held["margin"] = gap
        if held["margin"] is not None:
            if np.abs(held["margin"]).max() > MOST:
                raise ValueError(f"a margin is no more than {MOST:,}")
            way = np.sign(held["margin"])
            # A level score may still have a winner, settled by something else.
            if ((way != winner) & (way != 0)).any():
                raise ValueError("a margin and a winner disagree")
        some = chance > 0
        for name, value in held.items():
            if value is not None:
                # Nobody can change a law after something was worked out from it.
                value = value[some]
                value.setflags(write=False)
            object.__setattr__(self, name, value)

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

    @property
    def level(self) -> bool:
        """Whether the game may end level."""
        return bool((self.winner == 0).any())

    def turned(self) -> "Law":
        """The same game from the other side."""
        cut = lambda held, way=1: None if held is None else way * held[::-1]  # noqa: E731
        return Law(
            cut(self.winner, -1), cut(self.chance), cut(self.away), cut(self.home),
            cut(self.margin, -1),
        )  # fmt: skip

    def to_dict(self) -> dict:
        """Everything it says, so that two laws with one name are one law."""
        plain = lambda held: None if held is None else held.tolist()  # noqa: E731
        return {
            name: plain(getattr(self, name))
            for name in ("winner", "chance", "margin", "home", "away")
        }

    def apart(self, other: "Law") -> float:
        """The most the chance of any ending differs, in everything this one tells of it.

        One where the other says less: no ending of this one's can be checked.
        """
        kinds = {1: "winner", 2: "margin", 3: "home"}
        depth = 3 if self.home is not None else 2 if self.margin is not None else 1
        if getattr(other, kinds[depth]) is None:
            return 1.0
        held: dict[tuple, float] = {}
        for law, way in ((self, 1), (other, -1)):
            names = [n for n in ("winner", "margin", "home")[:depth]]
            for *key, p in zip(*(getattr(law, n).tolist() for n in names), law.chance, strict=True):
                held[tuple(key)] = held.get(tuple(key), 0.0) + way * float(p)
        return max(abs(v) for v in held.values())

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


def mix(parts: Iterable[tuple[float, Law]]) -> Law:
    """One law from several, each with its share."""
    held: dict[tuple, float] = {}
    for share, law in parts:
        blank = [None] * len(law.winner)
        columns = [blank if c is None else c.tolist() for c in (law.margin, law.home, law.away)]
        for winner, chance, *score in zip(law.winner.tolist(), law.chance, *columns, strict=True):
            held[winner, *score] = held.get((winner, *score), 0.0) + share * chance
    # Where some of the laws say less than the others, all are read for what they share.
    known = min(sum(v is not None for v in key) for key in held)
    if any(sum(v is not None for v in key) > known for key in held):
        bare: dict[tuple, float] = {}
        for key, chance in held.items():
            key = (*key[:2], None, None) if known == 2 else (key[0], None, None, None)
            bare[key] = bare.get(key, 0.0) + chance
        held = bare
    order = sorted(held, key=lambda k: tuple(-1 if v is None else v for v in k))
    columns = list(zip(*order, strict=True))
    margin, home, away = (None if None in c else np.array(c) for c in columns[1:])
    chance = np.array([held[k] for k in order])
    return Law(np.array(columns[0]), chance / chance.sum(), home, away, margin)


class Provider:
    """What the simulator asks for. Subclass it, or match it."""

    name = "provider"
    assumptions: tuple[str, ...] = ()
    handles: frozenset[str] = frozenset()
    scores = False
    """Whether its outcomes have a margin."""
    unit: str | None = None
    """What somebody is worth to a team is told in, a game: points, or goals. None where this
    provider has no place for it."""
    alone = False
    """Whether a side is one player, so that nobody can be missing from it."""
    players: Mapping[str, float] | None = None
    """What a team loses without each player. It is supplied, never worked out."""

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

    def without(self, worth: Mapping[str, float]) -> "Provider":
        """The same chances, told what a team is worse by in every game one of these players is
        out of. Below nothing is for somebody who is back, and whom the chances were made without.

        This is an assumption of whoever says it. Nothing here works out what anybody is worth.
        """
        if self.unit is None:
            raise Unsupported(
                "a side is one player here. Take them out of the draw instead" if self.alone else
                f"{self.name} has no place for what somebody is worth to a team"
            )  # fmt: skip
        worth = {p: float(v) for p, v in worth.items()}
        if not np.isfinite([*worth.values(), 0.0]).all():
            raise ValueError("what somebody is worth is a number")
        made = copy(self)
        made.players = {**(self.players or {}), **worth}
        made.handles = self.handles | {MISSING}
        return made

    def lost(self, matchup: Matchup, team: str) -> float:
        """What a team is worse by in a game, without everybody it has to do without."""
        out = matchup.missing.get(team, ())
        for player in out:
            if player not in (self.players or {}):
                raise Unsupported(f"nothing says what {team} loses without {player}")
        return fsum(self.players[p] for p in out)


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
        whole = any(v.level for v in self.chances.values())
        if not matchup.level and whole and self.decided is None:
            raise Unsupported("chances of a draw say nothing of who goes through. Supply decided")
        held = self.decided if not matchup.level and whole else self.chances
        if matchup.neutral:
            if self.neutral == "average":
                one, two = self._at(held, pair), self._at(held, pair[::-1])
                return mix([(0.5, one), (0.5, two.turned())])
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
            return [[*pair, held[pair].to_dict()] for pair in sorted(held)]

        return {
            "provider": self.name,
            "chances": said(self.chances),
            "neutral": said(self.neutral),
            "decided": said(self.decided),
            "default": None if self.default is None else self.default.to_dict(),
            "note": self.note,
        }


def phi(x):
    return 0.5 * (1 + erf(x / sqrt(2)))


class Strengths(Provider):
    """Points each team is better than an average one, with the points a home floor is worth.

    A game's margin is normal around the difference, with standard
    deviation ``sd``, taken to the next whole point away from zero, so
    nobody draws. The home side wins with exactly the chance the normal
    gives it. With an ``error``, the strengths are not known for sure,
    and each simulated season draws them once, before its first game.
    With a ``pace``, a team's strength also moves from each of its games
    to its next, by a normal step of that many points, and stays where
    the table's last game left it for the knockout rounds. Only a game
    that is the next one of both its sides is played with the strengths
    as they were drawn. Where one side has played since, it has moved.
    So with a pace ``chance`` is refused: what it is depends on which
    games come before, and that is counted from the simulated seasons.
    ``players`` says what a team loses, in points, without each player.
    It is supplied, never worked out here.
    """

    name = "strengths"
    scores = True
    unit = "points"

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
        pace: float | None = None,
    ):
        self.rating = {t: float(v) for t, v in rating.items()}
        self.pace = None if pace is None else float(pace)
        if self.pace is not None and not (np.isfinite(self.pace) and self.pace >= 0):
            raise ValueError("a pace is finite and not below zero")
        if self.pace is not None and error is None:
            raise ValueError("strengths that move are drawn for each season. Give an error too")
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
            "each team's strength stays as it is for the rest of the season"
            if self.pace is None
            else "each team's strength moves by a step of its own from each of its games to its "
            "next, as likely up as down, and no result moves it",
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
        shared by all that team's games. A walkover is left out, and the
        note says how many were. Where the loser could not go on, a score
        that has it ahead or level is taken as the narrowest win for the
        other side.
        """
        from datetime import timedelta

        from ...core import Scope
        from ...online import Forecast, Key, Question, Resolution
        from ...strength import Rating, Rules, Strength

        model, games, skipped = Strength(Rules(scale, home)), 0, 0
        for held in (*before, season):
            if held.cutoff > season.cutoff:
                raise ValueError("a season to start from was read at a later time")
            c = held.competition
            scope = Scope(c.sport, c.key, c.season)
            played, walkovers = _scored(held)
            skipped += walkovers
            for f, margin in played:
                key = Key(scope, f.id, "result")
                inputs = {"participants": [f.home, f.away], "neutral": f.neutral}
                q = Question(key, f.starts, model.rules.classes, inputs)
                won = model.rules.classes[-1 if margin > 0 else 0]
                info = {"margin": margin}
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
            note=f"statseye.strength filter, scale {scale:g}, home {home:g}, {games} results"
            f"{_left_out(skipped)}",
            **more,
        )

    @classmethod
    def skilled(cls, model, sides: Mapping[str, Mapping[str, float]], *, doubt: bool = True,
                wider=None, note: str | None = None, **more) -> "Strengths":  # fmt: skip
        """From a strength filter (``statseye.skill``) as it stands, for sides as given.

        ``sides`` has the named parts of each team, such as the players it is expected to play
        with for the rest of the season. Each team's doubt is that about its strength beside an
        average team's, as what all teams share decides no game. Seasons draw it once. The filter
        tells that doubt too small. ``wider`` puts it right by what past games showed
        (``statseye.doubt.learn``), and takes from the luck of a game what it adds.
        """
        if model.settings.draws:
            raise Unsupported("strengths give no draws, and these settings have them")
        teams = sorted(sides)
        mean, cov = model.joint([sides[t] for t in teams])
        beside = np.eye(len(teams)) - 1 / len(teams)
        spread = np.sqrt(np.maximum(0.0, np.diag(beside @ cov @ beside)))
        sd = model.luck
        if wider is not None and doubt:
            spread, sd = spread * wider.times, wider.luck(sd)
        return cls(
            dict(zip(teams, map(float, mean - mean.mean()), strict=True)),
            home=model.home[0], sd=sd,
            error=dict(zip(teams, map(float, spread), strict=True)) if doubt else None,
            note=note or f"statseye.skill, {model.games:,} results",
            **more,
        )  # fmt: skip

    @classmethod
    def fitted(cls, season, settings, *, before=(), **more) -> "Strengths":
        """From the results settled by the season's cutoff alone, by ``statseye.skill``.

        Nothing is needed but scores, so it serves any competition in which a margin says who
        won. ``before`` has earlier seasons to start from. Walkovers and games the loser could
        not go on with are taken as in ``learned``.
        """
        from ...skill import Contest, Skill

        model, skipped = Skill(settings), 0
        for held in (*before, season):
            if held.cutoff > season.cutoff:
                raise ValueError("a season to start from was read at a later time")
            played, walkovers = _scored(held)
            skipped += walkovers
            for f, margin in played:
                model.learn(
                    Contest(f.id, f.starts.timestamp(), held.competition.season,
                            {f"team:{f.home}": 1.0}, {f"team:{f.away}": 1.0}, bool(f.neutral)),
                    float(margin),
                )  # fmt: skip
        model.move(season.cutoff.timestamp(), season.competition.season)
        if skipped and not more.get("note"):
            more["note"] = f"statseye.skill, {model.games:,} results{_left_out(skipped)}"
        return cls.skilled(model, {t: {f"team:{t}": 1.0} for t in season.competition.ids}, **more)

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
        if self.pace:
            raise Unsupported(
                "the strengths move from game to game, so the chance of a game depends on how "
                "many each side plays before it. Count it from the simulated seasons"
            )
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
            # Only where there is one, so a forecast without it is named as it always was.
            **({} if self.pace is None else {"pace": self.pace}),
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
        if given.level:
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
    are a little less so, with more low draws than this gives. What a
    team loses without a player is taken from what it scores, as so many
    goals a game against an average side.
    """

    name = "goals"
    scores = True
    unit = "goals"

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
        home, away = (self._attack(matchup, t) for t in (matchup.home, matchup.away))
        return (
            self.base * edge * home * self.concede[matchup.away],
            self.base * away * self.concede[matchup.home],
        )

    def _attack(self, matchup: Matchup, team: str) -> float:
        lost = self.lost(matchup, team)
        if not lost:
            return self.attack[team]
        left = self.attack[team] - lost / (self.base * (1 + self.home) / 2)
        if left <= 0:
            raise Unsupported(f"{team} would score nothing at all without so much")
        return left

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
            **({} if self.players is None else {"players": dict(sorted(self.players.items()))}),
        }


__all__ = [
    "MISSING", "Goals", "Law", "Margins", "Matchup", "Matrix", "Provider", "Strengths", "mix",
]  # fmt: skip
