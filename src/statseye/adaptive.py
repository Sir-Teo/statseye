"""Experimental, scores-only forecasts for scheduled head-to-head leagues.

Each filter tracks team strengths, a home advantage and a common effect for
late entrants. Its variances are in units of match noise squared. A mixture
allows both the spread of strengths and how quickly they change to be uncertain.
The only input to the weights is evidence from earlier dates.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime
from itertools import groupby
from math import erfc, exp, fsum, isfinite, log, sqrt
from statistics import NormalDist
from typing import TYPE_CHECKING, NamedTuple

from . import any_sport, duels
from .adapt import Played
from .skill import Contest

if TYPE_CHECKING:
    from .league_blend import Blend


class Chances(NamedTuple):
    home: float
    draw: float
    away: float


class _Rating(NamedTuple):
    mean: float
    variance: float
    at: float = 0
    season: str = ""
    entrant: float = 0


class _Filter:
    """Scalar Gaussian updates with a diagonal approximation to the covariance."""

    def __init__(self, sd: float, fast: bool):
        self.variance = sd**2
        self.drift = 0.16 if fast else 0.035
        self.carry = 0.65 if fast else 0.85
        self.teams: dict[str, _Rating] = {}
        self.edge = _Rating(0, 0.1**2)
        self.entrants = _Rating(0, self.variance)
        self.squares = self.evidence = 0.0

    def _prior(self, name: str, game: Contest, late: bool, opening: bool, scale: float) -> _Rating:
        if name not in self.teams:
            # In a new season some teams replace relegated sides. Allow a
            # modest initial gap, then learn what entrants actually do here.
            if late and opening:
                return _Rating(-sqrt(self.variance) * scale, self.variance / 2, entrant=sqrt(0.5))
            return _Rating(0, self.variance, entrant=float(late))
        old = self.teams[name]
        days = (game.at - old.at) / any_sport.DAY
        # A season change and a long absence can describe the same break.
        keep = min(
            self.carry if old.season != game.season else 1.0, 0.5 ** (max(0, days - 30) / 365)
        )
        variance = keep**2 * old.variance + (1 - keep**2) * self.variance
        return _Rating(old.mean * keep, variance + self.drift**2, entrant=old.entrant * keep)

    def project(
        self, game: Contest, late: bool, opening: bool, scale: float, margin: float | None = None
    ):
        """Predict, then condition the four latent effects only if a result was supplied."""
        home, away = any_sport.names(game)
        a, b = (
            self._prior(home, game, late, opening, scale),
            self._prior(away, game, late, opening, scale),
        )
        venue, cohort = float(not game.neutral), a.entrant - b.entrant
        mean = (
            a.mean - b.mean + venue * (self.edge.mean + 0.13 * scale) + cohort * self.entrants.mean
        )
        var = (
            1
            + a.variance
            + b.variance
            + venue**2 * self.edge.variance
            + cohort**2 * self.entrants.variance
        )
        if margin is not None:
            error = margin - mean
            if scale:
                limit = 4 * scale * sqrt(var)
                error = min(limit, max(-limit, error))
            self.squares += error**2 / var

            def update(old: _Rating, x: float) -> _Rating:
                gain = old.variance * x / var
                return _Rating(
                    old.mean + gain * error,
                    old.variance * (1 - gain * x),
                    game.at,
                    game.season,
                    old.entrant,
                )

            self.teams[home], self.teams[away] = update(a, 1), update(b, -1)
            self.edge = update(self.edge, venue)
            self.entrants = update(self.entrants, cohort)
        return mean, var


class Adaptive:
    """Supply complete days in order. Forecasting never updates the filters.

    Use one contest time per day and results known by the next day. Supply
    one team per side. In a promotion league, say promotion=True to put new
    teams joining at the start of a season below average initially.
    """

    def __init__(self, games: Iterable[Played] = (), *, promotion: bool = False):
        self._promotion = promotion
        self._filters = [_Filter(sd, fast) for sd in (0.3, 0.45, 0.65) for fast in (False, True)]
        self.counts: Counter[str] = Counter()
        self.prior = self.draws = 0
        self._ready = -float("inf")
        self._season = None
        self._season_start = 0
        self._squares = 0.0
        self._step = float("inf")
        ordered = sorted(games, key=lambda g: (g.contest.at, g.contest.event))
        for _, day in groupby(ordered, key=lambda g: g.contest.at):
            self.learn_day(list(day))

    @property
    def _scale(self) -> float:
        return sqrt(self._squares / max(self.prior, 1))

    def _late(self) -> bool:
        # Require five prior appearances per known team on average.
        return self.prior >= 2.5 * len(self.counts) and self.prior > 0

    def days_since(self, team: str, game: Contest) -> float | None:
        """Elapsed days since the team's last completed game in this season."""
        # All filters see the same results, including the warm-up dates.
        previous = self._filters[0].teams.get(team)
        if previous is None or previous.season != game.season:
            return None
        return (game.at - previous.at) / any_sport.DAY

    def _opening(self, game: Contest) -> bool:
        # About two rounds, based solely on the teams seen so far.
        return self._promotion and (
            game.season != self._season or self.prior - self._season_start < len(self.counts)
        )

    def _distribution(self, model: _Filter, game: Contest):
        mean, var = model.project(game, self._late(), self._opening(game), self._scale)
        noise = sqrt((model.squares + 2 * self._scale**2) / (self.prior + 2))
        return mean, sqrt(var) * noise

    def learn_day(self, today: list[Played]) -> None:
        """Score every filter on the whole date before updating any of them."""
        if not today:
            raise ValueError("Supply a day of results")
        at = today[0].contest.at
        if at < self._ready or any(g.contest.at != at for g in today):
            raise ValueError("Supply one complete day at a time in increasing order")
        for g in today:
            _check(g.contest)
            if not isfinite(g.ready) or g.ready <= at:
                raise ValueError("A result must come out after its contest")
            if (
                g.margin is None
                or not isfinite(g.margin)
                or (g.margin and not 1e-140 <= abs(g.margin) <= 1e140)
            ):
                raise ValueError("Supply finite winning margins in ordinary score units")
        scale = self._scale
        for model in self._filters:
            if scale and self.prior >= 5:
                # Discount old evidence. Temper the Gaussian score so a short run
                # of surprises cannot choose one speed with near certainty.
                gain = 0.0
                for g in today:
                    mean, sd = self._distribution(model, g.contest)
                    gain -= log(sd / scale) + 0.5 * min(4, abs(g.margin - mean) / sd) ** 2
                model.evidence = model.evidence * 0.5 ** (len(today) / 150) + gain / 2
            for g in today:
                model.project(g.contest, self._late(), self._opening(g.contest), scale, g.margin)
        for g in today:
            self.counts.update(any_sport.names(g.contest))
            if g.margin:
                self._step = min(self._step, abs(g.margin))
            else:
                self.draws += 1
            self._squares += (min(abs(g.margin), 4 * scale) if scale else g.margin) ** 2
        if today[0].contest.season != self._season:
            self._season_start = self.prior
            self._season = today[0].contest.season
        self.prior += len(today)
        self._ready = max(g.ready for g in today)

    def forecast(self, game: Contest) -> Chances:
        _check(game)
        if game.at < self._ready:
            raise ValueError("Forecast a date after the last result")
        if self.prior < 2 or self.draws == self.prior:
            raise ValueError("Give at least two results including a win")
        # With few draws the smallest winning step is a useful starting width.
        band = 0.0
        if self.draws:
            observed = self._scale * NormalDist().inv_cdf(0.5 + 0.5 * self.draws / self.prior)
            band = (40 * self._step / 2 + self.prior * observed) / (40 + self.prior)
        best = max(m.evidence for m in self._filters)
        weights = [exp(m.evidence - best) for m in self._filters]
        total = fsum(weights)
        home = away = 0.0
        for model, weight in zip(self._filters, weights, strict=True):
            mean, sd = self._distribution(model, game)
            home += weight * erfc((band - mean) / (sqrt(2) * sd)) / 2
            away += weight * erfc((band + mean) / (sqrt(2) * sd)) / 2
        home, away = home / total, away / total
        return (
            Chances(home, max(0.0, 1 - home - away), away) if band else Chances(home, 0, 1 - home)
        )


