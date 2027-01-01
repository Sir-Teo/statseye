"""Revisit earlier opponents as a football season unfolds."""

from collections import Counter, defaultdict
from math import exp, fsum, log
from typing import NamedTuple

from . import any_sport
from .adapt import Played
from .skill import Contest


class FootballOdds(NamedTuple):
    rating: float
    weight: float
    schedule: float
    short: float = 0.0
    home_reduction: float = 0.0
    gap_shift: float = 0.0

    def adjust(self, logit: float) -> float:
        return logit + self.weight * (self.rating - logit) + self.schedule


class CollegeRatings:
    """Regularized margin ratings with a fixed prior from the preceding season."""

    carry = 0.85
    penalty = 2
    cap = 3.0
    slope = 2.5

    def __init__(self):
        self.season: str | None = None
        self.prior: dict[str, float] = {}
        self.strength: dict[str, float] = {}
        self.balance: Counter[str] = Counter()
        self.total = self.current = 0
        self.margins: Counter[str] = Counter()
        self.opponents: dict[str, list[str]] = defaultdict(list)

    def rating(self, game: Contest, scale: float) -> float:
        home, away = any_sport.names(game)
        same = game.season == self.season
        diff = self.strength.get(home, 0.0) - self.strength.get(away, 0.0)
        spread = diff * (1 if same else self.carry) / scale
        venue = int(not game.neutral)
        z = 0.30 * venue + self.slope * spread
        return max(-4, min(4, z))

    def odds(self, game: Contest, scale: float, seen: tuple[int, int]) -> FootballOdds:
        home, away = any_sport.names(game)
        venue = int(not game.neutral)
        # College schedules are unbalanced. Some opponents appear almost
        # exclusively as visitors. Discount this signal as past seasons accrue.
        current = self.current if game.season == self.season else 0
        short = 400 / (400 + self.total - current)
        h, a = seen
        exposure = log((1 + h) / (1 + a))
        hosts = self.balance[home] / (5 + h) - self.balance[away] / (5 + a)
        schedule = (
            (0.15 + 0.55 * short) * venue * exp(-current / 200)
            + (0.30 + 0.30 * short) * max(-2, min(2, exposure))
            + (0.70 + 0.30 * short) * hosts
        )
        return FootballOdds(
            self.rating(game, scale), 0.50 + 0.20 * short, max(-2, min(2, schedule)), short
        )

    def learn_day(self, games: list[Played], scale: float) -> None:
        season = games[0].contest.season
        if season != self.season:
            self.season = season
            self.prior = {name: self.carry * value for name, value in self.strength.items()}
            self.strength = self.prior.copy()
            self.current = 0
            self.opponents.clear()
            self.margins.clear()
        limit = self.cap * scale
        for g in games:
            home, away = any_sport.names(g.contest)
            venue = int(not g.contest.neutral)
            margin = max(-limit, min(limit, g.margin)) if scale else g.margin
            residual = margin - 0.15 * scale * venue
            self.margins[home] += residual
            self.margins[away] -= residual
            self.opponents[home].append(away)
            self.opponents[away].append(home)
            self.balance[home] += venue
            self.balance[away] -= venue
        self.current += len(games)
        self.total += len(games)
        # Four simultaneous passes of the ridge normal equations. Each past
        # opponent contributes once per game at its latest estimated strength.
        for _ in range(4):
            update = {
                team: (
                    self.penalty * self.prior.get(team, 0.0)
                    + self.margins[team]
                    + fsum(self.strength.get(o, 0.0) for o in opponents)
                )
                / (self.penalty + len(opponents))
                for team, opponents in self.opponents.items()
            }
            self.strength.update(update)


class CollegeScheduleRatings(CollegeRatings):
    """Account for earlier home games and the coverage of visiting teams."""

    def __init__(self):
        super().__init__()
        self.hosted: dict[str, list[str]] = defaultdict(list)

    def learn_day(self, games: list[Played], scale: float) -> None:
        if self.season != games[0].contest.season:
            self.hosted.clear()
        super().learn_day(games, scale)
        for result in games:
            game = result.contest
            if not game.neutral:
                home, away = any_sport.names(game)
                self.hosted[home].append(away)

    def _shortfall(self, team: str) -> float:
        # Revisit earlier visitors as they play more games elsewhere. Each
        # meeting counts once, even if the same team visits more than once.
        games = len(self.opponents[team])
        gaps = (max(0, 1 - len(self.opponents[o]) / games) for o in self.hosted.get(team, ()))
        return fsum(gaps) / (games + 2)

    def odds(self, game: Contest, scale: float, seen: tuple[int, int]) -> FootballOdds:
        base = super().odds(game, scale, seen)
        home, away = any_sport.names(game)
        if game.season != self.season or home not in self.opponents or away not in self.opponents:
            return base
        shift = 0.60 * (self._shortfall(away) - self._shortfall(home))
        # Both teams have played this season. A neutral game counts as
        # an appearance but never as a game hosted by either side.
        only_home = sum(
            len(self.hosted.get(team, ())) == len(self.opponents[team]) for team in (home, away)
        )
        return base._replace(
            schedule=base.schedule + max(-0.50, min(0.50, shift)),
            home_reduction=0.0 if game.neutral else min(0.40, 0.25 * only_home),
        )


class CollegeGapRatings(CollegeScheduleRatings):
    """Weight short opponent records by the size of each result, at any venue."""

    def __init__(self):
        super().__init__()
        self.sizes: dict[str, list[float]] = defaultdict(list)

    def learn_day(self, games: list[Played], scale: float) -> None:
        if self.season != games[0].contest.season:
            self.sizes.clear()
        super().learn_day(games, scale)
        for result in games:
            for team in any_sport.names(result.contest):
                self.sizes[team].append(abs(result.margin))

    def _gap(self, team: str, scale: float) -> float:
        opponents = self.opponents[team]
        n = len(opponents)
        # Use current counts even for repeat opponents. Keep the raw margin
        # from each meeting so all are measured against today's scale.
        return fsum(
            (n - len(self.opponents[o])) * (1 + size / scale)
            for o, size in zip(opponents, self.sizes[team], strict=True)
            if len(self.opponents[o]) < n
        ) / (n + 2)

    def odds(self, game: Contest, scale: float, seen: tuple[int, int]) -> FootballOdds:
        base = super().odds(game, scale, seen)
        if game.neutral or game.season != self.season or not scale:
            return base
        home, away = any_sport.names(game)
        if home not in self.opponents or away not in self.opponents:
            return base
        shift = 0.05 * (self._gap(away, scale) - self._gap(home, scale))
        return base._replace(gap_shift=max(-0.25, min(0.25, shift)))
