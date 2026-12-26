"""Check the scores-only model on completed games, one date at a time.

The file has dates but no release times. Every forecast on a day therefore precedes
every result from that day, including when a team plays twice.
"""

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from math import fsum
from typing import NamedTuple

from .. import any_sport, duels
from ..adapt import LEAST, Live, Played
from ..skill import Contest

OUTCOMES = ("home", "draw", "away")
Chances = tuple[float, float, float]  # home, draw, away
Tell = Callable[[str], None]


def _quiet(message: str) -> None:
    pass


class Checked(NamedTuple):
    date: str
    home: str
    away: str
    prior: int
    prediction: Chances
    baseline: Chances
    outcome: int
    neutral: bool
    rating: Chances


def _order(row: dict) -> tuple:
    """Keep updates in a reproducible order without sorting by the outcomes."""
    return (row["home"], row["away"], row.get("season") or "",
            row.get("neutral") in any_sport.YES, row["date"])  # fmt: skip


def _game(day: str, row: dict, index: int) -> Played:
    # Read pairs from this game's names alone. Live decides at each fit whether
    # earlier results support rating the players individually.
    at = datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp()
    contest = Contest(
        f"{day}-{index:09d}",
        at,
        row.get("season") or day[:4],
        any_sport.side(row["home"]),
        any_sport.side(row["away"]),
        neutral=row.get("neutral") in any_sport.YES,
        people=any_sport.people(row["home"], row["away"]),
    )
    return Played(contest, any_sport.score(row), at + any_sport.DAY)


def _outcome(margin: float) -> int:
    return 0 if margin > 0 else 2 if margin < 0 else 1


class _Ratings:
    """Fixed Elo for each side as named, with earlier draw and home-win rates."""

    def __init__(self):
        self.points = defaultdict(float)
        self.home = self.away = 1  # One extra win each keeps the venue odds finite.

    def forecast(self, contest: Contest, draw: float) -> Chances:
        a, b = any_sport.names(contest)
        gap = self.points[a] - self.points[b]
        home, away = (1, 1) if contest.neutral else (self.home, self.away)
        # Multiply Elo odds by the venue odds, keeping the power at most one.
        small = 10 ** (-abs(gap) / 400)
        if gap >= 0:
            away *= small
        else:
            home *= small
        p = home / (home + away)
        return (1 - draw) * p, draw, (1 - draw) * (1 - p)

    def learn(self, contest: Contest, outcome: int, chances: Chances) -> None:
        a, b = any_sport.names(contest)
        actual = (1.0, 0.5, 0.0)[outcome]
        expected = chances[0] + chances[1] / 2
        change = 20 * (actual - expected)
        self.points[a] += change
        self.points[b] -= change
        if not contest.neutral:
            self.home += outcome == 0
            self.away += outcome == 2


def replay(
    rows: list[dict], about: str = "", tell: Tell = _quiet, *, timestamps: bool = False
) -> Iterator[Checked]:
    """Issue forecasts from earlier dates only. Optionally retain start times for display."""
    finished = [r for r in duels.as_scores(rows) if any_sport.score(r) is not None]
    competitions = {r["competition"] for r in finished if r.get("competition")}
    if not about and len(competitions) > 1:
        raise ValueError("Choose one competition to check")
    about = about or next(iter(competitions), "")
    days = defaultdict(list)
    for row in finished:
        if (row.get("competition") or "") == about:
            # The reader accepts ISO timestamps as well as dates. A kick-off time
            # tells us nothing about when that game's result became available.
            day = datetime.fromisoformat(row["date"]).date().isoformat()
            days[day].append(row)
    total = sum(map(len, days.values()))
    counts = [0, 0, 0]
    ratings = _Ratings()
    warmup = []
    live = None
    for date in sorted(days):
        prior = sum(counts)
        draw = counts[1] / prior if prior else 0.0
        today = []
        for i, row in enumerate(sorted(days[date], key=_order)):
            game = _game(date, row, i)
            today.append((game, ratings.forecast(game.contest, draw), row["date"]))
        if live is None and prior >= LEAST and counts[0] + counts[2]:
            tell(f"Learning from the first {prior:,} results")
            live = Live(warmup)
            warmup.clear()
        if live is not None:
            baseline = tuple(n / prior for n in counts)
            for g, rating, when in today:
                forecast = live.forecast(g.contest)
                prediction = (float(forecast.home), float(forecast.draw), float(forecast.away))
                yield Checked(when if timestamps else date, *any_sport.names(g.contest), prior, prediction, baseline,
                              _outcome(g.margin), g.contest.neutral, rating)  # fmt: skip
        for g, rating, _ in today:
            outcome = _outcome(g.margin)
            counts[outcome] += 1
            ratings.learn(g.contest, outcome, rating)
            if live is None:
                warmup.append(g)
            else:
                live.learn(g)
        if prior // 100 < sum(counts) // 100:
            tell(f"Replaying results in order ({sum(counts):,} of {total:,})")
    if live is None:
        unit = "game" if total == 1 else "games"
        raise ValueError(
            f"Found {total:,} completed {unit}. The check needs at least {LEAST} results "
            "in one competition, including a win, and a scored game on a later date"
        )


