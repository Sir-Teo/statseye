"""League fixtures and paired comparisons on complete earlier dates."""

from collections import defaultdict, deque
from dataclasses import dataclass
from fractions import Fraction
from math import fsum

from .. import any_sport
from ..adapt import LEAST
from ..adaptive import Adaptive, MatchDay, league_days, projections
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
    collect_replay: bool = False,
) -> dict:
    tell("Learning from completed games")
    # Blend already forecasts every eligible date while learning its calibration.
    # Record the paired errors in that pass. Standalone Adaptive stays lightweight.
    replay = _Comparison(blend=True, early=True) if collect_replay and sport is not None else None
    counts = [0, 0, 0]
    can_compare = False

    def observe(model: Adaptive | Blend, today: MatchDay) -> None:
        nonlocal can_compare
        can_compare = model.prior >= 2 and model.prior > model.draws
        if replay is not None and isinstance(model, Blend):
            replay.observe(model, today)
        for game in today.games:
            counts[history._outcome(game.margin)] += 1

    games, paired = projections(
        rows,
        about,
        promotion=promotion,
        sport=sport,
        draws=draws,
        compare=sport is not None,
        future_only=future_only,
        before_day=observe,
    )
    result = dict(
        games=games,
        prior=sum(counts),
        winner_order=history.winner_order(*counts),
        can_compare=can_compare,
    )
    if future_only:
        total = sum(row.get("competition") == about for row in rows) if about else len(rows)
        result["earlier_blanks"] = total - sum(counts) - len(games)
    if sport is not None:
        result["round_games"] = paired
        result["round_settings"] = dict(sport=sport, draws=draws, promotion=promotion)
    if replay is not None and replay.warmup is not None:
        result["_bands"] = replay.report()
    return result


@dataclass
class _Scores:
    """Paired errors in date order. Each game contributes the same weight."""

    n: int = 0
    baseline: float = 0.0
    selected: float = 0.0

    def add(self, baseline: float, score: float) -> None:
        self.n += 1
        self.baseline += baseline
        self.selected += score

    def means(self, first="quick", second="adaptive") -> dict:
        return {"n": self.n, first: self.baseline / self.n, second: self.selected / self.n}


@dataclass(slots=True)
class _Day:
    date: str
    prior: int
    scored: int
    quick: float
    adaptive: float
    difference: float
    example: dict


def _schedule(days: list[_Day]) -> dict:
    """Weight dates equally, then omit each in turn from the game-weighted result."""
    return dict(
        dates=len(days),
        first=days[0].date,
        last=days[-1].date,
        by_date=dict(
            quick=fsum(d.quick for d in days) / len(days),
            adaptive=fsum(d.adaptive for d in days) / len(days),
        ),
        omission=history.omissions(days, [d.difference for d in days], dates=True),
    )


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


