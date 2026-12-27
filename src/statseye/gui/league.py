"""Experimental league forecasts and a separate, on-demand comparison."""

from collections import defaultdict, deque
from dataclasses import dataclass
from fractions import Fraction

from .. import any_sport
from ..adapt import LEAST
from ..adaptive import projections
from ..entrants import experience_group
from ..league_blend import Blend
from . import history


def forecast(
    rows: list[dict],
    about: str = "",
    tell: history.Tell = history._quiet,
    *,
    promotion: bool = False,
    sport: str | None = None,
    draws: str = "auto",
    future_only: bool = False,
) -> dict:
    tell("Learning from completed games")
    games, paired = projections(
        rows,
        about,
        promotion=promotion,
        sport=sport,
        draws=draws,
        compare=sport is not None,
        future_only=future_only,
    )
    counts = [0, 0, 0]
    blanks = 0
    for row in rows:
        if about and row.get("competition") != about:
            continue
        if (margin := any_sport.score(row)) is not None:
            counts[history._outcome(margin)] += 1
        else:
            blanks += 1
    result = dict(games=games, prior=sum(counts), winner_order=history.winner_order(*counts))
    if future_only:
        result["earlier_blanks"] = blanks - len(games)
    if sport is not None:
        result["round_games"] = paired
        result["round_settings"] = dict(sport=sport, draws=draws, promotion=promotion)
    return result


@dataclass
class _Scores:
    """Paired errors in date order. Each game contributes the same weight."""

    n: int = 0
    quick: float = 0.0
    adaptive: float = 0.0
    dates: int = 0
    last: str = ""

    def add(self, date: str, baseline: float, score: float) -> None:
        self.n += 1
        self.quick += baseline
        self.adaptive += score
        if date != self.last:
            self.dates += 1
            self.last = date

    def means(self) -> dict:
        return dict(n=self.n, quick=self.quick / self.n, adaptive=self.adaptive / self.n)


class _Form:
    """Compare the last five results with the previous ten within a season.

    As in the release study, teams must both have 15 earlier matches. A busy
    date contributes one average per appearance, so row order cannot matter.
    """

    def __init__(self):
        self.recent = defaultdict(lambda: deque(maxlen=15))

    def swung(self, season, home, away):
        sides = [self.recent[season, name] for name in (home, away)]
        if any(len(values) < 15 for values in sides):
            return False
        # Two points per win and one per draw. A 40-point percentage change
        # needs a difference of eight points when scaled to ten games.
        return any(abs(2 * sum(points[10:]) - sum(points[:10])) >= 8 for points in map(list, sides))

    def learn(self, games):
        today = defaultdict(list)
        for g in games:
            home, away = any_sport.names(g.contest)
            win = (g.margin > 0) - (g.margin < 0)
            today[g.contest.season, home].append(1 + win)
            today[g.contest.season, away].append(1 - win)
        for key, points in today.items():
            avg = points[0] if len(points) == 1 else Fraction(sum(points), len(points))
            self.recent[key].extend([avg] * len(points))


def compare(
    rows: list[dict],
    about: str = "",
    tell: history.Tell = history._quiet,
    *,
    promotion: bool = False,
    sport: str | None = None,
    draws: str = "auto",
    include_early: bool = False,
) -> dict:
    """Compare Quick against Adaptive or Blend on the same complete dates.

    The default keeps the original 20+ report. The extended report includes
    separate history bands and date counts. The 20+ group still has the
    original experience breakdown so the interface can start there.
    """
    if sport is None and draws != "auto":
        raise ValueError("Choose a sport for Blend before setting the draw rule")
    days, _ = history.completed_days(rows, about, adaptive=True)
    total = sum(map(len, days.values()))
    minimum = 2 if include_early else LEAST
    # Use the same components as a saved round. The sport prior only affects
    # Blend. Its Quick component restarts the usual refit schedule at LEAST.
    model = Blend(sport="other" if sport is None else sport, promotion=promotion, draws=draws)
    groups = defaultdict(_Scores)
    experience = defaultdict(lambda: defaultdict(_Scores))
    form = _Form() if include_early else None
    swings = defaultdict(_Scores)
    warmup = None
    for date, rows_today in sorted(days.items()):
        today = [
            any_sport.day_game(date, row, i)
            for i, row in enumerate(sorted(rows_today, key=any_sport.day_order))
        ]
        prior = model.prior
        if prior >= minimum and prior > model.draws:
            if warmup is None:
                warmup = prior
                tell(f"Learning from the first {prior:,} results")
            band = "2-19" if prior < LEAST else "20-99" if prior < 100 else "100+"
            labels = ["all", band]
            if include_early and prior >= LEAST:
                labels.append("standard")
            for g in today:
                quick, adaptive, blend = model.components(g.contest)
                outcome = history._outcome(g.margin)
                baseline = history._error(quick, outcome)
                score = history._error(blend if sport is not None else adaptive, outcome)
                home, away = any_sport.names(g.contest)
                kind = experience_group(model.counts[home], model.counts[away])
                swing = form is not None and form.swung(g.contest.season, home, away)
                for label in labels:
                    if swing:
                        swings[label].add(date, baseline, score)
                    groups[label].add(date, baseline, score)
                    if include_early or kind != "both_new":
                        experience[label][kind].add(date, baseline, score)
        model.learn_day(today)
        if form is not None:
            form.learn(today)
        if prior // 100 < model.prior // 100:
            tell(f"Replaying results in order ({model.prior:,} of {total:,})")

    if warmup is None:
        unit = "game" if total == 1 else "games"
        raise ValueError(
            f"Found {total:,} completed {unit}. The check needs at least {minimum} results "
            "in one competition, including a win, and a scored game on a later date"
        )
    if not include_early:
        original = {"all": groups["all"], **experience["all"]}
        if "20-99" in groups:
            original["early"] = groups["20-99"]
        return {name: group.means() for name, group in original.items()}

    report = {"warmup": warmup}
    for name, group in groups.items():
        by_side = {kind: part.means() for kind, part in experience[name].items()}
        report[name] = group.means() | dict(dates=group.dates, experience=by_side)
        if name in swings:
            report[name]["swing"] = swings[name].means()
    return report
