"""One simulated season told action by action, and put together again from nothing but those.

    path = future.path(future.first_draw(future.team("BOS").champion))
    story = tell(path)
    story.game("final | game 3").units().level("possession")
    story.check()                     # empty: the actions give the same table and champion

A path says who won each game. A story plays every one of those games out
by its sport's rules, to an ending drawn from a policy's own chances
given that result. ``replay`` then forgets the path: it reads the
results off the actions, and has the competition's rules make the table,
the bracket and the champion from them, with a provider that refuses to
decide anything.

``stakes`` goes the other way, from something that may happen in a game
under way to what it would do to the season.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, replace
from datetime import timedelta
from functools import cached_property
from math import hypot
from threading import Lock

import numpy as np

from ...core import canonical, digest
from ..future import ChangeEstimate, EventKey, Unsupported
from ..grammar import Action, current
from ..query import Event
from ..rules import BASKETBALL_RULES, described, rules_for
from ..trajectory import Attack, Possessions, Trajectory, play_to
from .change import SeasonComparison
from .competition import REGULAR
from .providers import MISSING, Law, Matchup, Provider
from .snapshot import Fixture, Result, Season


class Attacks(Provider):
    """Basketball games from what each side makes of having the ball.

    Each game's chances follow exactly from its possessions, so a season
    and the possessions of its games come from one set of numbers.
    ``home`` is what playing at home adds to a side's chance of scoring
    two, taken from its misses. Every number is supplied. ``points`` is how
    many points a game it is worth to score two on every try more, which
    says what a team without somebody makes of having the ball.
    """

    name = "attacks"
    scores = True

    def __init__(
        self, attacks: Mapping[str, Attack], *, home: float = 0.0,
        times: Mapping[int, float] | None = None, rules=BASKETBALL_RULES, note: str = "supplied",
        points: float | None = None, players: Mapping[str, float] | None = None,
    ):  # fmt: skip
        self.attacks, self.home, self.times = dict(attacks), float(home), times
        self.rules, self.note, self._held, self._laws = rules, note, {}, {}
        self.points, self.unit = points, None if points is None else "points"
        self.players = None if players is None else {p: float(v) for p, v in players.items()}
        if players is not None:
            self.handles = frozenset({MISSING})
        self.assumptions = (*Possessions.assumptions, "each side stays as it is all season")

    @classmethod
    def rated(
        cls, rating: Mapping[str, float], *, home: float,
        like: Attack | None = None, note: str = "supplied", **more,
    ) -> "Attacks":  # fmt: skip
        """Attacks that win by as many points as ratings and a home floor say, on average.

        A formula, and nothing is fitted. Two sides like ``like`` play,
        one scores two a little more often, and the points that wins it
        by turn points into chances for every team. All of a team's
        rating goes into its attack, since nothing here says how it
        defends. The ratings are taken as exact.
        """
        like, step = like or Attack(two=0.39, three=0.12, lost=0.13), 0.01
        law = Possessions(replace(like, two=like.two + step), like).law()
        points = float(law.chance @ law.margin) / step
        attacks = {t: replace(like, two=like.two + float(r) / points) for t, r in rating.items()}
        return cls(attacks, home=float(home) / points, note=note, points=points, **more)

    def key(self, matchup: Matchup) -> tuple:
        """What tells one game from another here: who plays where, and what each side loses."""
        self.refuse(matchup)
        who = matchup.home, matchup.away
        return *who, matchup.neutral, *(self.lost(matchup, t) for t in who)

    def _attack(self, team: str, lost: float) -> Attack:
        if team not in self.attacks:
            raise Unsupported(f"nothing is given for {team}")
        if not lost:
            return self.attacks[team]
        try:
            return replace(self.attacks[team], two=self.attacks[team].two - lost / self.points)
        except ValueError:
            raise Unsupported(f"{team} would be {'worse' if lost > 0 else 'better'} by more than "
                              "a side can be here") from None  # fmt: skip

    def policy(self, matchup: Matchup) -> Possessions:
        key = self.key(matchup)
        if key not in self._held:
            one, two = self._attack(key[0], key[3]), self._attack(key[1], key[4])
            if not matchup.neutral:
                one = replace(one, two=one.two + self.home)
            self._held[key] = Possessions(
                one, two, times=self.times, rules=self.rules, note=self.note
            )
        return self._held[key]

    def law(self, matchup: Matchup) -> Law:
        policy, key = self.policy(matchup), self.key(matchup)
        if key not in self._laws:
            self._laws[key] = policy.law()
        return self._laws[key]

    def to_dict(self) -> dict:
        return {
            "provider": self.name,
            "attacks": {
                t: [a.two, a.three, a.lost, a.again] for t, a in sorted(self.attacks.items())
            },
            "home": self.home,
            "rules": described(self.rules),
            "times": None if self.times is None else sorted([t, p] for t, p in self.times.items()),
            "note": self.note,
            **({} if self.players is None else {
                "points": self.points, "players": dict(sorted(self.players.items()))}),
        }  # fmt: skip


FAR = 60
"""Points between two sides past which a game is as likely as it is there."""
SMALL = 1e-9
"""The chance below which a margin at either end is left out, with all beyond it."""


class _Ends:
    """How a game ends by how many points one side is better, for every whole number of them.

    In between, chances are drawn in a line from one to the next. Both sides are as far from an
    average one, so what is left out is that a game of two good attacks is not quite one of an
    average and a very good one.
    """

    def __init__(self, like: Attack, points: float, times, rules):
        laws = []
        for x in range(FAR + 1):
            half = x / 2 / points
            one, two = replace(like, two=like.two + half), replace(like, two=like.two - half)
            laws.append(Possessions(one, two, times=times, rules=rules).law())
        most = max(
            int(np.abs(law.margin[tail > SMALL]).max())
            for law in laws
            for tail in (np.minimum(np.cumsum(law.chance), np.cumsum(law.chance[::-1])[::-1]),)
        )
        self.margin = np.concatenate([np.arange(-most, 0), np.arange(1, most + 1)])
        up = np.zeros((FAR + 1, 2 * most))
        for x, law in enumerate(laws):
            # What lies beyond the last margin goes with it.
            at = np.searchsorted(self.margin, np.clip(law.margin, -most, most))
            np.add.at(up[x], at, law.chance)
        self.chance = np.concatenate([up[:0:-1, ::-1], up])
        """A row for each number of points, from ``-FAR`` to ``FAR``."""
        # The chance of anything below each margin. From the top, as ``Law.pick`` has it.
        self.below = 1 - np.cumsum(self.chance[:, ::-1], axis=1)[:, ::-1]
        self.below[:, 0] = 0.0
        self.first = most

    @staticmethod
    def _between(edge) -> tuple[np.ndarray, np.ndarray]:
        x = np.clip(edge, -FAR, FAR) + FAR
        low = np.minimum(x.astype(int), 2 * FAR - 1)
        return low, x - low

    def under(self, edge, at) -> np.ndarray:
        """The chance of anything below the margin numbered ``at``, at each edge."""
        low, part = self._between(edge)
        return (1 - part) * self.below[low, at] + part * self.below[low + 1, at]

    def beats(self, edge) -> np.ndarray:
        """The chance of the side that is so many points better. An endless edge is a walkover."""
        edge = np.asarray(edge, float)
        return np.where(np.isinf(edge), edge > 0, 1 - self.under(edge, self.first))

    def gaps(self, edge, u) -> np.ndarray:
        """The margin that each number between 0 and 1 falls on: the last with no more below."""
        low, part = self._between(edge)
        size, whole = len(self.margin), self.below.ravel()
        one, at = low * size, np.zeros(len(u), int)
        step = 1 << (size.bit_length() - 1)
        while step:
            on = np.minimum(at + step, size - 1)
            here = one + on
            under = (1 - part) * whole[here] + part * whole[here + size]
            at = np.where(under <= u, on, at)
            step >>= 1
        return self.margin[at].astype(np.int16)

    def law(self, edges, shares) -> Law:
        low, part = self._between(edges)
        chance = shares @ ((1 - part)[:, None] * self.chance[low]
                           + part[:, None] * self.chance[low + 1])  # fmt: skip
        return Law(np.sign(self.margin), chance / chance.sum(), margin=self.margin)


_TABLES: dict[str, _Ends] = {}
_MAKING = Lock()


def _ends(like: Attack, points: float, times: Mapping | None, rules) -> _Ends:
    """The table for one kind of game. There are few kinds, and each is worked out once."""
    told = None if times is None else sorted([t, p] for t, p in times.items())
    key = canonical([asdict(like), points, told, described(rules)])
    with _MAKING:  # Whoever else asks for it meanwhile waits, and does not make it again.
        if key not in _TABLES:
            _TABLES[key] = _Ends(like, points, times, rules)
        return _TABLES[key]


class Doubted(Attacks):
    """Games by possessions, between sides whose strength is not known for sure.

    Each simulated season draws every team's strength once, from its rating and the ``error`` in
    it, both in points, and plays each game by the possessions of two sides so far apart. So a
    team that is better than was thought is better in all its games. ``law`` gives a game's chances
    over all the strengths there may be, which is how often the seasons have it. ``policy`` tells
    how one game goes between two sides that are just as rated. Nothing here is fitted.

    Games are worked out for sides up to ``FAR`` points apart, half of it better and half of it
    worse than ``like``. A ``like`` whose chances have no room for that is refused.
    """

    name = "doubted"
    pace = None

    @classmethod
    def rated(cls, rating, *, error: Mapping[str, float], home: float,
              like: Attack | None = None, **more) -> "Doubted":  # fmt: skip
        like = like or Attack(two=0.39, three=0.12, lost=0.13)
        if set(error) != set(rating):
            raise ValueError("give an error for each rated team")
        error = {t: float(v) for t, v in error.items()}
        if not (np.isfinite(list(error.values())).all() and min(error.values(), default=0) >= 0):
            raise ValueError("an error is finite and not below zero")
        made = super().rated(rating, home=home, like=like, **more)
        half = FAR / 2 / made.points
        try:
            replace(like, two=like.two + half), replace(like, two=like.two - half)
        except ValueError:
            raise ValueError(
                f"like leaves no room for sides {FAR} points apart: they score two {half:.3f} more "
                f"and less often than it, and it scores two {like.two:.3f} and misses "
                f"{like.missed:.3f} of the time"
            ) from None
        made.like, made.error, made.floor = like, error, float(home)
        made.rating = {t: float(v) for t, v in rating.items()}
        made.assumptions = (
            *Possessions.assumptions,
            "each season draws the strengths once, from what is known of them",
            "each side stays as it is all season",
            "a game under way is played on as its two sides are rated, with the doubt about them "
            "left out, so its chance and the title's may jump as it begins",
        )
        return made

    @cached_property
    def ends(self) -> _Ends:
        return _ends(self.like, self.points, self.times, self.rules)

    def _rated(self, team: str) -> float:
        if team not in self.rating:
            raise Unsupported(f"nothing is given for {team}")
        return self.rating[team]

    def bonus(self, matchup: Matchup) -> float:
        """Points to the home side that are not either team's strength."""
        self.refuse(matchup)
        floor = 0.0 if matchup.neutral else self.floor
        return floor + self.lost(matchup, matchup.away) - self.lost(matchup, matchup.home)

    def beats(self, edge) -> np.ndarray:
        """The home side's chance where it is so many points better, its floor and all."""
        return self.ends.beats(edge)

    def gaps(self, edge, u, winner: int = 0) -> np.ndarray:
        """By how much each game ends, from its edge and its number. With a ``winner`` it is the
        margin once that is known, at the same point of its range."""
        if winner:
            lose = 1 - self.beats(edge)
            u = lose + u * (1 - lose) if winner > 0 else u * lose
        gap = self.ends.gaps(edge, u)
        return np.where(gap * winner < 0, winner, gap).astype(np.int16) if winner else gap

    def law(self, matchup: Matchup) -> Law:
        key = self.key(matchup)
        if key not in self._laws:
            home, away = matchup.home, matchup.away
            edge = self._rated(home) - self._rated(away) + self.bonus(matchup)
            at, share = np.polynomial.hermite_e.hermegauss(40)
            spread = hypot(self.error[home], self.error[away])
            self._laws[key] = self.ends.law(edge + spread * at, share / share.sum())
        return self._laws[key]

    def to_dict(self) -> dict:
        return super().to_dict() | {
            "rating": dict(sorted(self.rating.items())),
            "error": dict(sorted(self.error.items())),
            "floor": self.floor,
        }


