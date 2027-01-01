"""Combine Quick and Adaptive forecasts from the released results of one league.

The win model is conditional on the game being decided. A separate model assigns
draw mass, so a venue or strength correction cannot invent draws in a knockout.
All corrections use pre-update predictions from complete earlier dates.
"""

from bisect import bisect_right, insort
from collections import Counter, defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import groupby
from math import copysign, erf, exp, fsum, lgamma, log, sqrt
from typing import NamedTuple

from . import any_sport
from .adapt import LEAST, Live, Played
from .adaptive import Adaptive, Chances
from .football_ratings import CollegeGapRatings, CollegeScheduleRatings, FootballOdds
from .skill import Contest, Skill


class _Sport(NamedTuple):
    draw: float
    edge: float
    slope: float
    adaptive: float
    penalty: int | None
    rest: float = 0.0
    margin_floor: float = 0.0
    draw_pool: int = 0
    opposition: float = 0.0
    promoted_wins: int = 4
    tour_confidence: bool = False
    opponent_gaps: bool = False
    tour_records: bool = False
    tour_field: bool = False
    tour_losses: bool = False
    tour_breaks: bool = False
    tour_activity: bool = False
    tour_balance: bool = False
    tour_frequency: bool = False
    tour_runs: bool = False
    tour_follow: bool = False
    tour_exits: bool = False
    opening_margin: float = 0.0
    college_mix: bool = False
    college_home: bool = False
    infer_draw_rate: bool = False
    draw_spacing: bool = False
    draw_width: bool = False
    draw_totals: bool = False
    draw_balance: bool = False
    draw_home: bool = False
    draw_odds: bool = False
    soccer_history: bool = False
    soccer_pace: bool = False
    hockey_split: bool = False
    afl_draw_odds: bool = False
    hockey_odds: bool = False
    hockey_confidence: bool = False
    recalibration_weight: float = 0.0
    afl_balance: bool = False


