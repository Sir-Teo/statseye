"""Every answer about how a season may end, read from one set of simulated seasons.

    future = season.simulate(draws=100_000, seed=42, provider=strengths)
    cle = future.team("CLE")
    future.probability((cle.wins >= 50) & cle.makes_playoffs)
    future.given(cle.seed <= 4).probability(cle.champion)

Two questions asked of one ``SeasonFuture`` can never contradict each
other, because the same seasons answer both. A season whose order some
tie leaves open, with no rule left to break it, has no seeds for the
teams in it and no bracket. Such seasons are counted and kept apart.
"""

import hashlib
from collections.abc import Mapping
from datetime import date
from functools import cached_property
from math import fsum, sqrt
from typing import NamedTuple
from zoneinfo import ZoneInfo

import numpy as np

from ...core import canonical, digest
from ..future import Distribution, Unsupported
from ..query import Event, Quantity
from .bracket import Bye, Seed
from .path import Path
from .simulate import Plan, check, gather, merge, run

Z = 1.959963984540054


class Chance(NamedTuple):
    """A probability, how precisely it was computed, and what was left out of it.

    ``probability`` is over the seasons where the question has an answer.
    ``unresolved`` is the share where it has none, because a tie stands,
    and ``low`` and ``high`` are what the probability could be over all
    of them. ``standard_error`` is the error of sampling alone. It says
    nothing of whether the chances supplied were right.
    """

    probability: float
    standard_error: float
    successes: int | None
    draws: int | None
    unresolved: float
    low: float
    high: float
    exact: bool

    @property
    def interval(self) -> tuple[float, float]:
        """The 95% Wilson interval for sampling error. Never of no width when nothing was seen."""
        if self.exact:
            return self.probability, self.probability
        n, p = self.draws, self.probability
        mid, wide = p + Z * Z / (2 * n), Z * sqrt(p * (1 - p) / n + Z * Z / (4 * n * n))
        whole = 1 + Z * Z / n
        return max(0.0, (mid - wide) / whole), min(1.0, (mid + wide) / whole)

    def __str__(self):
        if self.exact:
            text = f"{self.probability:.4f} exactly"
        else:
            low, high = self.interval
            text = f"{self.probability:.4f} (95% {low:.4f} to {high:.4f}, {self.draws:,} draws)"
        if self.unresolved:
            text += f", {self.unresolved:.2%} of seasons left open by a tie"
        return text


class Mean(NamedTuple):
    value: float
    standard_error: float
    draws: int | None
    unresolved: float
    exact: bool


class Meeting(NamedTuple):
    """Two teams meeting in the postseason."""

    chance: Chance
    """That they meet."""
    first: float | None
    """The first team's chance to go through, given that they do."""
    games: float | None
    """How many games it takes them, on average."""


class Asked(Quantity):
    """A quantity that knows which future it was asked of."""

    __slots__ = ("future",)

    @classmethod
    def about(cls, future, key, label, family):
        found = cls.column(key, label=label, family=family)
        found.future = future
        return found

    def distribution(self) -> Distribution:
        return self.future.distribution(self)

    def mean(self) -> float:
        return self.future.mean(self).value

    def quantiles(self, levels) -> list[float]:
        held = self.distribution()
        return [held.quantile(q) for q in levels]