class Nobody(Provider):
    """Refuses to say how any game goes. What is played with it was settled already."""

    name = "nobody"

    def law(self, matchup: Matchup) -> Law:
        raise Unsupported(f"{matchup.away} at {matchup.home} was not settled by any action")

    def to_dict(self) -> dict:
        return {"provider": self.name}


@dataclass(frozen=True)
class Told:
    """One game of a story: where it stands in the season, and everything that happened in it."""

    slot: str
    """The fixture's ID, or a later round's tie and the number of the game in it."""
    home: str
    away: str
    stage: str
    neutral: bool
    trajectory: Trajectory
    fixture: str | None
    """The fixture it was, where one was listed."""


@dataclass(frozen=True, eq=False)
class Story:
    """Every game of one simulated season that was still to be played, action by action."""

    path: object
    games: tuple[Told, ...]
    coherent: bool
    """Whether the season's chances are the policies' own, for every ending the season tells
    apart and from where each game stood. Where they are not, the season says who won and the
    policy only how it may have gone."""

    def game(self, slot: str) -> Trajectory:
        for told in self.games:
            if told.slot == slot:
                return told.trajectory
        raise KeyError(f"no game {slot!r}. A game settled by the cutoff has nothing made up")

    @cached_property
    def season(self) -> Season:
        """The season with every game settled as its actions say, later rounds and all."""
        season = self.path.future.season
        held = {f.id: f for f in season.fixtures}
        dates = [f.starts for f in season.fixtures if f.starts is not None]
        day = max([season.cutoff, *dates])
        last: dict[tuple, object] = {}
        for told in self.games:
            ended = told.trajectory.replay()
            won = {"home": 1, "away": -1, None: 0}[told.trajectory.rules.winner(ended)]
            result = Result(won, ended.home, ended.away)
            pair = told.stage, frozenset((told.home, told.away))
            if told.fixture is not None:
                f = held[told.fixture]
                starts = f.starts
                if told.stage != REGULAR:
                    # Its number in its series goes by its date, so it is after the one before it.
                    if starts is None or (pair in last and starts <= last[pair]):
                        starts = day = day + timedelta(days=1)
                    last[pair] = starts
                held[told.fixture] = replace(
                    f, status="settled", starts=starts, result=result, basis="hypothetical"
                )
                continue
            last[pair] = day = day + timedelta(days=1)
            held[told.slot] = Fixture(
                told.slot, told.stage, told.home, told.away, "settled", starts=day,
                neutral=told.neutral, result=result, basis="hypothetical",
            )  # fmt: skip
        # A listed game its series did not come to here, or came to otherwise, is not played.
        played = {t.fixture for t in self.games}
        for games in self.path.future.plan.series.values():
            for f in games:
                if f.remaining and f.id not in played:
                    held[f.id] = replace(f, status="canceled")
        note = {"change": "told", "draw": self.path.draw, "from": self.path.future.id}
        return replace(season, fixtures=tuple(held.values()), changes=(*season.changes, note))

    def replay(self):
        """The path that the actions alone lead to, by the competition's own rules."""
        return self.season.simulate(
            1, provider=Nobody(), partial=self.path.future.plan.partial
        ).path(0)

    def check(self) -> list[str]:
        """Every place where the actions say something other than the path they were told from."""
        wrong = []
        for told in self.games:
            t = told.trajectory
            if _score(t.replay()) != _score(t.state):
                wrong.append(f"{told.slot}: its actions give another ending")
        for f, result in self.path.games:
            held = self.season.fixture(f.id).result
            gap = self.path._margin(f)
            if held.winner != result.winner or gap not in (None, held.margin):
                wrong.append(f"{f.id}: {held} and not {result}")
        try:
            again = self.replay()
        except Unsupported as why:
            return [*wrong, f"the actions lead to a game the path did not have: {why}"]
        if self.path.future.competition.ranking is not None:
            mine, other = self.path.standings.to_dict(), again.standings.to_dict()
            if _order(mine) != _order(other):
                wrong.append("the table comes out in another order")
        for one, two in zip(self.path.series, again.series, strict=True):
            if (one.a, one.b, one.winner, one.length) != (two.a, two.b, two.winner, two.length):
                wrong.append(f"{one.tie}: {two.winner} in {two.length}, not {one.winner}")
        if again.champion != self.path.champion:
            wrong.append(f"the champion is {again.champion}, not {self.path.champion}")
        return wrong

    @cached_property
    def id(self) -> str:
        return digest(canonical([self.path.future.id, self.path.draw, *self._ids]))

    @property
    def _ids(self) -> list:
        return [[told.slot, told.trajectory.id] for told in self.games]

    def to_dict(self) -> dict:
        return {
            "simulated": True,
            "path": self.path.to_dict(),
            "coherent": self.coherent,
            "games": [
                {
                    "slot": t.slot,
                    "home": t.home,
                    "away": t.away,
                    "stage": t.stage,
                    "neutral": t.neutral,
                    "trajectory": t.trajectory.to_dict(),
                }
                for t in self.games
            ],
        }