# Starting values, not estimates fitted to the file being forecast. Edge is in
# log odds for an evenly matched game that does not end level. A sport supplies
# one prior. Penalty is the number of games of shrinkage toward average
# strength in the margin rating. Tennis uses appearances instead.
_SPORTS = {
    "other": _Sport(
        0.10,
        0.25,
        1.00,
        0.35,
        8,
        infer_draw_rate=True,
        draw_spacing=True,
        draw_width=True,
        draw_totals=True,
        recalibration_weight=0.20,
    ),
    "soccer": _Sport(
        0.25,
        0.45,
        1.00,
        0.35,
        6,
        draw_pool=200,
        promoted_wins=5,
        draw_balance=True,
        draw_home=True,
        draw_odds=True,
        soccer_history=True,
        soccer_pace=True,
    ),
    "handball": _Sport(0.07, 0.40, 1.00, 0.40, 3),
    "basketball": _Sport(0.00, 0.40, 1.05, 0.35, 12, rest=0.25),
    "baseball": _Sport(0.001, 0.16, 0.90, 0.06, 60, margin_floor=0.50),
    "ice-hockey": _Sport(
        0.12,
        0.35,
        0.93,
        0.12,
        16,
        rest=0.16,
        hockey_split=True,
        hockey_odds=True,
        hockey_confidence=True,
    ),
    "american-football": _Sport(0.005, 0.30, 1.00, 0.35, 8, opening_margin=0.60),
    "college-football": _Sport(0.005, 0.30, 1.00, 0.35, 8, college_mix=True, college_home=True),
    "australian-football": _Sport(0.01, 0.30, 1.00, 0.40, 3, afl_draw_odds=True, afl_balance=True),
    "tennis": _Sport(
        0.00,
        0.00,
        1.00,
        0.05,
        None,
        opposition=0.25,
        tour_confidence=True,
        opponent_gaps=True,
        tour_records=True,
        tour_field=True,
        tour_losses=True,
        tour_breaks=True,
        tour_activity=True,
        tour_balance=True,
        tour_frequency=True,
        tour_runs=True,
        tour_follow=True,
        tour_exits=True,
    ),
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


def _shift_win_odds(p: Chances, shift: float) -> Chances:
    """Apply a log-odds change without changing the draw probability."""
    win = p.home / (p.home + p.away * exp(-shift))
    return Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def _unknown_draw_rate(games: int, draws: int, ratio: float | None = None) -> float:
    """Estimate the draw rate for a league with no sport label."""
    # Each beta prior is worth 80 games. The common beta
    # denominator cancels in the evidence ratio. Normalize in log space.
    starts = (0.4, 8, 20)
    wins = games - draws
    evidence = [
        lgamma(draws + a) - lgamma(a) + lgamma(wins + 80 - a) - lgamma(80 - a) for a in starts
    ]
    best = max(evidence)
    weights = [exp(x - best) for x in evidence]
    discount = 1.0
    if ratio is not None:
        # A small scoring step favors rare draws. Near-uniform margins
        # may encode just the winner, so don't read them as a wide step.
        strength = min(1.0, wins / 10)
        uniform = min(1.0, max(0.0, (ratio - 0.85) / 0.15))
        spacing = min(1.0, max(0.0, (ratio - 0.10) / 0.40)) * (1 - uniform)
        weights[1] *= 1 + strength * (6 * spacing * (1 - spacing) - 0.8)
        weights[2] *= 1 + strength * (4 * spacing**2 - 0.8)
        if not draws:
            discount -= 0.75 * strength * uniform
    prior = sum(a * w for a, w in zip(starts, weights, strict=True)) / sum(weights)
    return discount * (draws + prior) / (games + 80)


class _Scoring(NamedTuple):
    relative: float
    games: float
    goals: float
    this_season: int

    def hockey_draw(self, p: Chances) -> Chances:
        # Keep the decisive odds after the heavy-loss correction. A tie
        # cannot become the favorite, even in a very low-scoring league.
        if p.draw >= 1 / 3 or abs(p.home - p.away) <= 1e-15:
            return p
        average = (self.goals + 60) / (self.games + 10)
        gap = (p.home - p.away) / (p.home + p.away)
        target = 0.16 * sqrt(6 / (average * self.relative)) * (1 - 0.30 * gap**2)
        change = 100 / (400 + self.this_season) * (target - p.draw)
        draw = p.draw + min(_clip(change, 0.025), (1 / 3 - p.draw) / 2)
        scale = (1 - draw) / (1 - p.draw)
        return Chances(p.home * scale, draw, p.away * scale)


class _ScheduleOdds(NamedTuple):
    target: float
    weight: float
    busy: bool

    def adjust(self, p: Chances) -> Chances:
        z = log(p.home / p.away)
        # On a short turnaround, keep the stronger team and any exact tie.
        cap = min(0.25, abs(z) / 2) if self.busy else 0.25
        shift = _clip(self.weight * (self.target - z), cap)
        return _shift_win_odds(p, shift) if shift else p


class _DrawScoring(NamedTuple):
    pace: float
    spread: float
    mean_total: float


class _Match(NamedTuple):
    game: Contest
    quick: Chances
    adaptive: Chances
    seen: tuple[int, int]
    prior: int
    draws: int
    scale: float
    entrant: str
    rest_edge: int = 0
    margin_logit: float | None = None
    experience: float = 0.0
    tour: float | None = None
    football: FootballOdds | None = None
    opposition: float = 0.0
    win_record: float | None = None
    step: float | None = None
    workload: float = 0.0
    surprise: float = 0.0
    opponent_gap: float = 0.0
    opponent_debut: float = 0.0
    baseball_target: float | None = None
    afl_load: float = 0.0
    basketball_gap: float = 0.0
    basketball_standings: float = 0.0
    basketball_venue: float = 0.0
    tour_loss_edge: int = 0
    nfl_target: tuple[int, float] | None = None
    monday_wins: float = 0.0
    baseball_schedule: float | None = None
    hockey_losses: float = 0.0
    tour_breaks: float = 0.0
    tour_active: int | None = None
    soccer_pace: float | None = None
    soccer_venue: float = 0.0
    hockey_scoring: _Scoring | None = None
    hockey_shift: float = 0.0
    tour_balance: float = 0.0
    soccer_spread: float = 0.0
    other_scoring: _DrawScoring | None = None
    tour_frequency: float = 0.0
    tour_runs: float = 0.0
    tour_follow: float = 0.0
    tour_exits: float = 0.0
    other_schedule: _ScheduleOdds | None = None
    afl_balance: float = 0.0
    runs_allowed: float = 0.0


class _SeasonTotals:
    """League and team totals with half weight on the previous season."""

    def __init__(self):
        self.season = None
        self.current = {}
        self.previous = {}

    def add(self, game: Contest, value: float | None) -> None:
        if game.season != self.season:
            self.previous, self.current = self.current, {}
            self.season = game.season
        if value is not None:
            for key in (None, *any_sport.names(game)):
                count, total = self.current.get(key, (0, 0.0))
                self.current[key] = count + 1, total + value

    def counts(self, season: str, key: str | None) -> tuple[float, float]:
        same = season == self.season
        previous = self.previous if same else self.current
        n, value = self.current.get(key, (0, 0.0)) if same else (0, 0.0)
        past_n, past_value = previous.get(key, (0, 0.0))
        return n + past_n / 2, value + past_value / 2


class _SquaredMargins(_SeasonTotals):
    def learn_day(self, games: list[Played]) -> None:
        for g in games:
            self.add(g.contest, g.margin**2)

    def difference(self, game: Contest) -> float:
        matches, squares = self.counts(game.season, None)
        if not squares:
            return 0.0

        def ratio(team):
            n, total = self.counts(game.season, team)
            # Add 20 games at the league mean squared margin.
            return (total / squares * matches + 20) / (n + 20)

        home, away = any_sport.names(game)
        return ratio(away) - ratio(home)


class _GoalTotals(_SeasonTotals):
    """Goals by both sides in a team's games relative to the league average."""

    def learn_day(self, games: list[Played]) -> None:
        for g in games:
            # A margin alone cannot distinguish a 0-0 from a 3-3.
            valid = g.total is not None and abs(g.margin) <= g.total <= 1e140
            self.add(g.contest, g.total if valid else None)

    def hockey_shift(self, game: Contest) -> float:
        """Compare this season's goals per game with five games at the league mean."""
        if game.neutral or game.season != self.season:
            return 0.0
        games, goals = self.current.get(None, (0, 0.0))
        home, away = any_sport.names(game)
        if goals < 1e-140 or home not in self.current or away not in self.current:
            return 0.0

        def rate(team: str) -> float:
            count, total = self.current[team]
            return (total + 5 * goals / games) / (count + 5)

        return _clip(0.20 * log(rate(away) / rate(home)), 0.10)

    def estimate(self, game: Contest) -> _Scoring | None:
        games, goals = self.counts(game.season, None)
        if goals < 1e-140:
            return None
        league = goals / games

        def ratio(team):
            n, g = self.counts(game.season, team)
            return (g + 20 * league) / ((n + 20) * league)

        home, away = any_sport.names(game)
        this_season = self.current.get(None, (0, 0.0))[0] if game.season == self.season else 0
        return _Scoring(sqrt(ratio(home) * ratio(away)), games, goals, this_season)

    def pace(self, game: Contest) -> float | None:
        scoring = self.estimate(game)
        return scoring.relative if scoring else None


class _OtherScoring:
    """Use relative totals and margins, independent of the league's scoring units."""

    def __init__(self):
        self.totals = _GoalTotals()
        self.margins = _SquaredMargins()

    def learn_day(self, games: list[Played]) -> None:
        self.totals.learn_day(games)
        self.margins.learn_day(games)

    def estimate(self, game: Contest) -> _DrawScoring | None:
        scoring = self.totals.estimate(game)
        if scoring is None:
            return None
        return _DrawScoring(
            scoring.relative, self.margins.difference(game), scoring.goals / scoring.games
        )


class _HockeyLosses:
    """Keep loss sizes so a new league scale can change which defeats count."""

    def __init__(self):
        self.games: Counter[tuple[str, str]] = Counter()
        self.losses: dict[tuple[str, str], list[float]] = defaultdict(list)

    def learn_day(self, games: list[Played]) -> None:
        for result in games:
            game = result.contest
            home, away = any_sport.names(game)
            self.games[game.season, home] += 1
            self.games[game.season, away] += 1
            if result.margin:
                loser = away if result.margin > 0 else home
                insort(self.losses[game.season, loser], abs(result.margin))

    def adjustment(self, game: Contest, scale: float) -> float:
        home, away = ((game.season, name) for name in any_sport.names(game))
        if not scale or not self.games[home] or not self.games[away]:
            return 0.0

        def rate(team: tuple[str, str]) -> float:
            losses = self.losses.get(team, [])
            heavy = len(losses) - bisect_right(losses, 1.5 * scale)
            return heavy / (10 + self.games[team])

        return 0.20 * (rate(away) - rate(home))


class _MondayWins:
    """Monday wins among the last three games of each team's season."""

    def __init__(self):
        self.teams: dict[str, tuple[str, deque[float]]] = {}

    def learn_day(self, games: list[Played]) -> None:
        appearances: Counter[tuple[str, str]] = Counter()
        wins: Counter[tuple[str, str]] = Counter()
        for g in games:
            c = g.contest
            # Unix day zero was a Thursday. The first Monday was day four.
            monday = (c.at // any_sport.DAY) % 7 == 4
            home, away = any_sport.names(c)
            for team, margin in ((home, g.margin), (away, -g.margin)):
                appearances[team, c.season] += 1
                if monday and margin > 0:
                    wins[team, c.season] += 1
        for (team, season), count in appearances.items():
            if team not in self.teams or self.teams[team][0] != season:
                self.teams[team] = season, deque(maxlen=3)
            # Split credit evenly if the three-game cutoff falls within a date.
            self.teams[team][1].extend([wins[team, season] / count] * min(3, count))

    def difference(self, game: Contest) -> float:
        h, a = (self.teams.get(t) for t in any_sport.names(game))
        if not h or not a or h[0] != game.season or a[0] != game.season:
            return 0.0
        return sum(h[1]) - sum(a[1])


class _FootballMargins:
    """American football point differentials, reset for each team at a new season."""

    def __init__(self):
        self.teams: dict[str, tuple[str, int, float]] = {}

    def _record(self, team: str, season: str) -> tuple[int, float]:
        row = self.teams.get(team)
        return (row[1], row[2]) if row and row[0] == season else (0, 0.0)

    def learn_day(self, games: list[Played]) -> None:
        for g in games:
            game = g.contest
            home, away = any_sport.names(game)
            for team, margin in ((home, g.margin), (away, -g.margin)):
                n, total = self._record(team, game.season)
                self.teams[team] = game.season, n + 1, total + margin

    def target(
        self, game: Contest, scale: float, seen: tuple[int, int], quick: Chances
    ) -> tuple[int, float] | None:
        (h, home), (a, away) = (self._record(t, game.season) for t in any_sport.names(game))
        if not min(h, a) or not scale:
            return None
        season = 2 * (home / (h + 4) - away / (a + 4)) / scale
        if not game.neutral:
            season += _SPORTS["american-football"].edge
        # Quick gets half the weight at 16 previous-season games per team.
        previous = min(seen[0] - h, seen[1] - a)
        target = (16 * season + previous * _logit(_win(quick))) / (16 + previous)
        return min(h, a), target


@dataclass
class _BaseballSeason:
    games: int = 0
    record: float = 0.0
    margin: float = 0.0
    venue: float = 0.0
    opponents: Counter[str] = field(default_factory=Counter)


class _BaseballRecords:
    """Season wins minus losses with an allowance for unbalanced venues."""

    def __init__(self):
        self.season: str | None = None
        self.current: dict[str, _BaseballSeason] = {}
        self.previous: dict[str, _BaseballSeason] = {}
        self.use_schedule = True

    def learn_day(self, games: list[Played]) -> None:
        for g in games:
            c = g.contest
            if self.season != c.season:
                self.previous, self.current = self.current, {}
                self.season = c.season
            value = (g.margin > 0) - (g.margin < 0)
            edge = 0.0 if c.neutral else _SPORTS["baseball"].edge / 2
            home, away = any_sport.names(c)
            for team, opponent, side in ((home, away, 1), (away, home, -1)):
                if team not in self.current:
                    self.current[team] = _BaseballSeason()
                row = self.current[team]
                row.games += 1
                row.record += side * (value - edge)
                row.margin += side * g.margin
                row.venue += side * edge
                row.opponents[opponent] += 1

    def _history(self, team: str, season: str):
        # Projecting a new season must not roll the saved records forward.
        if self.season == season:
            if team in self.current:
                yield self.current[team], 1
            earlier = self.previous
        else:
            earlier = self.current
        if team in earlier:
            yield earlier[team], 3

    def _rate(self, team: str, season: str) -> float | None:
        rows = list(self._history(team, season))
        if not rows:
            return None
        total = sum(row.record / div for row, div in rows)
        return total / (60 + sum(row.games / div for row, div in rows))

    def schedule_target(self, game: Contest, scale: float) -> float | None:
        if not self.use_schedule or not scale:
            return None

        def strength(team: str, adjust: bool) -> float | None:
            total = games = 0.0
            for row, div in self._history(team, game.season):
                # The record already subtracts half the venue effect. Use
                # the other half for margins, all in today's scoring units.
                total += (row.record + row.margin / scale - row.venue) / div
                games += row.games / div
                if adjust:
                    total += (
                        fsum(
                            count * (strength(rival, False) or 0.0)
                            for rival, count in row.opponents.items()
                        )
                        / div
                    )
            return total / (60 + games) if games else None

        home, away = (strength(t, True) for t in any_sport.names(game))
        if home is None or away is None:
            return None
        return home - away + (0 if game.neutral else _SPORTS["baseball"].edge)

    def target(self, game: Contest) -> float | None:
        h, a = (self._rate(t, game.season) for t in any_sport.names(game))
        if h is None or a is None:
            return None
        return 2 * (h - a) + (0 if game.neutral else _SPORTS["baseball"].edge)

    @staticmethod
    def adjust(p: Chances, target: float, weight: float = 0.25) -> Chances:
        if p.home == p.away:
            return p
        z = log(p.home / p.away)
        shift = _clip(weight * (target - z), min(0.20, abs(z) / 2))
        win = _chance(z + shift)
        new = Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))
        # Even with the same stronger team, a draw can be a joint favorite.
        if any((x == max(p)) != (y == max(new)) for x, y in zip(p, new, strict=True)):
            return p
        return new