def _error(chances: Chances, outcome: int) -> float:
    """Half the multiclass Brier score, including draws even before the first draw."""
    return 0.5 * fsum((p - (i == outcome)) ** 2 for i, p in enumerate(chances))


class Bands:
    """Count forecasts and outcomes by probability, allowing shared wins in a race."""

    def __init__(self, cuts: tuple[float, ...] = (0.2, 0.4, 0.6, 0.8)):
        self._cuts = cuts
        size = len(cuts) + 1
        self._totals = [0] * size
        self._expected = [0.0] * size
        self._observed: list[int | float] = [0] * size

    def add(self, p: float, observed: int | float) -> None:
        # Each band includes its lower edge. The final one also includes 100%.
        i = bisect_right(self._cuts, p)
        self._totals[i] += 1
        self._expected[i] += p
        self._observed[i] += observed

    def rows(self, count: str = "observed") -> list[dict]:
        edges = (0.0, *self._cuts, 1.0)
        return [
            {
                "low": edges[i],
                "high": edges[i + 1],
                "n": n,
                "forecast": self._expected[i] / n,
                count: self._observed[i],
            }
            for i, n in enumerate(self._totals)
            if n
        ]


class _Pick(NamedTuple):
    indices: list[int]
    forecast: float
    credit: float


class TopPicks:
    """Compare the most likely outcome with its actual credit, once per event."""

    def __init__(self):
        self._bands = Bands((0.02, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9))
        self._tied = 0

    def add(self, outcomes: list[tuple[float, float]]) -> _Pick:
        """Score the pick once and reuse it in the date and individual event reports."""
        # Never break a tie by name or file order. Average over all choices,
        # including apparent ties separated only by numerical noise.
        best = max(p for p, _ in outcomes)
        top = [i for i, (p, _) in enumerate(outcomes) if best - p <= 1e-12]
        k = len(top)
        self._tied += k > 1
        pick = _Pick(
            top, fsum(outcomes[i][0] for i in top) / k, fsum(outcomes[i][1] for i in top) / k
        )
        self._bands.add(pick.forecast, pick.credit)
        return pick

    def summary(self) -> dict:
        bands = self._bands.rows()
        n = sum(b["n"] for b in bands)
        return dict(
            n=n,
            forecast=fsum(b["forecast"] * b["n"] for b in bands) / n,
            observed=fsum(b["observed"] for b in bands),
            tied=self._tied,
            bands=bands,
        )


@dataclass(slots=True)
class _Day:
    date: str
    scored: int = 0
    brier: float = 0.0
    baseline: float = 0.0
    rating: float = 0.0
    expected: float = 0.0
    credit: float = 0.0
    tied: int = 0