def _score(state):
    return state.phase, state.home, state.away, state.periods


def _order(standings: Mapping) -> object:
    """A table's groups and who is in each place of them."""
    return standings.get("orders", standings)


def tell(
    path,
    policy: Callable | None = None,
    *,
    rules=None,
    recorded: Mapping[str, Iterable[Action]] | None = None,
) -> Story:
    """Play out every game that a path decided, to the ending it decided.

    ``policy`` is given a ``Matchup`` and returns what plays it. Without
    one the season's provider must have its own. ``recorded`` gives the
    actions so far of any game under way, which its story goes on from.
    They are of that very fixture, by the competition and the fixture's ID.
    A walkover or a bye has no actions, and is not among the games.
    Where only winners were drawn and a tie for a place was left open,
    the scores told here may settle it, and ``check`` then says that
    they lead on to games the path did not have.
    """
    future, recorded = path.future, {k: list(v) for k, v in (recorded or {}).items()}
    plan, rule = future.plan, future.competition
    if policy is None:
        policy = getattr(plan.provider, "policy", None)
        if policy is None:
            raise Unsupported(f"{plan.provider.name} says who wins and not how. Give a policy")
    if future.exact:
        raise Unsupported("a story is told of one draw. Simulate with draws")
    for id, actions in recorded.items():
        fixture, event = future.season.fixture(id), EventKey(rule.sport, rule.key, rule.season, id)
        if fixture.status != "in_progress":
            raise Unsupported(
                f"{id} is {fixture.status}, and only a game under way is gone on with"
            )
        if other := {a.event for a in actions} - {event}:
            raise ValueError(f"the actions recorded for {id} are of {min(other)}")
    games, coherent = [], not plan.drawn

    def told(slot, matchup, fixture, winner, margin=None, home=None):
        nonlocal coherent
        plays = policy(matchup)
        how = rules or getattr(plays, "rules", None) or rules_for(rule.sport)
        actions = recorded.get(slot, ())
        if fixture is not None and fixture.status == "in_progress" and not actions:
            raise Unsupported(f"{slot} is under way. Give its actions so far in recorded")
        event = EventKey(rule.sport, rule.key, rule.season, slot)
        if coherent:
            known = current(actions)
            begun, last = (plays.begin(how, known), known[-1]) if known else (None, None)
            said = plan.live.get(slot) if begun is not None else None
            coherent = _agrees(plays, plan.provider, matchup, said, begun, last)
        ended = play_to(
            how, plays, event, winner, margin, home, actions=actions, seed=plan.seed,
            draw=path.draw, slot=slot,
        )  # fmt: skip
        games.append(
            Told(slot, matchup.home, matchup.away, matchup.stage, matchup.neutral, ended,
                 None if fixture is None else fixture.id)
        )  # fmt: skip

    for f, result in path.games:
        if f.id in plan.forced:
            coherent = False
        told(f.id, plan.matchup(f), f, result.winner, path._margin(f), result.home)
    gone = plan.missing.get(None, {})
    for series in path.series:
        tie = plan.bracket.tie(series.tie)
        if series.how in ("bye", "walkover") or series.winner is None:
            continue
        key = tie.stage, frozenset((series.a, series.b))
        known, listing = plan.played.get(key, {}), plan.series.get(key, ())
        for n, (home, away, winner) in enumerate(series.games):
            fixture = future.season.fixture(known[n][0]) if n in known else None
            if fixture is not None and fixture.status == "settled":
                continue
            if fixture is not None:
                home, away = fixture.sides  # Where it is played, whatever the rules have.
            listed = fixture or _numbered(listing, n, home, away)
            slot = listed.id if listed is not None else f"{series.tie} | game {n + 1}"
            missing = {t: p for t, p in gone.items() if t in (home, away)}
            ask = Matchup(home, away, tie.stage, tie.hosts[n] == "N", missing=missing)
            told(slot, ask, listed, 1 if winner == home else -1)
    return Story(path, tuple(games), coherent)