class _RunsAllowed:
    """Compare runs allowed five, ten and fifteen games ago with this season's mean."""

    def __init__(self):
        self.season: str | None = None
        self.games = 0
        self.runs = 0.0
        self.recent: dict[str, deque[tuple[float, float] | None]] = {}

    def learn_day(self, games: list[Played]) -> None:
        appearances = Counter(
            (g.contest.season, t) for g in games for t in any_sport.names(g.contest)
        )
        for g in games:
            c = g.contest
            if self.season != c.season:
                self.season = c.season
                self.recent.clear()
                self.runs = 0.0
                self.games = 0
            total = g.total if g.total is not None and abs(g.margin) <= g.total <= 1e140 else None
            if total is not None:
                self.games += 1
                self.runs += total
            for team, sign in zip(any_sport.names(c), (1, -1), strict=True):
                # Both legs count toward the lag. Neither is selected by file order.
                entry = None
                if total is not None and appearances[c.season, team] == 1:
                    entry = c.at, (total - sign * g.margin) / 2
                self.recent.setdefault(team, deque(maxlen=15)).append(entry)

    def shift(self, game: Contest) -> float:
        if game.neutral or game.season != self.season or self.runs < 1e-140:
            return 0.0
        home, away = any_sport.names(game)
        if home not in self.recent or away not in self.recent:
            return 0.0
        mean = self.runs / (2 * self.games)

        def value(team: str) -> float:
            past = self.recent[team]
            terms = []
            for lag, days in ((5, 7), (10, 14), (15, 21)):
                if len(past) >= lag and (entry := past[-lag]) is not None:
                    when, allowed = entry
                    if lag * any_sport.DAY <= game.at - when <= days * any_sport.DAY:
                        terms.append(max(-3.0, 1 - allowed / mean))
            return fsum(terms) / 3

        return 0.04 * (value(home) - value(away))


class _BasketballForm:
    """Season totals of capped scoring margins relative to pregame expectations."""

    def __init__(self):
        self.totals: dict[str, tuple[str, float]] = {}

    def _total(self, name: str, season: str) -> float:
        last = self.totals.get(name)
        return last[1] if last and last[0] == season else 0.0

    def adjustment(self, game: Contest) -> float:
        home, away = (self._total(t, game.season) for t in any_sport.names(game))
        return _clip(0.01 * (home - away), 0.20)

    def learn_day(self, rows: list[tuple[_Match, float]], mix: "_Adjustments") -> None:
        errors = defaultdict(list)
        for match, margin in rows:
            # Measure misses against the same original forecast even when the
            # team already has a correction. Include rest and weekly workload.
            p = mix.forecast(
                match._replace(
                    surprise=0.0, basketball_gap=0.0, basketball_standings=0.0, basketball_venue=0.0
                )
            )
            error = _clip(2 * margin / match.scale, 1) - (p.home - p.away)
            home, away = any_sport.names(match.game)
            errors[home, match.game.season].append(error)
            errors[away, match.game.season].append(-error)
        for (team, season), values in errors.items():
            # Every game on the date uses the same earlier total.
            kept = 0.975 ** len(values) * self._total(team, season)
            self.totals[team] = (season, kept + fsum(values))


class _BasketballGaps:
    """Season totals of absolute pregame win probability differences."""

    def __init__(self):
        self.totals: dict[str, tuple[str, float]] = {}

    def _total(self, team: str, season: str) -> float | None:
        last = self.totals.get(team)
        return last[1] if last and last[0] == season else None

    def adjustment(self, game: Contest) -> float:
        home, away = (self._total(t, game.season) for t in any_sport.names(game))
        if home is None or away is None:
            return 0.0
        return _clip(0.01 * (away - home), 0.15)

    def learn_day(self, rows: list[tuple[_Match, float]], mix: "_Adjustments") -> None:
        gaps = defaultdict(list)
        for match, _ in rows:
            # Include form and schedule effects, but never feed this shift back.
            p = mix.forecast(
                match._replace(basketball_gap=0.0, basketball_standings=0.0, basketball_venue=0.0)
            )
            for team in any_sport.names(match.game):
                gaps[team, match.game.season].append(abs(p.home - p.away))
        for (team, season), values in gaps.items():
            prior = self._total(team, season) or 0.0
            self.totals[team] = season, prior + fsum(values)


class _BasketballStandings:
    """Season win rates for the late-season adjustment to decisive odds."""

    def __init__(self):
        self.records: dict[tuple[str, str], tuple[int, float]] = {}

    def learn_day(self, games: list[Played]) -> None:
        for result in games:
            game = result.contest
            home, away = any_sport.names(game)
            credit = 1.0 if result.margin > 0 else 0.0 if result.margin < 0 else 0.5
            for team, won in ((home, credit), (away, 1 - credit)):
                key = game.season, team
                count, wins = self.records.get(key, (0, 0.0))
                self.records[key] = count + 1, wins + won

    def _value(self, season: str, team: str) -> float | None:
        count, wins = self.records.get((season, team), (0, 0.0))
        if not count:
            return None
        rate = wins / count
        even = max(0, 1 - abs(rate - 0.50) / 0.15)
        low = max(0, 1 - abs(rate - 0.30) / 0.15)
        return min(1, max(0, (count - 30) / 40)) * (even - low)

    def adjustment(self, game: Contest) -> float:
        home, away = (self._value(game.season, t) for t in any_sport.names(game))
        if home is None or away is None:
            return 0.0
        return 0.10 * (home - away)


class _BasketballVenue:
    """Home advantage from the combined margins of both teams this season."""

    def __init__(self):
        # At most 20 dates can contribute to a team's last 20 games.
        self.days: dict[tuple[str, str], deque[list[float]]] = {}

    def learn_day(self, games: list[Played]) -> None:
        margins = defaultdict(list)
        for result in games:
            game = result.contest
            home, away = any_sport.names(game)
            margins[game.season, home].append(result.margin)
            margins[game.season, away].append(-result.margin)
        for key, values in margins.items():
            if key not in self.days:
                self.days[key] = deque(maxlen=20)
            self.days[key].append(values)

    def _average(self, season: str, name: str, scale: float) -> float | None:
        history = self.days.get((season, name))
        if not history:
            return None
        remaining = 20
        total = 0.0
        for day in reversed(history):
            # Give the oldest date proportional weight if the cutoff splits it.
            weight = min(1.0, remaining / len(day))
            total += weight * fsum(_clip(margin / scale, 2) for margin in day)
            remaining -= len(day)
            if remaining <= 0:
                break
        return total / (4 + 20 - max(remaining, 0))

    def adjustment(self, game: Contest, scale: float, quick: Chances, adaptive: Chances) -> float:
        if game.neutral or not scale:
            return 0.0
        home, away = (self._average(game.season, t, scale) for t in any_sport.names(game))
        if home is None or away is None:
            return 0.0
        edge = home + away
        # Avoid reinforcing a side already favored by both components.
        if edge > 0 and quick.home > quick.away and adaptive.home > adaptive.away:
            return 0.0
        if edge < 0 and quick.away > quick.home and adaptive.away > adaptive.home:
            return 0.0
        return _clip(0.15 * edge, 0.15)


class _Workload:
    """Basketball games in the previous week, weighted by closeness of score."""

    def __init__(self):
        self.teams: dict[str, deque[tuple[float, str, float]]] = defaultdict(deque)

    def learn_day(self, games: list[Played]) -> None:
        for result in games:
            game = result.contest
            for name in any_sport.names(game):
                week = self.teams[name]
                while week and game.at - week[0][0] > 7 * any_sport.DAY:
                    week.popleft()
                week.append((game.at, game.season, abs(result.margin)))

    def _count(self, name: str, game: Contest, scale: float) -> float | None:
        # A future fixture must not evict earlier games needed by a nearer one.
        weights = [
            min(1.0, max(0.0, (2 - margin / scale) / 1.5))
            for when, season, margin in self.teams.get(name, ())
            if season == game.season and 0 < game.at - when <= 7 * any_sport.DAY
        ]
        return fsum(weights) if weights else None

    def adjustment(self, game: Contest, scale: float) -> float:
        if not scale:
            return 0.0
        home, away = (self._count(name, game, scale) for name in any_sport.names(game))
        # No recent game may indicate missing coverage. A recorded blowout
        # with zero weight is still evidence of a game.
        if home is None or away is None:
            return 0.0
        return _clip(0.03 * (away - home), 0.15)