def _check(game: Contest) -> None:
    a, b = any_sport.names(game)
    if not a.strip() or not b.strip() or a == b:
        raise ValueError("Give two different team names")


class MatchDay(NamedTuple):
    """Keep source identifiers alongside the exact order used to update the league."""

    date: str
    rows: list[dict]
    games: list[Played]


def league_days(days: dict[str, list[dict]]) -> Iterator[MatchDay]:
    for date, rows in sorted(days.items()):
        ordered = sorted(rows, key=any_sport.day_order)
        games = [any_sport.day_game(date, row, i) for i, row in enumerate(ordered)]
        yield MatchDay(date, ordered, games)


def upcoming(
    rows: list[dict],
    about: str = "",
    *,
    promotion: bool = False,
    sport: str | None = None,
    draws: str = "auto",
) -> list[dict]:
    """Forecast later blank fixtures from completed dates. Naming a sport opts into Blend."""
    games, _ = projections(rows, about, promotion=promotion, sport=sport, draws=draws)
    return games


def projections(
    rows: list[dict],
    about: str = "",
    *,
    promotion: bool = False,
    sport: str | None = None,
    draws: str = "auto",
    compare: bool = False,
    future_only: bool = False,
    before_day: Callable[["Adaptive | Blend", MatchDay], None] | None = None,
) -> tuple[list[dict], list[dict]]:
    """Return the usual fixtures and, on request, four views from the same fit."""
    if compare and sport is None:
        raise ValueError("Select a sport to save a comparison round")
    rows = duels.as_scores(rows, range(2, len(rows) + 2))
    competitions = {r.get("competition") or "" for r in rows}
    if not about and len(competitions) > 1:
        raise ValueError("Choose one competition to forecast")
    selected = about or next(iter(competitions), "")
    days = defaultdict(list)
    fixtures = []
    for row in rows:
        if (row.get("competition") or "") != selected:
            continue
        day = datetime.fromisoformat(row["date"]).date().isoformat()
        if any_sport.score(row) is None:
            fixtures.append((day, row))
        else:
            days[day].append(row)
    if sport is None:
        if draws != "auto":
            raise ValueError("Choose a sport for Blend before setting the draw rule")
        model = Adaptive(promotion=promotion)
    else:
        from .league_blend import Blend

        model = Blend(sport=sport, promotion=promotion, draws=draws)
    for today in league_days(days):
        if before_day is not None:
            before_day(model, today)
        model.learn_day(today.games)
    if model.prior < 2 or model.draws == model.prior:
        raise ValueError("Give at least two results including a win")
    through = max(days)
    if future_only:
        # A partial matchday can still be scored, but an unresolved game cannot be
        # forecast from a model that has already learned results from that date.
        fixtures = [(day, row) for day, row in fixtures if day > through]
    if compare:
        from .entrants import DebutForecasts

        debut_forecasts = DebutForecasts(model)
    out, paired = [], []
    for i, (day, row) in enumerate(sorted(fixtures, key=lambda pair: pair[0])):
        g = any_sport.day_game(day, row, i)
        home, away = any_sport.names(g.contest)
        if compare:
            components = model.components(g.contest)
            quick, adaptive, blend = components
            win, level, lose = blend
            debut = debut_forecasts(g.contest, components)
            paired.append(
                dict(
                    date=day,
                    season=g.contest.season,
                    home=home,
                    away=away,
                    home_games=model.counts[home],
                    away_games=model.counts[away],
                    neutral=g.contest.neutral,
                    probabilities=dict(
                        quick=list(quick),
                        adaptive=list(adaptive),
                        blend=list(blend),
                        challenger=list(debut),
                    ),
                )
            )
        else:
            win, level, lose = model.forecast(g.contest)
        out.append(
            dict(
                date=row["date"],
                day=day,
                about=selected,
                through=through,
                neutral=g.contest.neutral,
                home=home,
                away=away,
                win=win,
                level=level,
                lose=lose,
                prior=model.prior,
                home_games=model.counts[home],
                away_games=model.counts[away],
            )
        )
        if sport is not None and (edge := model.rest_edge(g.contest)):
            out[-1]["back_to_back"] = "home" if edge < 0 else "away"
    return out, paired
