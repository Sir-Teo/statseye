"""Combine Quick and Adaptive forecasts from the released results of one league.

The win model is conditional on the game being decided. A separate model assigns
draw mass, so a venue or strength correction cannot invent draws in a knockout.
All corrections use pre-update predictions from complete earlier dates.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import groupby
from math import copysign, exp, fsum, log
from typing import NamedTuple

from . import any_sport
from .adapt import LEAST, Live, Played
from .adaptive import Adaptive, Chances
from .skill import Contest, Skill


class _Sport(NamedTuple):
    draw: float
    edge: float
    slope: float
    adaptive: float


# Starting values, not estimates fitted to the file being forecast. Edge is in
# log odds for an evenly matched game that does not end level. A sport supplies
# one prior. Each competition subsequently learns its own calibration.
_SPORTS = {
    "other": _Sport(0.10, 0.25, 1.00, 0.35),
    "soccer": _Sport(0.25, 0.45, 1.00, 0.35),
    "handball": _Sport(0.07, 0.40, 1.00, 0.40),
    "basketball": _Sport(0.00, 0.40, 1.05, 0.35),
    "baseball": _Sport(0.001, 0.16, 0.90, 0.06),
    "ice-hockey": _Sport(0.12, 0.35, 0.93, 0.12),
    "american-football": _Sport(0.005, 0.30, 1.00, 0.35),
    "australian-football": _Sport(0.01, 0.30, 1.00, 0.40),
    "tennis": _Sport(0.00, 0.00, 1.00, 0.05),
}
SPORTS = tuple(_SPORTS)
DRAW_MODES = ("auto", "allowed", "never")


def _scores_only(game: Contest) -> Contest:
    """Use the same named sides as a score file, even for rich Python inputs."""
    if len(game.home) != 1 or len(game.away) != 1:
        raise ValueError("Supply one team per side")
    home, away = any_sport.names(game)
    return Contest(
        game.event,
        game.at,
        game.season,
        any_sport.side(home),
        any_sport.side(away),
        neutral=game.neutral,
        people=any_sport.people(home, away),
    )


def _clip(value: float, limit: float) -> float:
    return min(limit, max(-limit, value))


def _win(p: Chances) -> float:
    return p.home / (p.home + p.away) if p.home + p.away else 0.5


def _logit(p: float) -> float:
    p = min(0.995, max(0.005, p))
    return log(p / (1 - p))


def _chance(z: float) -> float:
    return 1 / (1 + exp(-z))


class _Match(NamedTuple):
    game: Contest
    quick: Chances
    adaptive: Chances
    seen: tuple[int, int]
    prior: int
    draws: int
    scale: float
    entrant: str


@dataclass
class _Calibration:
    """One ridge-regularized logistic step about the sport prior.

    Accumulate the score and information at the *uncorrected* prediction.
    Neutral games carry no information about a home intercept.
    """

    edge: float = 0
    slope: float = 0
    ee: float = 0
    ss: float = 0
    es: float = 0

    def adjust(self, z: float, venue: int) -> float:
        # Prior standard deviations near .11 for home and .18 for slope.
        a, b, c = self.ee + 80, self.ss + 32, self.es
        det = a * b - c * c
        intercept = _clip((b * self.edge - c * self.slope) / det, 0.4)
        slope = _clip((a * self.slope - c * self.edge) / det, 0.4)
        return z * (1 + slope) + venue * intercept

    def learn(self, z: float, venue: int, outcome: int) -> None:
        keep = 0.5 ** (1 / 2000)
        p = _chance(z)
        weight = p * (1 - p)
        self.edge = self.edge * keep + (outcome - p) * venue
        self.slope = self.slope * keep + (outcome - p) * z
        self.ee = self.ee * keep + weight * venue
        self.ss = self.ss * keep + weight * z**2
        self.es = self.es * keep + weight * z * venue


@dataclass
class _Effect:
    """One conditional log-odds correction, regularized toward a starting value."""

    initial: float
    penalty: float
    residual: float = 0
    information: float = 0

    @property
    def coefficient(self) -> float:
        return (self.penalty * self.initial + self.residual) / (self.penalty + self.information)

    def learn(self, x: float, predicted: float, actual: int) -> None:
        self.residual += (actual - predicted) * x
        self.information += predicted * (1 - predicted) * x**2


class _Recent(NamedTuple):
    at: float
    season: str
    signal: float

    def before(self, game: Contest) -> float:
        if game.season != self.season:
            return 0.0
        days = (game.at - self.at) / any_sport.DAY
        return self.signal * 0.5 ** (max(0, days - 14) / 30)


class _Adjustments:
    """Small, league-local statistics. Inputs are always paired on the same fixture."""

    def __init__(self, sport: str, draws: str):
        self.profile = _SPORTS[sport]
        self.draw_mode = draws
        self.calibration = _Calibration()
        self.difference = self.squares = 0.0
        self.recent: dict[str, _Recent] = {}
        self.entrants: dict[str, str] = {}
        # Both inputs already account for experience. Learn only the remaining
        # gap, separately for entrants at a promotion boundary and others.
        self.cohorts = {kind: _Effect(0.0, 14) for kind in ("promoted", "other")}
        self.response = _Effect(min(0.08, self.profile.adaptive / 4), 60)
        self.balance = self.games = 0.0

    def _weight(self, m: _Match) -> float:
        # Minimize past squared errors of q + w*(a-q), with a prior that
        # favors Adaptive more during warm-up. Keep Quick dominant in sports
        # where the high-variance entrant forecast tends to overstate skill.
        base = self.profile.adaptive
        start = base + (0.75 - base) * min(1, 4 * base) * 40 / (40 + m.prior)
        weight = min(1.0, max(0.0, (self.difference + 2 * start) / (self.squares + 2)))
        few, many = sorted(m.seen)
        if 1 <= few < 5 <= many:
            # The global mixture is learned mostly on established teams.
            # Give the fast filters a chance as an entrant's results arrive.
            weight += 3 / (3 + few) * (min(0.70, 2 * base) - weight)
        return weight

    def _base(self, m: _Match) -> float:
        w = self._weight(m)
        return _logit((1 - w) * _win(m.quick) + w * _win(m.adaptive))

    def _calibrated(self, m: _Match, base: float) -> tuple[float, float]:
        venue = int(not m.game.neutral)
        # More early shrinkage in low-signal sports.
        warmup = 12 if self.profile.slope < 1 else 4
        share = m.prior / (m.prior + warmup)
        z = share * self.profile.slope * base + (1 - share) * venue * self.profile.edge
        return z, self.calibration.adjust(z, venue)

    def _entry(self, m: _Match) -> tuple[str, float]:
        """A cohort effect tapers as the entrant builds an individual record."""
        if not min(m.seen) < 5 <= max(m.seen):
            return "", 0.0
        i = int(m.seen[1] < m.seen[0])
        name = any_sport.names(m.game)[i]
        cohort = self.entrants.get(name, "") if m.seen[i] else m.entrant
        return cohort, (1 if i == 0 else -1) * 3 / (3 + m.seen[i])

    def _newcomer(self, m: _Match) -> float:
        cohort, x = self._entry(m)
        if not cohort:
            return 0.0
        return x * _clip(self.cohorts[cohort].coefficient, 1.2)

    def _trend(self, m: _Match) -> float:
        def move(name):
            if name not in self.recent:
                return 0.0
            signal = self.recent[name].before(m.game)
            # One result contributes at most 1.8. Require repeated surprises.
            return copysign(min(2.5, max(0, abs(signal) - 2.5)), signal)

        home, away = any_sport.names(m.game)
        return move(home) - move(away)

    def _change(self, m: _Match) -> float:
        # A run may already be reflected in both model estimates. Learn how
        # much extra weight such runs deserve in this competition.
        return min(0.20, max(0, self.response.coefficient)) * self._trend(m)

    def _draw(self, m: _Match, win: float) -> float:
        if self.draw_mode == "never":
            return 0.0
        rate = self.profile.draw
        if self.draw_mode == "allowed" and not rate:
            rate = 0.10
        # 32 pseudo-games prevent the first draw from setting the whole rate.
        # Ties are more likely between equals. Normalize against past matchups.
        average = (m.draws + 32 * rate) / (m.prior + 32)
        shape = 1 - 0.65 * (2 * win - 1) ** 2
        prior = min(0.99, average * shape * (self.games + 32) / (self.balance + 32))
        # Hand off to the models' margin distributions as real draws accrue.
        w = self._weight(m)
        observed = (1 - w) * m.quick.draw + w * m.adaptive.draw
        return (32 * prior + m.draws * observed) / (32 + m.draws)

    def _project(self, m: _Match) -> tuple[float, float, float]:
        z, adjusted = self._calibrated(m, self._base(m))
        win = _chance(adjusted + self._newcomer(m) + self._change(m))
        return z, adjusted, win

    def forecast(self, m: _Match) -> Chances:
        _, _, win = self._project(m)
        draw = self._draw(m, win)
        return Chances((1 - draw) * win, draw, (1 - draw) * (1 - win))

    def learn_day(self, rows: list[tuple[_Match, float]]) -> None:
        # Snapshot all forecasts before learning even the first result of a date.
        forecasts = [self._project(m) for m, _ in rows]
        entries = [self._entry(m) for m, _ in rows]
        shifts = defaultdict(list)
        for (m, margin), (z, adjusted, win), (cohort, x) in zip(
            rows, forecasts, entries, strict=True
        ):
            if margin:
                y = int(margin > 0)
                q = _win(m.quick)
                diff = _win(m.adaptive) - q
                keep = 0.5 ** (1 / 2000)
                self.squares = keep * self.squares + diff**2
                self.difference = keep * self.difference + diff * (y - q)
                self.calibration.learn(z, int(not m.game.neutral), y)
                self.response.learn(self._trend(m), _chance(adjusted), y)
                if cohort:
                    self.cohorts[cohort].learn(x, _chance(adjusted), y)
            self.balance += 1 - 0.65 * (2 * win - 1) ** 2
            self.games += 1
            expected = _clip(0.55 * adjusted * (1 - m.draws / m.prior), 2)
            surprise = _clip(margin / m.scale - expected, 1.8)
            for i, name in enumerate(any_sport.names(m.game)):
                if not m.seen[i] and m.entrant:
                    self.entrants[name] = m.entrant
                if m.seen[i] >= 5:
                    shifts[name].append((m.game, surprise if not i else -surprise))
        for name, observations in shifts.items():
            # A doubleheader contributes one day's average surprise.
            game = observations[0][0]
            past = self.recent.get(name)
            old = past.before(game) if past else 0.0
            change = fsum(value for _, value in observations) / len(observations)
            self.recent[name] = _Recent(game.at, game.season, _clip(0.78 * old + change, 5))


class Blend:
    """Supply one league, one complete date at a time, with one team on each side.

    Draw modes: auto uses the sport prior, allowed permits ties even in a sport
    normally decided in overtime, never rejects any tied result. No fixture or
    result from the current date participates in its own prediction.
    """

    def __init__(
        self,
        games: Iterable[Played] = (),
        *,
        sport: str = "other",
        promotion: bool = False,
        draws: str = "auto",
    ):
        if sport not in SPORTS:
            raise ValueError(f"Choose a sport from {', '.join(SPORTS)}")
        if draws not in DRAW_MODES:
            raise ValueError(f"Choose a draw rule from {', '.join(DRAW_MODES)}")
        self._mix = _Adjustments(sport, draws)
        self._adaptive = Adaptive(promotion=promotion)
        self._quick: Live | None = None
        self._projection: Skill | None = None
        self._warmup: list[Played] = []
        ordered = sorted(games, key=lambda g: (g.contest.at, g.contest.event))
        for _, day in groupby(ordered, key=lambda g: g.contest.at):
            self.learn_day(list(day))

    @property
    def prior(self) -> int:
        return self._adaptive.prior

    @property
    def draws(self) -> int:
        return self._adaptive.draws

    @property
    def counts(self) -> Counter[str]:
        return self._adaptive.counts

    def _match(self, game: Contest) -> _Match:
        game = _scores_only(game)
        adaptive = self._adaptive.forecast(game)
        if self._quick is None:
            self._quick = Live(self._warmup)
            self._warmup = []
        # Skill.forecast advances the clock, including between-season carry.
        # Only advance a disposable copy. Many fixtures share the same date.
        view = self._projection
        if view is None or (view.at, view.season) != (game.at, game.season):
            self._projection = view = self._quick.snapshot()
        quick = view.forecast(game)
        entrant = ""
        if self._adaptive._late():
            entrant = "promoted" if self._adaptive._opening(game) else "other"
        a, b = any_sport.names(game)
        return _Match(
            game,
            Chances(quick.home, quick.draw, quick.away),
            adaptive,
            (self.counts[a], self.counts[b]),
            self.prior,
            self.draws,
            self._adaptive._scale,
            entrant,
        )

    def components(self, game: Contest) -> tuple[Chances, Chances, Chances]:
        """Quick, Adaptive and Blend probabilities on exactly the same history."""
        m = self._match(game)
        return m.quick, m.adaptive, self._mix.forecast(m)

    def forecast(self, game: Contest) -> Chances:
        return self.components(game)[2]

    def learn_day(self, today: list[Played]) -> None:
        if self._mix.draw_mode == "never" and any(g.margin == 0 for g in today):
            raise ValueError("Draws are disabled but the history contains a draw")
        # Keep the inputs scores-only even if the caller has richer records.
        games = [Played(_scores_only(g.contest), g.margin, g.ready) for g in today]
        games.sort(key=lambda g: g.contest.event)
        before = self.prior
        can_score = before >= 2 and before > self.draws
        rows = [(self._match(g.contest), g.margin) for g in games] if can_score else []
        # Adaptive validates the complete batch before changing ratings.
        self._adaptive.learn_day(games)
        self._projection = None
        self._mix.learn_day(rows)
        if self._quick is None:
            self._warmup.extend(games)
        elif before < LEAST <= self.prior:
            # Start the standard Quick refit schedule at exactly the same
            # cutoff as replay, independent of requests for earlier fixtures.
            self._warmup = self._quick.games + games
            self._quick = None
        else:
            for g in games:
                self._quick.learn(g)