class _AflSchedule:
    """Recent fixture dates and season counts of home and away appearances."""

    def __init__(self):
        self.teams: dict[str, deque[tuple[float, str]]] = defaultdict(deque)
        self.roles: Counter[tuple[str, str, int]] = Counter()

    def learn_day(self, games: list[Played]) -> None:
        for result in games:
            game = result.contest
            for role, team in enumerate(any_sport.names(game)):
                if not game.neutral:
                    self.roles[game.season, team, role] += 1
                dates = self.teams[team]
                while dates and game.at - dates[0][0] > 31 * any_sport.DAY:
                    dates.popleft()
                dates.append((game.at, game.season))

    def balance(self, game: Contest) -> float:
        if game.neutral:
            return 0.0
        total = 0.0
        for team in any_sport.names(game):
            home = self.roles[game.season, team, 0]
            away = self.roles[game.season, team, 1]
            if home + away == 0:
                return 0.0
            total += (home - away) / (home + away + 4)
        return total

    def _count(self, team: str, game: Contest) -> float | None:
        # A missing result or long break makes the comparison less useful.
        # Only learning can expire entries. Forecast dates may be out of order.
        count = 0.0
        recent = False
        for when, season in self.teams.get(team, ()):
            if season != game.season or when >= game.at:
                continue
            days = (game.at - when) / any_sport.DAY
            recent |= days <= 11
            # Average the fixture counts for 28, 29, 30 and 31 days.
            count += sum(days <= length for length in range(28, 32)) / 4
        return count if recent else None

    def adjustment(self, game: Contest) -> float:
        home, away = (self._count(team, game) for team in any_sport.names(game))
        if home is None or away is None:
            return 0.0
        return 0.15 * _clip(away - home, 1)


class _Records:
    """Basketball wins minus losses over at most 60 earlier appearances."""

    def __init__(self):
        self.teams: dict[str, deque[float]] = {}

    def _rate(self, name: str) -> float:
        games = self.teams[name]
        return fsum(games) / (len(games) + 2)

    def difference(self, home: str, away: str) -> float | None:
        if home not in self.teams or away not in self.teams:
            return None
        return self._rate(home) - self._rate(away)

    def learn_day(self, games: list[Played]) -> None:
        latest = defaultdict(list)
        for g in games:
            home, away = any_sport.names(g.contest)
            win = 1 if g.margin > 0 else -1 if g.margin < 0 else 0
            latest[home].append(win)
            latest[away].append(-win)
        for name, results in latest.items():
            # The cutoff can split a date. Give each game its day's mean so
            # the record is independent of the order of same-day fixtures.
            if name not in self.teams:
                self.teams[name] = deque(maxlen=60)
            self.teams[name].extend([sum(results) / len(results)] * len(results))


class _Meeting(NamedTuple):
    at: float
    outcome: int  # Win, draw or loss for this player (+1, 0 or −1).
    strength: float
    gap: float | None  # Opponent's elapsed seconds, or None for a debut.
    player_gap: float | None  # This player's elapsed seconds before the whole date.
    run_edge: int  # Sign of opponent's run length minus this player's, before play.
    opponent: str
    opponent_record: tuple[int, int]  # Games and net wins through the entire meeting date.


class _TourStats(NamedTuple):
    activity: float
    opposition: float
    gap: float
    debuts: float
    breaks: float
    record: float
    frequency: float
    runs: float
    follow: float
    exits: float


class _Tour:
    """Tennis activity and the strength of recent opponents when they were faced."""

    def __init__(self):
        self.elo: dict[str, float] = {}
        self.last_nonloss: dict[str, float] = {}
        # Match time, opponent Elo and opponent inactivity, all as of that date.
        # A missing gap marks a first appearance, distinct from a long break.
        self.history: dict[str, deque[_Meeting]] = defaultdict(deque)
        self.run_lengths: dict[str, int] = {}
        self.records: dict[str, tuple[int, int]] = {}

    def _activity(self, name: str, at: float) -> _TourStats:
        # Querying a distant fixture must not evict evidence for nearer ones.
        count = 0
        debuts = breaks = active = net = 0
        matches = returns = wins = run_edges = 0
        losses = loss_edges = 0
        recent, year, gaps, later = [], [], [], []
        for meeting in reversed(self.history.get(name, ())):
            when, outcome, strength, gap, player_gap, run_edge, opponent, record = meeting
            elapsed = at - when
            if elapsed > 365 * any_sport.DAY:
                break
            if elapsed > 0 and outcome > 0:
                wins += 1
                run_edges += run_edge
            elif elapsed > 0 and outcome < 0:
                losses += 1
                loss_edges += run_edge
            net += outcome
            year.append(strength)
            debuts += gap is None
            gaps.append(1.0 if gap is None else min(1.0, gap / (60 * any_sport.DAY)))
            if player_gap is None or player_gap > 3 * any_sport.DAY:
                breaks += 1
                active += gap is not None and gap <= 3 * any_sport.DAY
            if 0 < elapsed <= 90 * any_sport.DAY:
                matches += 1
                returns += player_gap is None or player_gap > 4 * any_sport.DAY
                # Subtract the opponent's end-of-date record to exclude both
                # the meeting and every other match played on that date.
                games, score = self.records[opponent]
                later.append((score - record[1]) / (8 + games - record[0]))
            if elapsed <= 60 * any_sport.DAY:
                count += 1
            if elapsed <= 10 * any_sport.DAY:
                recent.append(strength)
        activity = 0.015 * count + 0.20 * fsum(recent) / (1 + len(recent))
        weight = 2 + len(year)
        return _TourStats(
            activity,
            fsum(year) / weight,
            fsum(gaps) / weight,
            debuts / weight,
            active / (breaks + 2),
            net / (4 + len(year)),
            returns / (matches + 2),
            run_edges / (wins + 2),
            fsum(later) / (matches + 2),
            loss_edges / (losses + 2),
        )

    def features(self, game: Contest) -> _TourStats:
        home, away = any_sport.names(game)
        h, a = self._activity(home, game.at), self._activity(away, game.at)
        # A shorter gap indicates an opponent who had played more recently.
        return _TourStats(
            h.activity - a.activity,
            h.opposition - a.opposition,
            a.gap - h.gap,
            a.debuts - h.debuts,
            h.breaks - a.breaks,
            h.record + a.record,
            h.frequency - a.frequency,
            h.runs - a.runs,
            h.follow + a.follow,
            h.exits - a.exits,
        )

    def active(self, name: str, at: float) -> bool:
        gap = self._gap(name, at)
        return gap is not None and 0 < gap <= 4 * any_sport.DAY

    def recent_loss(self, name: str, at: float) -> bool:
        """Played in the last four days and lost every match in the last week."""
        if not self.active(name, at):
            return False
        last = self.last_nonloss.get(name)
        return last is None or at - last > 7 * any_sport.DAY

    def _gap(self, name: str, at: float) -> float | None:
        history = self.history.get(name)
        return at - history[-1].at if history else None

    def learn_day(self, games: list[Played]) -> None:
        # Use one snapshot of opponent ratings for the entire date, even when
        # a player appears twice. A tie earns half a win.
        at = games[0].contest.at
        errors = defaultdict(list)
        meetings = []
        # A run continues through gaps of up to four calendar days. Freeze
        # both lengths until every match on this date has been recorded.
        runs = {
            player: self.run_lengths[player] if self.active(player, at) else 0
            for game in games
            for player in any_sport.names(game.contest)
        }
        # Freeze cumulative records after the whole date, before storing
        # any opponent snapshots. Draws add one match and zero net wins.
        for result in games:
            outcome = (result.margin > 0) - (result.margin < 0)
            for name, value in zip(
                any_sport.names(result.contest), (outcome, -outcome), strict=True
            ):
                count, net = self.records.get(name, (0, 0))
                self.records[name] = count + 1, net + value
        for result in games:
            a, b = any_sport.names(result.contest)
            first, second = self.elo.get(a, 0.0), self.elo.get(b, 0.0)
            credit = float(result.margin > 0) if result.margin else 0.5
            error = credit - _chance(first - second)
            errors[a].append(error)
            errors[b].append(-error)
            # A win or draw anywhere on a busy date breaks the losing run.
            if result.margin >= 0:
                self.last_nonloss[a] = at
            if result.margin <= 0:
                self.last_nonloss[b] = at
            gap_a, gap_b = self._gap(a, at), self._gap(b, at)
            outcome = (result.margin > 0) - (result.margin < 0)
            edge = (runs[b] > runs[a]) - (runs[b] < runs[a])
            meetings.append(
                (a, _Meeting(at, outcome, second, gap_b, gap_a, edge, b, self.records[b]))
            )
            meetings.append(
                (b, _Meeting(at, -outcome, first, gap_a, gap_b, -edge, a, self.records[a]))
            )
        for player, meeting in meetings:
            self.history[player].append(meeting)
        for name, residuals in errors.items():
            self.run_lengths[name] = runs[name] + len(residuals)
            shift = 0.35 * fsum(residuals) / len(residuals)
            self.elo[name] = _clip(self.elo.get(name, 0.0) + shift, 4)
            history = self.history[name]
            while at - history[0].at > 365 * any_sport.DAY:
                history.popleft()