class TeamOutlook:
    """One team's side of a season to come. Combine its parts into questions."""

    def __init__(self, future: "SeasonFuture", team):
        self.future, self.id, self.name = future, team.id, team.name

    def _count(self, what: str) -> Asked:
        return Asked.about(self.future, ("team", self.id, what), f"{self.name} {what}", what)

    def _is(self, what: str, label: str) -> Event:
        key = ("team", self.id, what)
        return Event(f"{self.name} {label}", {key}, lambda c: c[key] == 1, family=label)

    @property
    def wins(self):
        return self._count("wins")

    @property
    def losses(self):
        return self._count("losses")

    @property
    def draws(self):
        return self._count("draws")

    @property
    def points(self):
        """Points in the table, where the competition orders it by them."""
        return self._count("points")

    @property
    def margin(self):
        """Points scored less points conceded over the regular stage."""
        return self._count("margin")

    @property
    def seed(self):
        """Its place in its group, from 1."""
        return self._count("seed")

    @property
    def makes_playoffs(self) -> Event:
        """Plays in the round that makes up the field, whether by its place or through a play-in."""
        return self.reaches(self.future.bracket.field)

    @property
    def qualifies_directly(self) -> Event:
        """Has a place in the field by its seed alone."""
        self.future.bracket  # noqa: B018
        return self._is("direct", "qualifies directly")

    @property
    def champion(self) -> Event:
        """Wins the bracket, or the table where its first place is the title."""
        if self.future.plan.bracket is None and "champion" in self.future.competition.places:
            return self.finishes("champion")
        self.future.bracket  # noqa: B018
        return self._is("champion", "is champion")

    def finishes(self, places: str) -> Event:
        """Ends in some of the table's places, by what the competition calls them."""
        known = self.future.competition.places
        if places not in known:
            raise Unsupported(f"no places are called {places!r}. Known: {list(known)}")
        return self._is(f"place:{places}", f"finishes {places}")

    def reaches(self, round: str) -> Event:
        """Plays in a round."""
        if round not in self.future.bracket.rounds:
            raise Unsupported(f"no round {round!r}. Known: {list(self.future.bracket.rounds)}")
        return self._is(f"in:{round}", f"plays in {round}")

    def wins_by(self, day) -> Asked:
        """Games it wins in the table by the end of a day, the competition's own: those it has
        won already, and those still to come that start on or before that day."""
        return self._by("wins", day)

    def losses_by(self, day) -> Asked:
        """Games it loses in the table by the end of a day. See ``wins_by``."""
        return self._by("losses", day)

    def draws_by(self, day) -> Asked:
        """Games it draws in the table by the end of a day. See ``wins_by``."""
        return self._by("draws", day)

    def points_by(self, day) -> Asked:
        """Points in the table by the end of a day, where the competition orders it by them."""
        return self._by("points", day)

    def _by(self, what: str, day) -> Asked:
        future = self.future
        if what == "points" and future.competition.points is None:
            raise Unsupported("this competition's table is not ordered by points")
        try:
            day = date.fromisoformat(str(day))
        except ValueError:
            raise Unsupported(f"{str(day)!r} is not a day: write one as 2026-11-12") from None
        zone = ZoneInfo(future.competition.zone)
        known = future.season.cutoff.astimezone(zone).date()
        if day < known:
            raise Unsupported(f"{day} is before {known}, the day of the cutoff: what had happened by "
                              "then is on record, not to come")  # fmt: skip
        for g in future.plan.games:
            if self.id in g.sides and g.starts is None:
                raise Unsupported(f"{g.id} has no start time, so whether it is played by {day} is "
                                  "not known")  # fmt: skip
        key = ("team", self.id, f"{what}@{day.isoformat()}")
        return Asked.about(future, key, f"{self.name} {what} by {day}", what)

    def next_games(self, count: int) -> tuple:
        """Its next games of the table still to come, in the order they start. One under way is
        the first of them, since its result is still to come."""
        if type(count) is not int or count < 1:
            raise ValueError("how many games: a whole number above zero")
        left = [f for f in self.future.season.remaining if self.id in f.sides]
        for f in left:
            # Without its time there is no telling which games come before it.
            if f.starts is None or f.status == "unresolved" or (
                f.status == "postponed" and f.starts <= self.future.season.cutoff
            ):  # fmt: skip
                why = "has no result on record" if f.status == "unresolved" else "has no start time"
                raise Unsupported(f"{f.id} {why}, so which games of {self.name} come next is not "
                                  "known")  # fmt: skip
        if len(left) < count:
            games = "1 game" if len(left) == 1 else f"{len(left)} games"
            raise Unsupported(f"{self.name} has {games} of the table left, not {count}")
        return tuple(left[:count])

    def wins_next(self, count: int) -> Asked:
        """How many of its next games of the table it wins. See ``next_games``."""
        return self._next("wins", count)

    def losses_next(self, count: int) -> Asked:
        """How many of its next games of the table it loses."""
        return self._next("losses", count)

    def draws_next(self, count: int) -> Asked:
        """How many of its next games of the table it draws."""
        return self._next("draws", count)

    def points_next(self, count: int) -> Asked:
        """Points from its next games of the table, where the competition orders it by them."""
        return self._next("points", count)

    def games_left(self) -> tuple:
        """Its games of the table still to finish, one under way among them, by when they start."""
        season = self.future.season
        return tuple(f for f in season.remaining if self.id in f.sides and f.id in
                     self.future._place)  # fmt: skip

    def wins_left(self) -> Asked:
        """How many more games of the table it wins: none of those it has won already. With what
        it has, this is ``wins``."""
        return self._over("wins", self.games_left())

    def losses_left(self) -> Asked:
        """How many more games of the table it loses. See ``wins_left``."""
        return self._over("losses", self.games_left())

    def draws_left(self) -> Asked:
        """How many more games of the table it draws. See ``wins_left``."""
        return self._over("draws", self.games_left())

    def points_left(self) -> Asked:
        """How many more points it takes in the table, where that is ordered by them."""
        return self._over("points", self.games_left())

    def _next(self, what: str, count: int) -> Asked:
        return self._over(what, self.next_games(count))

    def _over(self, what: str, over: tuple) -> Asked:
        """Counted over those very games: asked of a season with a game moved, they are the same
        ones still, and of one with a game called off there is no answer."""
        worth = {"wins": (1, 0, 0), "draws": (0, 1, 0), "losses": (0, 0, 1),
                 "points": self.future.competition.points}[what]  # fmt: skip
        if worth is None:
            raise Unsupported("this competition's table is not ordered by points")
        games = [(("fixture", f.id), 1 if f.home == self.id else -1) for f in over]
        rows = self.future.rows

        def total(columns):
            found = 0 if games else np.zeros(rows, int)
            for key, side in games:
                out = columns[key].astype(int) * side
                found = found + np.choose(out + 1, (worth[2], worth[1], worth[0]))
            return found

        label = f"{self.name} {what} over {', '.join(k[1] for k, _ in games) or 'no game'}"
        found = Asked(label, {k for k, _ in games}, total, family=what)
        found.future = self.future
        return found

    def games_in(self, round: str) -> Asked:
        """Games it plays in a round, those played already among them: 0 where it is not in it,
        or goes through it without a game."""
        return self._round("games", round, "games in")

    def games_won_in(self, round: str) -> Asked:
        """Games it wins in a round, those won already among them: 0 where it is not in it."""
        return self._round("won", round, "games won in")

    def _round(self, what: str, round: str, label: str) -> Asked:
        if round not in self.future.bracket.rounds:
            raise Unsupported(f"no round {round!r}. Known: {list(self.future.bracket.rounds)}")
        key = ("team", self.id, f"{what}:{round}")
        return Asked.about(self.future, key, f"{self.name} {label} {round}", what)

    def seed_distribution(self) -> dict[int, float]:
        """The chance of each place, over the seasons where it has one."""
        held = self.seed.distribution()
        return {int(v): float(p) for v, p in zip(held.values, held.probabilities, strict=True)}

    def __repr__(self):
        return f"TeamOutlook({self.name})"