def _numbered(listing, n, home, away):
    """The fixture listed as one game of a series, where its sides are at home as here."""
    if n >= len(listing) or listing[n].sides != (home, away):
        return None
    return listing[n] if listing[n].status in ("upcoming", "unresolved") else None


def _agrees(policy, provider, matchup, said, begun, last) -> bool:
    """Whether a policy gives a game what the season gave it, from where it stood.

    In the regular stage that is every ending the season tells apart. Of a
    later round's game the season takes only who wins.
    """
    try:
        said = provider.law(matchup) if said is None else said
        own = policy.law(begun, last)
    except Unsupported:
        return False
    if matchup.stage == REGULAR:
        return said.apart(own) < 1e-9
    return abs(said.wins() - own.wins()) < 1e-9


@dataclass(frozen=True)
class Stake:
    """What one thing happening in a game does to a chance somewhere else in the season."""

    name: str
    wins: float
    """The home side's chance of the game after it."""
    probability: float
    """The chance asked about after it."""
    change: ChangeEstimate
    """Against the first, from the same random numbers."""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "wins": self.wins,
            "probability": self.probability,
            "change": self.change._asdict(),
        }


def stakes(
    season: Season, fixture: str, endings: Mapping[str, Law | float],
    target: Callable[[object], Event], *, draws: int = 10_000, seed: int = 0, provider=None,
    live: Mapping | None = None, **how,
) -> list[Stake]:  # fmt: skip
    """The season played on from each of several standings of one game under way.

    ``endings`` gives each standing a name and the game's law from there,
    such as ``policy.law(state)`` before and after a possession. The
    first is what the others are set against. Every other game keeps its
    luck, so what differs comes from this one. ``target`` is given a
    future and returns the event asked about.
    """
    if season.fixture(fixture).status != "in_progress":
        raise Unsupported(f"{fixture} is not under way")
    if not endings:
        raise ValueError("give at least one standing of the game")
    found, first = [], None
    for name, law in endings.items():
        law = Law.of(law)
        future = season.simulate(
            draws, seed=seed, provider=provider, live={**(live or {}), fixture: law}, **how
        )
        first = first or future
        change = SeasonComparison(first, future).probability(target(first))
        found.append(Stake(name, law.wins(), change.after, change))
    return found


__all__ = ["Attacks", "Doubted", "Nobody", "Stake", "Story", "Told", "stakes", "tell"]