def _period(days: list[_Day], top: dict | None = None) -> dict:
    """Weight every event equally, even when one date has a larger schedule."""
    n = sum(day.scored for day in days)
    return dict(
        first=days[0].date,
        last=days[-1].date,
        dates=len(days),
        scored=n,
        brier=fsum(day.brier for day in days) / n,
        baseline=fsum(day.baseline for day in days) / n,
        rating=fsum(day.rating for day in days) / n,
        top=top or dict(
            n=n,
            forecast=fsum(day.expected for day in days) / n,
            observed=fsum(day.credit for day in days),
            tied=sum(day.tied for day in days),
        ),
    )


def _leave_one_date(days: list[_Day]) -> dict | None:
    """Range of top-pick gaps after omitting each scored date, keeping forecasts fixed."""
    if len(days) < 2:
        return None
    n = sum(day.scored for day in days)
    gap = fsum(day.credit - day.expected for day in days)
    remaining = [(gap - (d.credit - d.expected)) / (n - d.scored) for d in days]
    return dict(low=min(remaining), high=max(remaining))


class Scores:
    """Errors for three forecasts of the same events, accumulated in date order."""

    def __init__(self):
        self._days: list[_Day] = []
        self._top = TopPicks()

    def add(
        self,
        date: str,
        brier: float,
        baseline: float,
        rating: float,
        outcomes: list[tuple[float, float]],
    ) -> list[int]:
        if not self._days or self._days[-1].date != date:
            self._days.append(_Day(date))
        day = self._days[-1]
        day.scored += 1
        day.brier += brier
        day.baseline += baseline
        day.rating += rating
        pick = self._top.add(outcomes)
        day.expected += pick.forecast
        day.credit += pick.credit
        day.tied += len(pick.indices) > 1
        return pick.indices

    def summary(self) -> dict:
        """Show both halves of the scored dates without splitting or relearning a day."""
        days = self._days
        cut = len(days) // 2
        periods = [_period(days[:cut]), _period(days[cut:])] if cut else []
        top = self._top.summary() | {"leave_one_date": _leave_one_date(days)}
        return _period(days, top) | {"periods": periods}


def check(rows: list[dict], about: str = "", tell: Tell = _quiet, *, details: bool = False) -> dict:
    """Compare all methods on the same games, optionally keeping each scored forecast."""
    calibration = {name: Bands() for name in OUTCOMES}
    scores = Scores()
    events = []
    any_neutral = False
    same_position = True
    # replay either yields a checked game or explains why the file is too short.
    issued = replay(rows, about, tell, timestamps=True) if details else replay(rows, about, tell)
    for n, game in enumerate(issued, 1):
        if n == 1:
            warmup = game.prior
        # Some exports always put the winner first or last. Include the warmup
        # in this check using the result frequencies known before today's games.
        same_position &= game.baseline[game.outcome] == 1
        any_neutral |= game.neutral
        day = datetime.fromisoformat(game.date).date().isoformat() if details else game.date
        score = _error(game.prediction, game.outcome)
        baseline = _error(game.baseline, game.outcome)
        rating = _error(game.rating, game.outcome)
        outcomes = [(p, i == game.outcome) for i, p in enumerate(game.prediction)]
        picks = scores.add(day, score, baseline, rating, outcomes)
        for name, (p, observed) in zip(OUTCOMES, outcomes, strict=True):
            calibration[name].add(p, observed)
        if details:
            events.append(dict(
                date=day, when=game.date, prior=game.prior, event="", neutral=game.neutral,
                names=[game.home, "", game.away], prediction=list(game.prediction),
                rating=list(game.rating), baseline=list(game.baseline),
                credit=[float(y) for _, y in outcomes], picks=picks,
                brier=score, rating_error=rating, baseline_error=baseline,
            ))  # fmt: skip
    return dict(
        kind="history",
        any_neutral=any_neutral,
        winner_position=OUTCOMES[game.outcome] if same_position else "",
        warmup=warmup,
        bands=calibration["home"].rows("wins"),  # Original home-only response.
        calibration={name: bands.rows() for name, bands in calibration.items()},
        **({"events": events} if details else {}),
        **scores.summary(),
    )