class _Columns(Mapping):
    """The simulated seasons as named columns, each made when first asked for."""

    def __init__(self, future):
        self.future, self._made = future, {}

    def __getitem__(self, key):
        if key not in self._made:
            self._made[key] = self.future._column(key)
        return self._made[key]

    def __iter__(self):
        return iter(self._made)

    def __len__(self):
        return len(self._made)


class SeasonFuture:
    """The distribution of everything a season still holds. Make one with ``Season.simulate``."""

    def __init__(
        self, plan: Plan, held: dict, *, draws, conditions: tuple[Event, ...] = (), kept=None,
        batch, workers,
    ):  # fmt: skip
        self.plan, self.season, self.provider = plan, plan.season, plan.provider
        self.competition, self.seed = plan.season.competition, plan.seed
        self._held, self.draws = held, draws
        self.learned: tuple[Event, ...] = tuple(conditions)
        """What was learned of the season, in the order it was. ``given`` adds to it."""
        self.conditions: tuple[str, ...] = tuple(e.label for e in self.learned)
        self._kept = kept
        """Which rows a condition kept, or None for all."""
        self._batch, self._workers = batch, workers
        self.columns = _Columns(self)

    @classmethod
    def made(cls, plan, draws, *, exact, batch, workers) -> "SeasonFuture":
        if exact:
            plan.warm()
            held, draws = run(plan, 0, 1, exact=True), None
        else:
            if type(draws) is not int or draws < 1:
                raise ValueError("draws is a whole number above zero")
            if batch < 1 or workers < 1:
                raise ValueError("batch and workers are at least one")
            held = gather(plan, 0, draws, batch=batch, workers=workers)
        check(plan, held)
        return cls(plan, held, draws=draws, batch=batch, workers=workers)

    def extend(self, draws: int) -> "SeasonFuture":
        """The same seasons and more after them, up to ``draws`` in all."""
        if self.exact or self.conditions:
            raise Unsupported("only a whole sample can be extended")
        if draws < self.draws:
            raise ValueError(f"{self.draws} draws are already made")
        if draws == self.draws:
            return self
        more = gather(
            self.plan, self.draws, draws - self.draws, batch=self._batch, workers=self._workers
        )
        held = merge([self._held, more])
        return SeasonFuture(self.plan, held, draws=draws, batch=self._batch, workers=self._workers)

    @property
    def exact(self) -> bool:
        return self._held["weight"] is not None

    @cached_property
    def id(self) -> str:
        """Names this answer by what it was made from, and not by when or how fast."""
        body = [self.plan.id, "exact" if self.exact else self.draws, list(self.conditions)]
        if self._kept is not None:
            # A condition is what it keeps. Two may be called the same.
            body.append(hashlib.sha256(np.packbits(self._kept).tobytes()).hexdigest())
        return digest(canonical(body))

    @property
    def bracket(self):
        if self.plan.bracket is None:
            raise Unsupported(self.competition.capabilities()["postseason"]["why"])
        return self.plan.bracket

    def __repr__(self):
        made = "every outcome" if self.exact else f"{self.draws:,} draws"
        given = f", given {' and '.join(self.conditions)}" if self.conditions else ""
        c = self.competition
        return f"SeasonFuture({c.key} {c.season}, {made}{given}, {self.id[:12]})"

    # What each season holds.

    @property
    def rows(self) -> int:
        return len(self._held["wins"])

    def _column(self, key):
        held, at = self._held, self.plan.at
        if key[0] == "team":
            _, team, what = key
            i = at[team]
            if "@" in what:
                what, day = what.split("@")
                return self._by(team, what, date.fromisoformat(day))
            if what == "wins":
                return held["wins"][:, i]
            if what == "draws":
                return held["drew"][:, i]
            if what in ("losses", "points"):
                wins, drew = held["wins"][:, i].astype(int), held["drew"][:, i].astype(int)
                lost = self._owed[i] - wins - drew
                if what == "losses":
                    return lost
                if self.competition.points is None:
                    raise Unsupported("this competition's table is not ordered by points")
                worth = self.competition.points
                return wins * worth[0] + drew * worth[1] + lost * worth[2]
            if what == "margin":
                if "margin" not in held:
                    raise Unsupported(f"{self.provider.name} and the results give no margins")
                return held["margin"][:, i]
            if what == "seed":
                if "seed" not in held:
                    raise Unsupported(self.competition.capabilities()["ranking"]["why"])
                return held["seed"][:, i]
            if what.startswith("place:"):
                return self._zone(team, what[6:])[0]
            self.bracket  # noqa: B018
            if what == "champion":
                return (held["winner"][:, -1] == i).astype(np.int8)
            if what == "direct":
                found = np.zeros(self.rows, bool)
                for t, tie in enumerate(self.bracket.ties):
                    if tie.round == self.bracket.field:
                        for name, side in (("a", tie.a), ("b", tie.b)):
                            if isinstance(side, Seed):
                                found |= held[name][:, t] == i
                return found.astype(np.int8)
            if what.startswith("in:"):
                ties = self._in(what[3:])
                found = (held["a"][:, ties] == i) | (held["b"][:, ties] == i)
                return found.any(1).astype(np.int8)
            if what.startswith("games:"):
                found = np.zeros(self.rows, int)
                for t in self._in(what[6:]):
                    here = (held["a"][:, t] == i) | (held["b"][:, t] == i)
                    found += np.where(here, held["length"][:, t], 0)
                return found
            if what.startswith("won:"):
                ties = self._in(what[4:])
                return (held["won_by"][:, ties, :] == i + 1).sum((1, 2))
        if key[0] == "fixture":
            if key[1] in self._place:
                return self._outcome(self._place[key[1]])
            return self._knockout(key[1])
        if key[0] == "tie":
            t = [tie.key for tie in self.bracket.ties].index(key[1])
            return held[key[2]][:, t]
        raise KeyError(key)

    def _zone(self, team: str, name: str) -> tuple[np.ndarray, np.ndarray]:
        """Whether a team ends in some places, and where a tie leaves that open.

        Level teams share all the places of their tie. Where every one of
        those means the same, the tie does not matter.
        """
        at, held = self.plan.at, self._held
        groups = self.competition.groups(self.competition.ranking.level)
        mates = next(g for g in groups.values() if team in g)
        seed = held["seed"][:, at[team]].astype(int)
        level = held["seed"][:, [at[t] for t in mates]] == seed[:, None]
        size = np.where(held["tied"][:, at[team]], level.sum(1), 1)
        inside = np.zeros(len(mates) + 2, int)
        inside[list(self.competition.places[name])] = 1
        # How many of the places seed to seed + size - 1 are among them.
        sums = np.concatenate([[0], np.cumsum(inside)])
        count = sums[seed + size] - sums[seed]
        return (count == size).astype(np.int8), (count > 0) & (count < size)

    def _in(self, round: str) -> list[int]:
        return [t for t, tie in enumerate(self.bracket.ties) if tie.round == round]

    def _by(self, team: str, what: str, day: date) -> np.ndarray:
        """A team's wins, draws, losses or points in the table by the end of a day."""
        zone, now = ZoneInfo(self.competition.zone), self._now[team]
        won = np.full(self.rows, now.won)
        drew, lost = np.full(self.rows, now.drew), np.full(self.rows, now.lost)
        for k, g in enumerate(self.plan.games):
            if team not in g.sides or g.starts.astimezone(zone).date() > day:
                continue
            out = self._outcome(k).astype(int) * (1 if team == g.home else -1)
            won, drew, lost = won + (out == 1), drew + (out == 0), lost + (out == -1)
        if what == "points":
            worth = self.competition.points
            return won * worth[0] + drew * worth[1] + lost * worth[2]
        return {"wins": won, "draws": drew, "losses": lost}[what]

    @cached_property
    def _owed(self) -> np.ndarray:
        played = np.zeros(len(self.plan.teams), int)
        for f in (*self.season.settled, *self.plan.games):
            for side in f.sides:
                played[self.plan.at[side]] += 1
        return played

    @cached_property
    def _place(self) -> dict[str, int]:
        return {f.id: k for k, f in enumerate(self.plan.games)}

    @cached_property
    def _knocked(self) -> dict[str, tuple[list[int], int, int, int]]:
        """Each listed game of a later round between two known teams: the ties of its round,
        which of its pair's games it is, and its home and away sides by number."""
        plan = self.plan
        if plan.bracket is None or "won_by" not in self._held:
            return {}
        stages: dict[str, list[int]] = {}
        for t, tie in enumerate(plan.bracket.ties):
            stages.setdefault(tie.stage, []).append(t)
        most, pairs = self._held["won_by"].shape[2], {}
        for f in self.season.fixtures:
            if (f.stage in stages and None not in f.sides and f.status != "canceled"
                    and set(f.sides) <= set(plan.at)):  # fmt: skip
                pairs.setdefault((f.stage, frozenset(f.sides)), []).append(f)
        found = {}
        for (stage, _), games in pairs.items():
            # In the order they are played, as the bracket plays them.
            games.sort(key=lambda f: (f.starts is None, f.starts and f.starts.timestamp(), f.id))
            for g, f in enumerate(games[:most]):
                found[f.id] = (stages[stage], g, plan.at[f.home], plan.at[f.away])
        return found

    def _knockout(self, id: str) -> np.ndarray:
        """1 where the home side won a listed game of a later round, -1 the away side, and 0
        where it was not played: its pair did not meet, or their tie was over before it."""
        ties, g, home, away = self._knocked[id]
        held, found = self._held, np.zeros(self.rows, np.int8)
        for t in ties:
            a, b = held["a"][:, t], held["b"][:, t]
            here = ((a == home) & (b == away)) | ((a == away) & (b == home))
            won = held["won_by"][:, t, g].astype(int) - 1
            found[here & (won == home)] = 1
            found[here & (won == away)] = -1
        return found

    def _outcome(self, k: int) -> np.ndarray:
        """1 where the home side won a game, -1 the away side and 0 neither."""
        held = self._held["outcome"]
        if self.competition.draws:
            return held[:, k]
        return (((held[:, k // 8] >> (7 - k % 8)) & 1).astype(np.int8) * 2 - 1).astype(np.int8)

    def _unknown(self, needs) -> np.ndarray:
        """The rows in which something asked about is left open by a tie."""
        found = np.zeros(self.rows, bool)
        for key in needs:
            if key[0] == "team" and key[2] == "seed":
                found |= self._held["tied"][:, self.plan.at[key[1]]]
            elif key[0] == "team" and key[2].startswith("place:"):
                found |= self._zone(key[1], key[2][6:])[1]
            elif key[0] == "fixture" and key[1] in self._knocked:
                found |= self._held["open"]
            elif key[0] == "tie" or (
                key[0] == "team"
                and (
                    key[2] in ("champion", "direct") or key[2].startswith(("in:", "games:", "won:"))
                )
            ):
                found |= self._held["open"]
        return found

    @cached_property
    def _share(self) -> np.ndarray:
        """Each row's weight. They add up to one over the rows kept."""
        weight = self._held["weight"]
        weight = np.ones(self.rows) if weight is None else weight
        weight = weight if self._kept is None else weight * self._kept
        return weight / weight.sum()

    @property
    def effective_draws(self) -> float | None:
        return None if self.exact else 1 / float((self._share**2).sum())

    # Questions.

    def team(self, name: str) -> TeamOutlook:
        return TeamOutlook(self, self.competition.team(name))

    def wins_fixture(self, fixture: str, team: str) -> Event:
        """A team wins one of the games still to come: of the table, or a listed one of a later
        round, which it wins only where it is played."""
        if fixture not in self._place and fixture not in self._knocked:
            raise Unsupported(
                f"{fixture} is neither a game still to come in the table nor a listed game of a "
                "later round between two known teams"
            )
        f = self.season.fixture(fixture)
        team = self.competition.team(team)
        if team.id not in f.sides:
            raise ValueError(f"{team.name} does not play in {fixture}")
        key, way = ("fixture", fixture), 1 if team.id == f.home else -1
        return Event(f"{team.name} wins {fixture}", {key}, lambda c: c[key] == way, family="game")

    def plays_fixture(self, fixture: str) -> Event:
        """A game still to come is played. Always, for one of the table."""
        if fixture not in self._place and fixture not in self._knocked:
            raise Unsupported(f"{fixture} is not a game still to come that these seasons play")
        key = ("fixture", fixture)
        f = self.season.fixture(fixture)
        if fixture in self._place:
            return Event(f"{f.id} is played", {key}, lambda c: np.ones(len(c[key]), bool),
                         family="game")  # fmt: skip
        return Event(f"{f.id} is played", {key}, lambda c: c[key] != 0, family="game")

    def estimate(self, event: Event) -> Chance:
        """A probability with its sampling error and the share of seasons it cannot answer for."""
        if not isinstance(event, Event):
            raise TypeError("ask about an event, such as a team's wins being at least 50")
        holds, open_ = event.holds(self.columns), self._unknown(event.needs)
        share = self._share
        if not self.exact:
            # Counted in whole seasons, so that a certainty is exactly one.
            kept = share > 0
            whole, n = int(kept.sum()), int((kept & ~open_).sum())
            if not n:
                raise Unsupported(f"a tie leaves {event.label} open in every season")
            yes = int((holds & kept & ~open_).sum())
            p, left = yes / n, (whole - n) / whole
            error = sqrt(p * (1 - p) / n)
            return Chance(p, error, yes, n, left, yes / whole, (yes + whole - n) / whole, False)
        known = float(share[~open_].sum())
        if known <= 0:
            raise Unsupported(f"a tie leaves {event.label} open in every season")
        yes = float(share[holds & ~open_].sum())
        left = float(share[open_].sum())
        return Chance(min(1.0, yes / known), 0.0, None, None, left, yes, min(1.0, yes + left), True)

    def probability(self, event: Event) -> float:
        """A probability over the seasons that answer the question. ``estimate`` has its error."""
        return self.estimate(event).probability

    def _values(self, quantity: Quantity):
        open_ = self._unknown(quantity.needs)
        share = np.where(open_, 0.0, self._share)
        known = float(share.sum())
        if known <= 0:
            raise Unsupported(f"a tie leaves {quantity.label} open in every season")
        return quantity.values(self.columns), share / known, max(0.0, 1 - known)

    def distribution(self, quantity: Quantity) -> Distribution:
        values, share, _ = self._values(quantity)
        keep = share > 0
        found, at = np.unique(values[keep], return_inverse=True)
        if self.exact:
            chance = np.bincount(at, share[keep], len(found))
        else:
            chance = np.bincount(at, minlength=len(found)) / keep.sum()
        return Distribution(found, chance, self.exact)

    def _pulls(self, asked: Event | Quantity) -> np.ndarray:
        """How far each season pulls the answer from its mean. Squared and added, its variance.

        The answer is over the seasons that have one, so a season that has
        none pulls nothing. Two answers from the same random numbers differ
        by the difference of these, whichever seasons each could use.
        """
        if isinstance(asked, Event):
            values = asked.holds(self.columns).astype(float)
        else:
            values = np.asarray(asked.values(self.columns), float)
        clear = (self._share > 0) & ~self._unknown(asked.needs)
        values = np.where(clear, values, 0.0)
        return np.where(clear, values - values.sum() / clear.sum(), 0.0) / clear.sum()

    def mean(self, quantity: Quantity) -> Mean:
        values, share, left = self._values(quantity)
        value = float(share @ values)
        if self.exact:
            return Mean(value, 0.0, None, left, True)
        n = int((share > 0).sum())
        error = sqrt(float(share @ (values - value) ** 2) / n)
        return Mean(value, error, n, left, False)

    def given(self, event: Event) -> "SeasonFuture":
        """Only the seasons in which something happens, their chances made whole again.

        This is learning that it happened, not making it happen. Use
        ``Season.scenario`` to change the season itself.
        """
        chance = self.estimate(event)
        holds = event.holds(self.columns) & ~self._unknown(event.needs) & (self._share > 0)
        if not holds.any():
            if self.exact:
                raise Unsupported(f"{event.label} is impossible: no way the season can go has it")
            raise Unsupported(
                f"none of {chance.draws:,} seasons has {event.label}. That puts its chance below "
                f"about {chance.interval[1]:.1g}, and does not show that it is impossible"
            )
        held = SeasonFuture(
            self.plan,
            self._held,
            draws=self.draws,
            conditions=(*self.learned, event),
            kept=holds,
            batch=self._batch,
            workers=self._workers,
        )
        held.columns = self.columns
        held.retained = chance.probability * (1 - chance.unresolved)
        return held

    retained: float = 1.0
    """The share of the seasons before it that the last condition kept."""

    # Tables.

    def standings(self) -> list[dict]:
        """Each team's outlook, by group and then by the wins it is expected to have."""
        share, held = self._share, self._held
        wins = order = share @ held["wins"]
        if self.competition.points is not None:
            order = np.array([self.team(t).points.mean() for t in self.plan.teams])
        rows = []
        ranked, level = "seed" in held, None
        if ranked:
            level = self.competition.ranking.level
        groups = self.competition.groups(level)
        for group, members in groups.items():
            for team in sorted(members, key=lambda t: (-order[self.plan.at[t]], t)):
                i = self.plan.at[team]
                now = self._now[team]
                row = {
                    "group": group,
                    "team": team,
                    "name": self.competition.team(team).name,
                    "won": now.won,
                    "drew": now.drew,
                    "lost": now.lost,
                    "wins": float(wins[i]),
                }
                if self.competition.points is not None:
                    row["points"] = self.team(team).points.mean()
                if ranked:
                    clear = ~held["tied"][:, i] & (share > 0)
                    whole = share[clear].sum()
                    row["seed"] = (
                        float(share[clear] @ held["seed"][clear, i] / whole) if whole else None
                    )
                for name in self.competition.places:
                    asked = self.team(team).finishes(name)
                    try:
                        row[f"place:{name}"] = self.probability(asked)
                    except Unsupported:
                        row[f"place:{name}"] = None
                if "champion" in self.competition.places:
                    row["champion"] = row.pop("place:champion")
                if self.plan.bracket is not None and not held["open"].all():
                    outlook = self.team(team)
                    row["direct"] = self.probability(outlook.qualifies_directly)
                    for name in self.bracket.rounds:
                        row[f"in:{name}"] = self.probability(outlook.reaches(name))
                    row["champion"] = self.probability(outlook.champion)
                rows.append(row)
        return rows

    @cached_property
    def _now(self):
        return self.season.table()

    def count(self, *events: Event) -> Asked:
        """How many of some things happen, in each season."""
        if not events:
            raise ValueError("count what? Give one thing that happens or more")
        found = Asked(
            f"how many of: {'; '.join(e.label for e in events)}",
            frozenset().union(*(e.needs for e in events)),
            lambda c: sum(e.holds(c).astype(int) for e in events),
            family="count",
        )
        found.future = self
        return found

    def championship_odds(self) -> dict[str, Chance]:
        """Each team's chance of the title, the best first."""
        found = {t.id: self.estimate(self.team(t.id).champion) for t in self.competition.teams}
        return dict(sorted(found.items(), key=lambda kv: (-kv[1].probability, kv[0])))

    def playoff_picture(self) -> dict[str, dict[str, float]]:
        """For each team, its chance of each way of qualifying and of playing in each round."""
        found = {}
        self.bracket  # noqa: B018
        for row in self.standings():
            if "champion" not in row:
                raise Unsupported("a tie leaves the bracket open in every season")
            rounds = {k[3:]: v for k, v in row.items() if k.startswith("in:")}
            found[row["team"]] = {"direct": row["direct"], **rounds, "champion": row["champion"]}
        return found

    def seed_table(self) -> dict[str, dict[int, float]]:
        """The chance of each place for each team."""
        return {t: self.team(t).seed_distribution() for t in self.plan.teams if self._placed(t)}

    def _placed(self, team) -> bool:
        return bool((self._share[~self._held["tied"][:, self.plan.at[team]]]).sum())

    def _ties(self, round: str | None) -> list[int]:
        if round is None:
            return list(range(len(self.bracket.ties)))
        if round not in self.bracket.rounds:
            raise Unsupported(f"no round {round!r}. Known: {list(self.bracket.rounds)}")
        return self._in(round)

    def meets(self, first: str, second: str, *, round: str | None = None) -> Event:
        """Two teams are drawn together in the postseason, in one round or in any."""
        one, two = self.competition.team(first), self.competition.team(second)
        if one.id == two.id:
            raise ValueError("a team does not meet itself")
        i, j, ties = self.plan.at[one.id], self.plan.at[two.id], self._ties(round)
        needs = {("tie", self.bracket.ties[t].key, side) for t in ties for side in ("a", "b")}

        def holds(columns):
            held = columns.future._held
            a, b = held["a"][:, ties], held["b"][:, ties]
            return (((a == i) & (b == j)) | ((a == j) & (b == i))).any(1)

        where = f" in {round}" if round else ""
        return Event(f"{one.name} meets {two.name}{where}", needs, holds, family="meeting")

    def matchup(self, first: str, second: str, *, round: str | None = None) -> Meeting:
        """The chance two teams meet, and how it goes if they do."""
        event = self.meets(first, second, round=round)
        chance = self.estimate(event)
        if chance.probability == 0:
            return Meeting(chance, None, None)
        i = self.plan.at[self.competition.team(first).id]
        j = self.plan.at[self.competition.team(second).id]
        held, share = self._held, self._share
        met = won = games = 0.0
        for t in self._ties(round):
            a, b = held["a"][:, t], held["b"][:, t]
            here = ((a == i) & (b == j)) | ((a == j) & (b == i))
            part = share[here]
            met += part.sum()
            won += part[held["winner"][here, t] == i].sum()
            games += part @ held["length"][here, t]
        return Meeting(chance, float(won / met), float(games / met))

    def matchup_matrix(self, round: str | None = None) -> dict[str, dict[str, float]]:
        """The chance each pair of teams meets in the postseason, in one round or in any."""
        n, held = len(self.plan.teams), self._held
        share = np.where(held["open"], 0.0, self._share)
        if not share.sum():
            raise Unsupported("a tie leaves the bracket open in every season")
        share = share / share.sum()
        total = np.zeros(n * n)
        pairs = []
        for t in self._ties(round):
            a, b = held["a"][:, t].astype(int), held["b"][:, t].astype(int)
            both = (a >= 0) & (b >= 0)
            pairs.append(np.where(both, np.minimum(a, b) * n + np.maximum(a, b), -1))
        # A pair may meet twice in one season, in a play-in and after it. Count it once.
        ordered = np.sort(np.stack(pairs, axis=1), axis=1)
        ordered[:, 1:][ordered[:, 1:] == ordered[:, :-1]] = -1
        for column in ordered.T:
            some = column >= 0
            total += np.bincount(column[some], share[some], n * n)
        grid = total.reshape(n, n)
        grid = grid + grid.T
        ids = self.plan.teams
        return {
            x: {y: float(grid[i, j]) for j, y in enumerate(ids) if i != j}
            for i, x in enumerate(ids)
        }

    def series_lengths(self, round: str) -> dict[int, float]:
        """How many games a tie in a round takes."""
        held = self._held
        ties = [t for t in self._ties(round) if not self._walk(t)]
        share = np.where(held["open"], 0.0, self._share)
        count = sum(np.bincount(held["length"][:, t], share, 64) for t in ties)
        count = count / count.sum()
        return {int(k): float(v) for k, v in enumerate(count) if v > 0}

    def pairings(self, round: str, most: int = 4) -> list[dict]:
        """Each tie of a round, with the pairs likeliest to meet in it, the likeliest first.

        For each pair: how often it meets there, with its sampling error; how often the side the
        bracket lists first wins the tie when it does; and how many games it takes them, with
        the chance of each number. ``other`` is how often a pair not listed meets there. A tie
        with a bye lists the one side that goes through. Seasons a tie leaves open are not
        counted.
        """
        held, ids, share = self._held, self.plan.teams, self._share
        n, found = len(ids), []
        for t in self._ties(round):
            tie, walk = self.bracket.ties[t], self._walk(t)
            needs = {("tie", tie.key, side) for side in ("a", "b")}
            code = self._pair(held, t)
            some = (code >= 0) & ~held["open"] & (share > 0)
            weight = np.bincount(code[some], share[some], n * n)
            order = sorted(np.flatnonzero(weight).tolist(),
                           key=lambda c: (-weight[c], ids[c // n], ids[c % n]))  # fmt: skip
            pairs = []
            for c in order[:most]:
                i, j = divmod(c, n)
                event = Event(
                    f"{ids[i]} meets {ids[j]} in {tie.key}" if not walk
                    else f"{ids[i]} goes through {tie.key}", needs,
                    lambda columns, t=t, c=c: self._pair(columns.future._held, t) == c,
                    family="meeting",
                )  # fmt: skip
                told = self.estimate(event)
                here = some & (code == c)
                part = share[here]
                met = part.sum()
                pair = {"a": ids[i], "b": None if walk else ids[j], "chance": told.probability,
                        "error": told.standard_error, "a_wins": 1.0, "games": 0.0,
                        "lengths": {}}  # fmt: skip
                if not walk:
                    length = held["length"][here, t].astype(int)
                    count = np.bincount(length, part)
                    pair |= {
                        "a_wins": float(part[held["winner"][here, t] == i].sum() / met),
                        "games": float(part @ length / met),
                        "lengths": {k: float(v / met) for k, v in enumerate(count) if v > 0},
                    }
                pairs.append(pair)
            other = max(0.0, 1.0 - fsum(p["chance"] for p in pairs))
            found.append({"tie": tie.key, "round": tie.round, "needed": tie.needed,
                          "bye": walk, "pairs": pairs, "other": other})  # fmt: skip
        return found

    def _pair(self, held, t: int) -> np.ndarray:
        """Who meets in a tie, in each season, as one number: -1 where nobody is known yet."""
        n, tie = len(self.plan.teams), self.bracket.ties[t]
        a, b = held["a"][:, t].astype(np.int64), held["b"][:, t].astype(np.int64)
        if self._walk(t):
            side = b if isinstance(tie.a, Bye) else a
            return np.where(side >= 0, side * n + side, -1)
        return np.where((a >= 0) & (b >= 0), a * n + b, -1)

    def _walk(self, t: int) -> bool:
        tie = self.bracket.ties[t]
        return isinstance(tie.a, Bye) or isinstance(tie.b, Bye)

    @property
    def unresolved(self) -> float:
        """The share of seasons whose bracket some tie leaves open."""
        return float(self._share[self._held["open"]].sum()) if "open" in self._held else 0.0

    # One season.

    def path(self, draw: int | None = None) -> Path:
        """One whole simulated season, game by game: the first, or one by its number.

        A season keeps its number under a condition. One that the
        condition left out is refused.
        """
        kept = self._share > 0
        if draw is None:
            draw = int(kept.argmax())
        if not 0 <= draw < self.rows:
            raise IndexError(f"there are {self.rows:,} seasons, from 0")
        if not kept[draw]:
            raise ValueError(
                f"season {draw} is not one in which {' and '.join(self.conditions)}. "
                f"The first that is has number {int(kept.argmax())}"
            )
        return Path.of(self, int(draw))

    def explain_seed(self, team: str, *, draw: int):
        """The steps that decided a team's place in one simulated season."""
        return self.path(draw).standings.explain(self.competition.team(team).id)

    def first_draw(self, event: Event) -> int:
        """The first season in which something happens, to open with ``path``."""
        holds = event.holds(self.columns) & ~self._unknown(event.needs) & (self._share > 0)
        if not holds.any():
            raise Unsupported(f"no season here has {event.label}")
        return int(holds.argmax())

    def leverage(self, target: Event, **how):
        """How much each game still to come moves a chance."""
        from .change import leverage

        return leverage(self, target, **how)

    def rooting(self, team: str, target: Event | None = None, **how):
        """How a team should want the next games of others to go."""
        from .questions import rooting

        return rooting(self, team, target, **how)

    def routes(self, team: str, round: str | None = None, **how):
        """The ways a team reaches a round, or the title: the likeliest or the easiest first."""
        from .questions import routes

        return routes(self, team, round, **how)

    def exits(self, team: str):
        """Who is likeliest to knock a team out."""
        from .questions import exits

        return exits(self, team)

    def scenario(self, **changes) -> "SeasonFuture":
        """The season with something changed, played again with the same luck in all the rest.

        Takes what ``Season.scenario`` takes. What was said of games under
        way is kept. So is each condition: it is asked again of the changed
        season, and refused where the change leaves nothing to ask it of.
        """
        from .change import replay

        return replay(self, self.season.scenario(**changes))

    def compare(self, alternative: "SeasonFuture"):
        """Another season against this one, such as a scenario of it: the other less this."""
        from .change import SeasonComparison

        return SeasonComparison(self, alternative)

    def provenance(self) -> dict:
        """Where every number here came from, and what it takes for granted."""
        from .simulate import SAMPLER

        return {
            "simulation_id": self.id,
            "snapshot_id": self.season.id,
            "competition_id": self.competition.id,
            "rules": self.competition.version,
            "provider": self.provider.name,
            "provider_id": self.provider.id,
            "seed": self.seed,
            "sampler": SAMPLER,
            "draws": self.draws,
            "rows": self.rows,
            "effective_draws": self.effective_draws,
            "exact": self.exact,
            "conditions": list(self.conditions),
            "retained": self.retained,
            "unresolved": self.unresolved,
            "assumptions": list(self.plan.assumptions),
            "changes": [dict(c) for c in self.season.changes],
            "prospective": self.season.audit().prospective,
            "origin": dict(self.season.origin),
        }


__all__ = ["Asked", "Chance", "Mean", "Meeting", "SeasonFuture", "TeamOutlook"]