class _Comparison:
    """Score a whole date before Blend learns any of its results."""

    def __init__(self, *, blend: bool, early: bool):
        self.blend = blend
        self.early = early
        self.minimum = 2 if early else LEAST
        self.warmup: int | None = None
        self.groups = defaultdict(_Scores)
        self.schedule = defaultdict(list)
        self.experience = defaultdict(lambda: defaultdict(_Scores))
        self.form = _Form() if early else None
        self.swings = defaultdict(_Scores)
        self.back_to_back = defaultdict(_Scores)
        self.picks = defaultdict(lambda: defaultdict(history.TopPicks))

    def observe(self, model: Blend, today: MatchDay) -> None:
        prior = model.prior
        if prior >= self.minimum and prior > model.draws:
            if self.warmup is None:
                self.warmup = prior
            self._score(model, today)
        if self.form is not None:
            self.form.learn(today.games)

    def _score(self, model: Blend, today: MatchDay) -> None:
        prior = model.prior
        band = "2-19" if prior < LEAST else "20-99" if prior < 100 else "100+"
        labels = ["all", band]
        if self.early and prior >= LEAST:
            labels.append("standard")
        errors = []
        largest = -1.0
        for g, row in zip(today.games, today.rows, strict=True):
            quick, adaptive, blend = model.components(g.contest)
            outcome = history._outcome(g.margin)
            baseline = history._error(quick, outcome)
            selected = blend if self.blend else adaptive
            score = history._error(selected, outcome)
            home, away = any_sport.names(g.contest)
            if self.early:
                errors.append((baseline, score))
                for key, chances in (("quick", quick), ("selected", selected)):
                    pick = history.TopPicks.score(
                        [(p, i == outcome) for i, p in enumerate(chances)]
                    )
                    for label in labels:
                        self.picks[label][key].record(pick)
                before = model.before_rest(g.contest) if self.blend else None
                if before is not None:
                    unadjusted = history._error(before, outcome)
                    for label in labels:
                        self.back_to_back[label].add(unadjusted, score)
                # Retain just one fixture per date. Break ties in pre-match order.
                if abs(score - baseline) > largest:
                    largest = abs(score - baseline)
                    example = dict(
                        home=home,
                        away=away,
                        when=row["date"],
                        game_id=row.get("game_id") or "",
                        neutral=g.contest.neutral,
                        outcome=outcome,
                        quick=list(quick),
                        selected=list(selected),
                        quick_error=baseline,
                        selected_error=score,
                    )
            kind = experience_group(model.counts[home], model.counts[away])
            swing = self.form is not None and self.form.swung(g.contest.season, home, away)
            for label in labels:
                if swing:
                    self.swings[label].add(baseline, score)
                self.groups[label].add(baseline, score)
                if self.early or kind != "both_new":
                    self.experience[label][kind].add(baseline, score)
        if self.early:
            day = _Day(
                today.date,
                prior,
                len(errors),
                fsum(q for q, _ in errors) / len(errors),
                fsum(a for _, a in errors) / len(errors),
                fsum(a - q for q, a in errors),
                example,
            )
            for label in labels:
                self.schedule[label].append(day)

    def report(self) -> dict:
        if not self.early:
            original = {"all": self.groups["all"], **self.experience["all"]}
            if "20-99" in self.groups:
                original["early"] = self.groups["20-99"]
            return {name: group.means() for name, group in original.items()}

        # The ranges are contiguous. Send the underlying dates only once.
        report = {
            "warmup": self.warmup,
            "daily": [
                dict(
                    date=d.date,
                    prior=d.prior,
                    n=d.scored,
                    quick=d.quick,
                    adaptive=d.adaptive,
                    example=d.example,
                )
                for d in self.schedule["all"]
            ],
        }
        for name, group in self.groups.items():
            by_side = {kind: part.means() for kind, part in self.experience[name].items()}
            report[name] = group.means() | _schedule(self.schedule[name]) | dict(experience=by_side)
            report[name]["picks"] = {k: v.summary() for k, v in self.picks[name].items()}
            if name in self.back_to_back:
                report[name]["back_to_back"] = self.back_to_back[name].means("before", "after")
            if name in self.swings:
                report[name]["swing"] = self.swings[name].means()
        return report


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
    model = Blend(sport=sport if sport is not None else "other", promotion=promotion, draws=draws)
    replay = _Comparison(blend=sport is not None, early=include_early)
    for today in league_days(days):
        prior = model.prior
        replay.observe(model, today)
        if replay.warmup == prior:
            tell(f"Learning from the first {prior:,} results")
        model.learn_day(today.games)
        if prior // 100 < model.prior // 100:
            tell(f"Replaying results in order ({model.prior:,} of {total:,})")

    if replay.warmup is None:
        unit = "game" if total == 1 else "games"
        raise ValueError(
            f"Found {total:,} completed {unit}. The check needs at least {replay.minimum} results "
            "in one competition, including a win, and a scored game on a later date"
        )
    return replay.report()