class _Rating(NamedTuple):
    value: float
    games: int
    season: str


class _MarginRatings:
    """A regularized opponent adjustment in the same units as the scores."""

    def __init__(self, penalty: int, edge: float):
        self.penalty = penalty
        self.edge = edge
        self.teams: dict[str, _Rating] = {}

    def _before(self, name: str, season: str) -> _Rating:
        past = self.teams.get(name)
        if past is None:
            return _Rating(0.0, 0, season)
        if past.season != season:
            return _Rating(0.65 * past.value, past.games // 2, season)
        return past

    def logit(self, game: Contest, scale: float) -> float:
        home, away = (self._before(t, game.season) for t in any_sport.names(game))
        venue = 0 if game.neutral else self.edge
        return _clip(venue + 2 * (home.value - away.value) / scale, 4)

    def learn_day(self, games: list[Played], scale: float) -> None:
        # Every residual on the date uses the same pre-game strengths and scale.
        errors = defaultdict(list)
        for result in games:
            game = result.contest
            home, away = any_sport.names(game)
            a = self._before(home, game.season)
            b = self._before(away, game.season)
            venue = 0 if game.neutral else self.edge * scale / 2
            margin = _clip(result.margin, 2.5 * scale) if scale else result.margin
            error = margin - (a.value - b.value + venue)
            errors[home, game.season].append(error)
            errors[away, game.season].append(-error)
        for (team, season), residuals in errors.items():
            old = self._before(team, season)
            # Cap experience to keep learning as rosters change.
            count = min(30, old.games + len(residuals))
            update = fsum(residuals) / (self.penalty + max(count, len(residuals)))
            self.teams[team] = _Rating(old.value + update, count, season)


class _SoccerRoles:
    """Track teams that have played exclusively at home or away this season."""

    def __init__(self):
        self.venues: dict[tuple[str, str], set[int]] = defaultdict(set)

    def learn_day(self, games: list[Played]) -> None:
        for g in games:
            c = g.contest
            home, away = any_sport.names(c)
            self.venues[c.season, home].add(0 if c.neutral else 1)
            self.venues[c.season, away].add(0 if c.neutral else -1)

    def adjustment(self, game: Contest, ratings: _MarginRatings) -> float:
        if game.neutral:
            return 0.0
        home, away = any_sport.names(game)
        hosts = self.venues.get((game.season, home))
        visitors = self.venues.get((game.season, away))
        if not hosts or not visitors:
            return 0.0

        def effect(team: str, roles: set[int]) -> float:
            if len(roles) != 1 or 0 in roles:
                return 0.0
            # Use the rating's discounted match count, including prior seasons.
            n = ratings._before(team, game.season).games
            return (0.35 if 1 in roles else -0.35) / (ratings.penalty + n)

        return effect(home, hosts) - effect(away, visitors)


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


@dataclass
class _ScheduleRecord:
    margin: float = 0.0
    venue: int = 0
    last: float = 0.0
    opponents: Counter[str] = field(default_factory=Counter)


class _OtherSchedule:
    """Estimate schedule strength across seasons, using today's league scale."""

    def __init__(self):
        self.records: dict[str, _ScheduleRecord] = defaultdict(_ScheduleRecord)

    def learn_day(self, games: list[Played]) -> None:
        for g in games:
            home, away = any_sport.names(g.contest)
            for team, opponent, sign in ((home, away, 1), (away, home, -1)):
                record = self.records[team]
                record.margin += sign * g.margin
                if not g.contest.neutral:
                    record.venue += sign
                record.last = g.contest.at
                record.opponents[opponent] += 1

    def estimate(
        self, game: Contest, league: Adaptive, recent: dict[str, _Recent]
    ) -> _ScheduleOdds | None:
        home, away = any_sport.names(game)
        scale = league._scale
        seen = min(league.counts[home], league.counts[away])
        if game.neutral or not seen or not scale:
            return None
        days = (game.at - max(self.records[home].last, self.records[away].last)) / any_sport.DAY
        if days <= 0:
            return None

        def total(team: str) -> float:
            record = self.records[team]
            return 2.25 * record.margin / scale - 0.25 * record.venue

        def rating(team: str) -> float:
            # Revisit each opponent once, weighted by the meetings to date.
            opponents = self.records[team].opponents
            schedule = fsum(
                count * total(name) / (4 + league.counts[name]) for name, count in opponents.items()
            )
            signal = recent[team].before(game) if team in recent else 0.0
            # One unexpected result contributes at most 1.8.
            change = copysign(max(0, abs(signal) - 1.8), signal)
            return (total(team) + schedule) / (4 + league.counts[team]) + 0.5 * change

        target = 0.25 + rating(home) - rating(away)
        weight = 100 / (400 + league.prior) * min(1, days / 14) * min(1, seen / 5)
        return _ScheduleOdds(target, weight, days < 7)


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

    def _recalibrate(self, m: _Match, z: float) -> float:
        """For Other, favor Adaptive when earlier forecasts separated the sides well."""
        # Approximate the effective count using the calibration half-life.
        decisive = m.prior - m.draws
        mass = (1 - 0.5 ** (decisive / 2000)) / (1 - 0.5 ** (1 / 2000))
        signal = (self.calibration.ss + self.calibration.slope + 4) / (mass + 60)
        share = min(1, max(0, (signal - 0.03) / 0.09))
        target = (1 - share) * _logit(_win(m.quick)) + share * _logit(_win(m.adaptive))
        return z + _clip(self.profile.recalibration_weight * (target - z), 0.25)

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

    def _draw(self, m: _Match, win: float, *, prior_games: int = 32) -> float:
        if self.draw_mode == "never":
            return 0.0
        rate = self.profile.draw
        if self.draw_mode == "allowed" and not rate:
            rate = 0.10
        if self.profile.infer_draw_rate and self.draw_mode == "auto":
            ratio = None
            if self.profile.draw_spacing and m.step is not None:
                # Remove draws from the denominator of the running mean square.
                ratio = m.step / m.scale * sqrt((m.prior - m.draws) / m.prior)
            average = _unknown_draw_rate(m.prior, m.draws, ratio)
        else:
            average = (m.draws + prior_games * rate) / (m.prior + prior_games)
        # Ties are more likely between equals. Normalize against past matchups.
        shape = 1 - 0.65 * (2 * win - 1) ** 2
        balance = self.balance
        if self.profile.draw_home and m.draws and not m.game.neutral:
            # The 32 prior matchups between equal soccer teams still have
            # a home advantage. Keep their count and adjust only their shape.
            balance -= 32 * 0.65 * (2 * _chance(self.profile.edge) - 1) ** 2
        normalizer = balance + 32
        prior = min(0.99, average * shape * (self.games + 32) / normalizer)
        # Hand off to the models' margin distributions as real draws accrue.
        w = self._weight(m)
        observed = (1 - w) * m.quick.draw + w * m.adaptive.draw
        draw = (32 * prior + m.draws * observed) / (32 + m.draws)
        if self.profile.draw_width and self.draw_mode == "auto" and m.draws and m.step is not None:
            # Estimate the chance of finishing within half a scoring step of zero.
            # Discount this estimate as actual ties accumulate. Repeated margin
            # surprises can also signal greater separation than the ratings imply.
            width = erf(m.step / (2 * sqrt(2) * m.scale))
            target = min(0.99, width * (shape * (self.games + 32) / normalizer))
            share = min(1, 10 * m.draws / m.prior)
            shift = share * 8 / (32 + m.draws) * _clip(target - draw, 0.20)
            shift -= share * 0.05 * draw * min(1, abs(self._trend(m)))
            return draw + shift
        pool = self.profile.draw_pool
        if not pool or not m.draws:
            return draw
        # Soccer draw rates can fluctuate sharply in a short season. Pool
        # more strongly across leagues, fading both for rare ties and as
        # the league's own margin estimates gain evidence.
        pooled = (m.draws + pool * rate) / (m.prior + pool)
        target = min(0.99, pooled * shape * (self.games + 32) / normalizer)
        share = min(1, 10 * m.draws / m.prior)
        weight = 0.75 * share * 0.5 ** (m.prior / 1000)
        draw += weight * (target - draw)
        if self.profile.draw_balance:
            # Soccer draws fall off more sharply in uneven matchups. Limit the
            # extra correction to 2.5 points and fade it with league history.
            factor = shape * (self.games + 32) / normalizer
            gap = _clip(rate * factor**1.5 - draw, 0.10)
            draw += 0.25 * share * 1000 / (1000 + m.prior) * gap
        return draw

    def _project(self, m: _Match) -> tuple[float, float, float]:
        z, adjusted = self._calibrated(m, self._base(m))
        win = _chance(adjusted + self._newcomer(m) + self._change(m))
        return z, adjusted, win

    def _other_draw(self, m: _Match, p: Chances) -> Chances:
        """Refine automatic draws only when ties are common and scoring steps are large."""
        if (
            m.other_scoring is None
            or not m.step
            or not m.scale
            or p.draw >= 1 / 3
            or abs(p.home - p.away) <= 1e-15
        ):
            return p
        rate = m.draws / m.prior
        step = m.step / m.scale * sqrt(1 - rate)
        if rate <= 0.15 or step <= 0.35:
            return p
        share = min(1, (rate - 0.15) / 0.05) * min(1, (step - 0.35) / 0.10)
        # Put more weight on surprises in short histories. Allow more draws
        # between evenly matched teams as the league record grows.
        history = m.prior / (m.prior + 400)
        win = _win(p)
        target = win * (1 - win) + 0.04 * history
        move = 0.25 * _clip(target - p.draw, 0.10)
        move -= 0.20 * (1 - history) * p.draw * min(1, abs(self._trend(m)))
        pace, spread, _ = m.other_scoring
        gap = (p.home - p.away) / (p.home + p.away)
        move += p.draw * (0.10 * gap * spread - 0.25 * (pace - 1))
        return self._move_draw(p, share * move)

    @staticmethod
    def _move_draw(p: Chances, move: float) -> Chances:
        # Keep the draw positive and below one third to preserve the favorite.
        change = _clip(move, 0.025)
        draw = p.draw + min(max(change, -p.draw / 2), (1 / 3 - p.draw) / 2)
        scale = (1 - draw) / (p.home + p.away)
        return Chances(p.home * scale, draw, p.away * scale)

    def _draw_from_totals(self, m: _Match, p: Chances) -> Chances:
        """Use the final winner odds and the league's typical number of scoring steps."""
        scoring = m.other_scoring
        if (
            scoring is None
            or not m.scale
            or not m.step
            or not m.draws
            or p.draw >= 1 / 3
            or abs(p.home - p.away) <= 1e-15
        ):
            return p
        rate = m.draws / m.prior
        step = m.step / m.scale * sqrt(1 - rate)
        if rate <= 0.04 or step <= 0.20:
            return p
        share = min(1, (rate - 0.04) / 0.06) * min(1, (step - 0.20) / 0.10)
        level = scoring.mean_total / m.step
        if level <= 0:
            return p
        # In low-scoring leagues uneven matchups reduce the chance of a
        # draw more sharply. Interpolate between three and six steps.
        low_weight = min(1, max(0, (6 - level) / 3))
        keep = 400 / (400 + m.prior)
        gap = (p.home - p.away) / (p.home + p.away)
        pace = sqrt(scoring.pace)
        low = (0.30 - 0.05 * keep) * (1 - 0.85 * gap**2) / pace
        high = min(0.20, max(0.10, 0.40 / sqrt(level))) * (1 - 0.25 * gap**2) / pace
        # Discount repeated surprises less as the record grows.
        surprise = max(
            (
                abs(self.recent[t].before(m.game))
                for t in any_sport.names(m.game)
                if t in self.recent
            ),
            default=0.0,
        )
        discount = (
            0.15 * p.draw * min(1, max(0, (surprise - 1.8) / 1.2)) * min(1, 200 / m.prior) ** 2
        )
        move = low_weight * (0.25 * _clip(low - p.draw, 0.10) - discount)
        move += (1 - low_weight) * 0.25 * _clip(high - p.draw, 0.10)
        return self._move_draw(p, share * keep * move)

    def forecast(self, m: _Match) -> Chances:
        _, _, win = self._project(m)
        initial = win
        draw = self._draw(m, initial)
        # Only alter decisive odds. Preserve the learned draw rate and the
        # original calibration history used to estimate it.
        if (
            m.margin_logit is not None
            or m.experience
            or m.tour is not None
            or m.win_record is not None
            or m.football is not None
        ):
            z = log(win / (1 - win))
            if m.margin_logit is not None:
                # After 400 games the weight above the sport's floor has halved.
                weight = 0.60 * 400 / (400 + m.prior)
                weight += (1 - weight) * self.profile.margin_floor
                # Use both teams' full records, including previous seasons.
                if self.profile.opening_margin and max(m.seen) < 20:
                    extra = self.profile.opening_margin * (1 - max(m.seen) / 20)
                    weight += (1 - weight) * extra
                z += weight * (m.margin_logit - z)
                if self.profile.recalibration_weight and min(m.seen):
                    z = self._recalibrate(m, z)
            if m.win_record is not None:
                # Some of the win record is already in the margin forecast.
                z += _clip(0.15 * (m.win_record - 0.30 * z), 0.20)
            z += m.experience
            if m.tour is not None:
                # Activity overlaps with strength and lifetime appearances.
                z += _clip(m.tour - 0.15 * z, 0.30)
                z += _clip(self.profile.opposition * m.opposition, 0.25)
                if self.profile.tour_confidence:
                    # Damp strong favorites and short records. With longer
                    # records on both sides, allow more separation near even odds.
                    n = min(m.seen)
                    shift = 0.12 * z * (n - 10) / (n + 10)
                    shift -= 0.20 * copysign(max(0, abs(z) - 1.2), z)
                    z += _clip(shift, 0.30)
                if self.profile.opponent_gaps and draw < 1 / 3:
                    # Fade near even odds so the shift cannot reverse the favorite.
                    z += 0.15 * m.opponent_gap * min(1.0, abs(z) / 0.30)
                if self.profile.tour_records and draw < 1 / 3 and 1 <= min(m.seen) < 5:
                    # Temper short records using the relative number of matches.
                    # Fade when both records are short and preserve close favorites.
                    h, a = m.seen
                    target = (h - a) / (h + a + 1)
                    weight = min(1, max(h, a) / 10) * min(0.15, abs(z) / 2)
                    z += weight * _clip(target - z, 1)
                if self.profile.tour_field and draw < 1 / 3:
                    # Facing more first-time opponents suggests a weaker field.
                    z += min(0.15, abs(z) / 2) * m.opponent_debut
                if self.profile.tour_losses:
                    z += 0.40 * m.tour_loss_edge
            if m.football is not None:
                z = m.football.adjust(z)
                if self.profile.college_mix:
                    # Sharpen the first season. As prior seasons accumulate,
                    # move established matchups toward Quick's decisive odds.
                    short = m.football.short
                    n = min(m.seen)
                    weight = 0.40 * (1 - short) * n / (n + 6)
                    quick = _logit(_win(m.quick))
                    z += _clip(0.15 * short * z + weight * (quick - z), 0.40)
                if self.profile.college_home:
                    # Reduce final home odds after mixing in Quick.
                    z -= m.football.home_reduction
            win = _chance(z)
        if m.rest_edge or m.workload or m.surprise or m.basketball_gap or m.basketball_standings:
            # Keep schedule and basketball form out of calibration updates.
            shift = (
                self.profile.rest * m.rest_edge
                + m.workload
                + m.surprise
                + m.basketball_gap
                + m.basketball_standings
            )
            win = win / (win + (1 - win) * exp(-shift))
        if (
            self.profile.draw_odds
            and m.draws
            and self.draw_mode != "never"
            and not m.game.neutral
            and min(m.seen)
            and draw < 1 / 3
        ):
            # Use the matchup after adjusting for margins. The target
            # stays below one third so a draw cannot become the favorite.
            gap = abs(2 * win - 1)
            target = 0.30 * (1 - gap**2)
            weight = 0.15 * min(1, gap / 0.20)
            draw += _clip(weight * (target - draw), 0.025)
        if (
            self.profile.hockey_odds
            and self.draw_mode == "auto"
            and m.draws
            and min(m.seen)
            and draw < 1 / 3
        ):
            # Use the final matchup, including rest. Rely less on the
            # starting tie rate as the league accumulates results.
            target = 0.16 * (1 - 0.65 * (2 * win - 1) ** 2)
            weight = 0.40 * min(1, 10 * m.draws / m.prior) * 400 / (400 + m.prior)
            draw += weight * (target - draw)
        if self.profile.afl_draw_odds and self.draw_mode == "auto" and min(m.seen) and draw < 1 / 3:
            # Use odds before the monthly schedule shift to lower the chance
            # of a tie between unequal teams. Pool rare draws more strongly.
            pooled = self._draw(m, initial, prior_games=400)
            target = 0.012 * 4 * win * (1 - win)
            revised = 0.75 * pooled + 0.25 * target
            if revised < 1 / 3:
                draw = revised
        if m.afl_load:
            # Shift decisive odds only after computing the automatic draw chance.
            win = win / (win + (1 - win) * exp(-m.afl_load))
        if self.profile.soccer_history and min(m.seen) and m.margin_logit is not None:
            # Leave the draw estimate intact. Early in the league history,
            # lean on Adaptive until both teams have enough margin results.
            n = min(m.seen)
            adaptive = _logit(_win(m.adaptive))
            early = adaptive + n / (n + 3) * (m.margin_logit - adaptive)
            average = (_logit(_win(m.quick)) + adaptive) / 2
            target = early + m.prior / (m.prior + 400) * (average - early)
            z = log(win / (1 - win))
            win = _chance(z + _clip(0.15 * (target - z), 0.25))
        if self.profile.soccer_pace and m.soccer_pace is not None and draw < 1 / 3:
            # Use the final matchup. As the league history grows, rely less
            # on the initial balance curve. Keep a draw below one third.
            balance = 0.29 * (1 - 0.80 * (2 * win - 1) ** 2) - draw
            shift = draw * (1 / m.soccer_pace - 1) + 100 / (100 + m.prior) * balance
            draw += min((1 / 3 - draw) / 2, _clip(0.25 * shift, 0.025))
        if m.nfl_target is not None and draw < 1 / 3:
            games, target = m.nfl_target
            z = log(win / (1 - win))
            if z * target > 0:
                # Adjust confidence only when both estimates favor the same team.
                weight = 0.15 * games / (games + 4)
                shift = _clip(weight * (target - z), 0.30) * min(1, abs(z) / 0.40)
                win = _chance(z + shift)
        home, away = (1 - draw) * win, (1 - draw) * (1 - win)
        if (
            self.profile.hockey_split
            and self.draw_mode == "auto"
            and m.prior > 60
            and not m.draws
            and min(m.seen)
        ):
            # A long run without a draw can indicate a winner-only competition.
            # Keep at least a tenth of the draw estimate and preserve home minus away.
            released = 0.9 * draw * (1 - 0.5 ** ((m.prior - 60) / 10))
            home, draw, away = home + released / 2, draw - released, away + released / 2
        # Act on the final decisive odds after any draw correction.
        shift = m.basketball_venue + m.hockey_losses + m.soccer_venue
        if m.football is not None:
            shift += m.football.gap_shift
        # Apply after the quick-return penalty. Leave gaps at machine precision
        # alone so rounding the new probabilities cannot create a tied favorite.
        if self.profile.tour_breaks and m.tour_breaks and draw < 1 / 3 and abs(home - away) > 1e-15:
            shift = _clip(0.30 * m.tour_breaks, 0.15) * min(1.0, abs(log(home / away)) / 0.30)
        p = Chances(home, draw, away)
        if shift:
            p = _shift_win_odds(p, shift)
        if m.monday_wins and p.draw < 1 / 3 and abs(p.home - p.away) > 1e-15:
            # Fade near even odds so the original favorite stays ahead.
            fade = min(1.0, abs(log(p.home / p.away)) / 0.40)
            p = _shift_win_odds(p, 0.05 * m.monday_wins * fade)
        if m.soccer_spread and p.draw < 1 / 3 and abs(p.home - p.away) > 1e-15:
            # A favorite with wider past margins gets a lower draw estimate.
            # Use final winner odds, including adjustments for one-sided schedules.
            gap = (p.home - p.away) / (p.home + p.away)
            change = p.draw * _clip(0.10 * gap * m.soccer_spread, 0.25)
            revised = p.draw + min(_clip(change, 0.025), (1 / 3 - p.draw) / 2)
            scale = (1 - revised) / (p.home + p.away)
            p = Chances(p.home * scale, revised, p.away * scale)
        if m.other_scoring is not None:
            p = self._other_draw(m, p)
        if m.other_schedule is not None:
            p = m.other_schedule.adjust(p)
        if self.profile.draw_totals and m.other_scoring is not None:
            p = self._draw_from_totals(m, p)
        if m.hockey_scoring is not None:
            p = m.hockey_scoring.hockey_draw(p)
        if m.afl_balance and p.draw < 1 / 3 and abs(p.home - p.away) > 1e-15:
            # A surplus of home games increases confidence in either favorite.
            z = log(p.home / p.away)
            limit = min(0.15, abs(z) / 2)
            p = _shift_win_odds(p, _clip(copysign(0.20, z) * m.afl_balance, limit))
        if m.hockey_shift and p.draw < 1 / 3 and abs(p.home - p.away) > 1e-15:
            # Adjust confidence after estimating draws. Keep at least half
            # the distance to even odds, including in leagues without ties.
            limit = abs(log(p.home / p.away)) / 2
            p = _shift_win_odds(p, _clip(m.hockey_shift, limit))
        if (
            self.profile.tour_activity
            and m.tour_active in (0, 2)
            and draw < 1 / 3
            and abs(p.home - p.away) > 1e-15
        ):
            # Use the final odds including earlier opponents and recent losses.
            # If both played recently sharpen the favorite, otherwise temper it.
            z = log(p.home / p.away)
            adjustment = 0.10 if m.tour_active == 2 else -0.15
            p = _shift_win_odds(p, adjustment * _clip(z / 0.30, 1))
        if (
            self.profile.tour_balance
            and m.tour_balance
            and draw < 1 / 3
            and abs(p.home - p.away) > 1e-15
        ):
            # Both records contribute equally. Taper near even odds so a
            # negative combined record can at most halve the log odds.
            z = log(p.home / p.away)
            adjustment = _clip(0.10 * m.tour_balance, 0.15)
            p = _shift_win_odds(p, adjustment * _clip(z / 0.30, 1))
        if (
            self.profile.tour_frequency
            and m.tour_frequency
            and draw < 1 / 3
            and abs(p.home - p.away) > 1e-15
        ):
            # Retain the favorite even when the return rates point the other way.
            limit = min(0.15, abs(log(p.home / p.away)) / 2)
            shift = 0.30 * m.tour_frequency * 40 / (40 + min(m.seen))
            p = _shift_win_odds(p, _clip(shift, limit))
        if self.profile.tour_runs and m.tour_runs:
            p = _shift_win_odds(p, _clip(0.25 * m.tour_runs, 0.15))
        if (
            self.profile.tour_follow
            and m.tour_follow
            and p.draw < 1 / 3
            and abs(p.home - p.away) > 1e-15
        ):
            # Later success by both players' earlier opponents increases
            # confidence. Taper near even odds to preserve all favorites.
            z = log(p.home / p.away)
            shift = _clip(0.40 * m.tour_follow, 0.15) * _clip(z / 0.30, 1)
            p = _shift_win_odds(p, shift)
        if (
            self.profile.tour_exits
            and m.tour_exits
            and p.draw < 1 / 3
            and abs(p.home - p.away) > 1e-15
        ):
            # A shorter run before a loss can reflect a later entry. Reduce
            # its weight with experience and preserve the final favorite.
            limit = min(0.15, abs(log(p.home / p.away)) / 2)
            shift = 0.25 * m.tour_exits * 40 / (40 + min(m.seen))
            p = _shift_win_odds(p, _clip(shift, limit))
        if m.baseball_target is not None:
            p = _BaseballRecords.adjust(p, m.baseball_target)
            if m.baseball_schedule is not None:
                p = _BaseballRecords.adjust(p, m.baseball_schedule, weight=0.125)
        if m.runs_allowed and p.home != p.away:
            limit = min(0.10, abs(log(p.home / p.away)) / 2)
            new = _shift_win_odds(p, _clip(m.runs_allowed, limit))
            if all((x == max(p)) == (y == max(new)) for x, y in zip(p, new, strict=True)):
                p = new
        return p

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
        self._other_scoring = _OtherScoring() if sport == "other" and draws == "auto" else None
        self._other_schedule = _OtherSchedule() if self._other_scoring else None
        self._soccer_roles = _SoccerRoles() if sport == "soccer" else None
        self._hockey_pace = _GoalTotals() if sport == "ice-hockey" and draws == "auto" else None
        self._soccer_margins = _SquaredMargins() if sport == "soccer" and draws != "never" else None
        self._soccer_pace = _GoalTotals() if sport == "soccer" and draws != "never" else None
        self._baseball = _BaseballRecords() if sport == "baseball" else None
        self._runs_allowed = _RunsAllowed() if self._baseball and draws == "auto" else None
        self._hockey = _HockeyLosses() if sport == "ice-hockey" else None
        self._records = _Records() if sport == "basketball" else None
        self._venue = _BasketballVenue() if sport == "basketball" else None
        self._standings = _BasketballStandings() if sport == "basketball" else None
        self._gaps = _BasketballGaps() if sport == "basketball" else None
        self._form = _BasketballForm() if sport == "basketball" else None
        self._workload = _Workload() if sport == "basketball" else None
        self._afl = _AflSchedule() if sport == "australian-football" and draws == "auto" else None
        self._tour = _Tour() if sport == "tennis" else None
        self._nfl = _FootballMargins() if sport == "american-football" else None
        self._monday = _MondayWins() if self._nfl and draws == "auto" else None
        college = CollegeGapRatings if draws == "auto" else CollegeScheduleRatings
        self._football = college() if sport == "college-football" else None
        profile = self._mix.profile
        self._ratings = _MarginRatings(profile.penalty, profile.edge) if profile.penalty else None
        self._adaptive = Adaptive(promotion=promotion)
        self._quick: Live | None = None
        self._projection: Skill | None = None
        self._issued: dict[str, _Match] = {}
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

    def rest_edge(self, game: Contest) -> int:
        """+1 favors home, -1 favors away, zero means no back-to-back adjustment."""
        if not self._mix.profile.rest:
            return 0
        home, away = any_sport.names(game)
        h = self._adaptive.days_since(home, game)
        a = self._adaptive.days_since(away, game)
        # A missing or stale result isn't evidence that a team had extra rest.
        if h == 1 and a is not None and 2 <= a <= 9:
            return -1
        if a == 1 and h is not None and 2 <= h <= 9:
            return 1
        return 0

    def _context(self, game: Contest, seen: tuple[int, int]) -> tuple[float | None, float]:
        if self._ratings is None:
            # On a tennis tour, advancing in past events creates more opportunities
            # to play. Limit the effect of uneven coverage and short records.
            h, a = seen
            return None, _clip(0.08 * log((3 + h) / (3 + a)), 0.30)
        if min(seen) == 0 and max(seen) >= 5:
            # Preserve the separate debut estimates for unobserved entrants.
            return None, 0.0
        return self._ratings.logit(game, self._adaptive._scale), 0.0

    def _match(self, game: Contest) -> _Match:
        return self._project(_scores_only(game))

    def _project(self, game: Contest) -> _Match:
        # Reuse a replay's pre-result estimates only for the exact same fixture.
        # Event identifiers can be reused for another pairing or venue.
        issued = self._issued.get(game.event)
        if issued is not None and issued.game == game:
            return issued
        adaptive = self._adaptive.forecast(game)
        if self._quick is None:
            self._quick = Live(self._warmup)
            self._warmup = []
        # Skill.forecast advances the clock, including between-season carry.
        # Only advance a disposable copy. Many fixtures share the same date.
        view = self._projection
        if view is None or (view.at, view.season) != (game.at, game.season):
            self._projection = view = self._quick.snapshot()
            self._issued.clear()
        raw = view.forecast(game)
        quick = Chances(raw.home, raw.draw, raw.away)
        entrant = ""
        if self._adaptive._late():
            entrant = "promoted" if self._adaptive._opening(game) else "other"
        a, b = any_sport.names(game)
        seen = self.counts[a], self.counts[b]
        tour, opposition, opponent_gap, opponent_debut = None, 0.0, 0.0, 0.0
        tour_loss_edge = 0
        tour_breaks = 0.0
        tour_active = None
        tour_balance = tour_frequency = tour_runs = tour_follow = tour_exits = 0.0
        if self._tour and game.neutral and min(seen):
            tour_active = self._tour.active(a, game.at) + self._tour.active(b, game.at)
            tour_loss_edge = self._tour.recent_loss(b, game.at) - self._tour.recent_loss(a, game.at)
            (
                tour,
                opposition,
                opponent_gap,
                opponent_debut,
                tour_breaks,
                tour_balance,
                tour_frequency,
                tour_runs,
                tour_follow,
                tour_exits,
            ) = self._tour.features(game)
        return _Match(
            game,
            quick,
            adaptive,
            seen,
            self.prior,
            self.draws,
            self._adaptive._scale,
            entrant,
            self.rest_edge(game),
            *self._context(game, seen),
            tour=tour,
            football=self._football.odds(game, self._adaptive._scale, seen)
            if self._football
            else None,
            opposition=opposition,
            opponent_gap=opponent_gap,
            opponent_debut=opponent_debut,
            tour_loss_edge=tour_loss_edge,
            tour_breaks=tour_breaks,
            tour_active=tour_active,
            tour_balance=tour_balance,
            tour_frequency=tour_frequency,
            tour_runs=tour_runs,
            tour_follow=tour_follow,
            tour_exits=tour_exits,
            soccer_venue=self._soccer_roles.adjustment(game, self._ratings)
            if self._soccer_roles and self._ratings
            else 0.0,
            soccer_spread=self._soccer_margins.difference(game)
            if self._soccer_margins and self.draws and min(seen) and not game.neutral
            else 0.0,
            soccer_pace=self._soccer_pace.pace(game)
            if self._soccer_pace and self.draws and min(seen) and not game.neutral
            else None,
            afl_load=self._afl.adjustment(game) if self._afl else 0.0,
            afl_balance=self._afl.balance(game)
            if self._afl and self._mix.profile.afl_balance
            else 0.0,
            other_schedule=self._other_schedule.estimate(game, self._adaptive, self._mix.recent)
            if self._other_schedule
            else None,
            other_scoring=self._other_scoring.estimate(game)
            if self._other_scoring and self.draws and min(seen)
            else None,
            hockey_shift=self._hockey_pace.hockey_shift(game)
            if self._hockey_pace and self._mix.profile.hockey_confidence
            else 0.0,
            hockey_scoring=self._hockey_pace.estimate(game)
            if self._hockey_pace and self.draws and min(seen)
            else None,
            hockey_losses=self._hockey.adjustment(game, self._adaptive._scale)
            if self._hockey
            else 0.0,
            baseball_target=self._baseball.target(game) if self._baseball else None,
            runs_allowed=self._runs_allowed.shift(game) if self._runs_allowed else 0.0,
            baseball_schedule=self._baseball.schedule_target(game, self._adaptive._scale)
            if self._baseball
            else None,
            monday_wins=self._monday.difference(game) if self._monday else 0.0,
            nfl_target=self._nfl.target(game, self._adaptive._scale, seen, quick)
            if self._nfl
            else None,
            win_record=self._records.difference(a, b) if self._records else None,
            step=self._adaptive._step,
            basketball_venue=self._venue.adjustment(game, self._adaptive._scale, quick, adaptive)
            if self._venue
            else 0.0,
            basketball_standings=self._standings.adjustment(game) if self._standings else 0.0,
            basketball_gap=self._gaps.adjustment(game) if self._gaps else 0.0,
            surprise=self._form.adjustment(game) if self._form and min(seen) else 0.0,
            workload=self._workload.adjustment(game, self._adaptive._scale)
            if self._workload
            else 0.0,
        )

    def components(self, game: Contest) -> tuple[Chances, Chances, Chances]:
        """Quick, Adaptive and Blend probabilities on exactly the same history."""
        m = self._match(game)
        self._issued[game.event] = m
        return m.quick, m.adaptive, self._mix.forecast(m)

    def forecast(self, game: Contest) -> Chances:
        return self.components(game)[2]

    def before_rest(self, game: Contest) -> Chances | None:
        """Remove the back-to-back adjustment but keep the weekly basketball workload."""
        if not self._mix.profile.rest:
            return None
        match = self._match(game)
        if not match.rest_edge:
            return None
        return self._mix.forecast(match._replace(rest_edge=0))

    def learn_day(self, today: list[Played]) -> None:
        if self._mix.draw_mode == "never" and any(g.margin == 0 for g in today):
            raise ValueError("Draws are disabled but the history contains a draw")
        # Keep the inputs scores-only even if the caller has richer records.
        games = [Played(_scores_only(g.contest), g.margin, g.ready, total=g.total) for g in today]
        # Direct callers can reuse an event id for different fixtures.
        # Break ties by the pregame matchup, never by the result.
        games.sort(
            key=lambda g: (
                g.contest.event,
                any_sport.names(g.contest),
                g.contest.season,
                g.contest.neutral,
            )
        )
        before = self.prior
        can_score = before >= 2 and before > self.draws
        rows = [(self._project(g.contest), g.margin) for g in games] if can_score else []
        # Adaptive validates the complete batch before changing ratings.
        scale = self._adaptive._scale
        self._adaptive.learn_day(games)
        if self._other_scoring is not None:
            self._other_scoring.learn_day(games)
        if self._other_schedule is not None:
            self._other_schedule.learn_day(games)
        if self._soccer_roles is not None:
            self._soccer_roles.learn_day(games)
        if self._hockey_pace is not None:
            self._hockey_pace.learn_day(games)
        if self._soccer_margins is not None:
            self._soccer_margins.learn_day(games)
        if self._soccer_pace is not None:
            self._soccer_pace.learn_day(games)
        if self._ratings is not None:
            self._ratings.learn_day(games, scale)
        if self._football is not None:
            self._football.learn_day(games, scale)
        if self._nfl is not None:
            self._nfl.learn_day(games)
        if self._monday is not None:
            self._monday.learn_day(games)
        if self._hockey is not None:
            self._hockey.learn_day(games)
        if self._baseball is not None:
            self._baseball.learn_day(games)
        if self._runs_allowed is not None:
            self._runs_allowed.learn_day(games)
        if self._records is not None:
            self._records.learn_day(games)
        if self._standings is not None:
            self._standings.learn_day(games)
        if self._venue is not None:
            self._venue.learn_day(games)
        if self._workload is not None:
            self._workload.learn_day(games)
        if self._afl is not None:
            self._afl.learn_day(games)
        if self._tour is not None:
            self._tour.learn_day(games)
        self._projection = None
        self._issued.clear()
        if self._form is not None:
            self._form.learn_day(rows, self._mix)
        if self._gaps is not None:
            self._gaps.learn_day(rows, self._mix)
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
