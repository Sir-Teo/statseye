"""Check the scores-only model or refit the fixture model on each date.

The file has dates but no release times. Every forecast on a day therefore precedes
every result from that day, including when a team plays twice.
"""

from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from math import fsum
from typing import NamedTuple, Protocol

from .. import any_sport, duels
from ..adapt import LEAST, Live
from ..adaptive import Adaptive
from ..adaptive import Chances as Mixed
from ..league_blend import Blend
from ..skill import Contest
from ..starter import Starter, never_level, weight
from . import answer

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


_game = any_sport.day_game
_order = any_sport.day_order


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


def _fixture_chances(past: list[dict], today: list[dict], about: str) -> list[Chances]:
    """Ask Games to come once, withholding the whole day's results and box scores."""
    known = {
        "date", "home", "away", "competition", "season", "neutral", "on", "long", "decided",
        "home_league", "away_league", "home_players", "away_players",
    }
    # The fixture table returns games in start order. Keep their original
    # positions too, as the same sides can meet more than once on a date.
    order = sorted(range(len(today)), key=lambda i: datetime.fromisoformat(
        today[i]["date"]
    ).replace(tzinfo=None))
    fixtures = []
    for i in order:
        row = {k: v for k, v in today[i].items()
               if k in known or k.startswith(("home_known_", "away_known_"))}
        fixtures.append(row | {"home_score": "", "away_score": ""})
    games = answer.who(past + fixtures, about).coming()["games"]
    out = {}
    for i, game in zip(order, games, strict=True):
        out[i] = (game["win"], game["level"] or 0.0, game["lose"])
    return [out[i] for i in range(len(today))]


def completed_days(
    rows: list[dict], about: str, *, adaptive: bool = False, refit: bool = False
) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """Group scored matches by calendar date, keeping other leagues only for refits."""
    finished = [r for r in duels.as_scores(rows) if any_sport.score(r) is not None]
    competitions = {r.get("competition") or "" for r in finished if adaptive or r.get("competition")}
    if not about and len(competitions) > 1:
        raise ValueError("Choose one competition to check")
    about = about or next(iter(competitions), "")
    days = defaultdict(list)
    training = defaultdict(list)
    for row in finished:
        # A kick-off time tells us nothing about when a result became available.
        day = datetime.fromisoformat(row["date"]).date().isoformat()
        if (row.get("competition") or "") == about:
            days[day].append(row)
        if refit:
            training[day].append(row)
    return days, training


def replay(
    rows: list[dict],
    about: str = "",
    tell: Tell = _quiet,
    *,
    timestamps: bool = False,
    appearances: Counter[str] | None = None,
    refit: bool = False,
    adaptive: bool = False,
    promotion: bool = False,
    sport: str | None = None,
    draws: str = "auto",
    shown: bool = False,
) -> Iterator[Checked]:
    """Issue forecasts from earlier dates only. Optionally retain start times for display.

    At each yield the optional counter holds games per side up to the previous day.
    With ``shown``, the scores-only model is helped by Starter under 100 results, as the app shows it.
    With adaptive=True, naming a sport selects Blend with the requested draw rule.
    """
    if sport is not None and not adaptive:
        raise ValueError("Choose adaptive replay to use Blend")
    if sport is None and draws != "auto":
        raise ValueError("Choose a sport for Blend before setting the draw rule")
    if promotion and not adaptive:
        raise ValueError("Promotion applies only to adaptive replay")
    if adaptive and refit:
        raise ValueError("Choose either adaptive or fixture replay")
    days, training = completed_days(rows, about, adaptive=adaptive, refit=refit)
    total = sum(map(len, days.values()))
    counts = [0, 0, 0]
    ratings = _Ratings()
    warmup = []
    live = None
    starter = Starter() if shown and not (adaptive or refit) else None
    won = starter is not None and any_sport.decided(duels.as_scores(rows))
    past = []
    started = False
    for date in sorted(training if refit else days):
        if date not in days:
            past.extend(training[date])
            continue
        prior = sum(counts)
        draw = counts[1] / prior if prior else 0.0
        today = []
        ordered = sorted(days[date], key=_order)
        for i, row in enumerate(ordered):
            game = _game(date, row, i)
            today.append((game, ratings.forecast(game.contest, draw), row["date"]))
        if not started and prior >= LEAST and counts[0] + counts[2]:
            started = True
            tell(f"Learning from the first {prior:,} results")
            if not refit:
                if sport is not None:
                    live = Blend(warmup, sport=sport, promotion=promotion, draws=draws)
                else:
                    live = Adaptive(warmup, promotion=promotion) if adaptive else Live(warmup)
                warmup.clear()
        if started:
            baseline = tuple(n / prior for n in counts)
            if refit:
                tell(f"Refitting for {date} after {prior:,} of {total:,} results")
                chances = _fixture_chances(past, ordered, about)
            for i, (g, rating, when) in enumerate(today):
                if refit:
                    prediction = chances[i]
                else:
                    forecast = live.forecast(g.contest)
                    prediction = (float(forecast.home), float(forecast.draw), float(forecast.away))
                    if starter and (share := weight(prior)):
                        prediction = Mixed(*(share * p + (1 - share) * q for p, q in zip(
                            starter.forecast(g.contest), prediction, strict=True)))  # fmt: skip
                        prediction = tuple(never_level(prediction) if won else prediction)
                yield Checked(when if timestamps else date, *any_sport.names(g.contest), prior, prediction, baseline,
                              _outcome(g.margin), g.contest.neutral, rating)  # fmt: skip
        if adaptive and live is not None:
            live.learn_day([g for g, _, _ in today])
        if starter and any(g.contest.home == g.contest.away for g, _, _ in today):
            starter = None  # Its models take two sides. The page warns of such a slip.
        if starter and weight(prior):
            starter.learn_day([g for g, _, _ in today])
        for g, rating, _ in today:
            outcome = _outcome(g.margin)
            counts[outcome] += 1
            if appearances is not None:
                appearances.update(set(any_sport.names(g.contest)))
            ratings.learn(g.contest, outcome, rating)
            if live is not None and not adaptive:
                live.learn(g)
            elif live is None and not refit:
                warmup.append(g)
        if refit:
            past.extend(training[date])
        if prior // 100 < sum(counts) // 100:
            tell(f"Replaying results in order ({sum(counts):,} of {total:,})")
    if not started:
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
        pick = self.score(outcomes)
        self.record(pick)
        return pick

    @staticmethod
    def score(outcomes: list[tuple[float, float]]) -> _Pick:
        # Never break a tie by name or file order. Average over all choices,
        # including apparent ties separated only by numerical noise.
        best = max(p for p, _ in outcomes)
        top = [i for i, (p, _) in enumerate(outcomes) if best - p <= 1e-12]
        k = len(top)
        return _Pick(
            top, fsum(outcomes[i][0] for i in top) / k, fsum(outcomes[i][1] for i in top) / k
        )

    def record(self, pick: _Pick) -> None:
        self._tied += len(pick.indices) > 1
        self._bands.add(pick.forecast, pick.credit)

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
class _Picks:
    n: int = 0
    expected: float = 0.0
    credit: float = 0.0

    def add(self, pick: _Pick) -> None:
        self.n += 1
        self.expected += pick.forecast
        self.credit += pick.credit


def _group(picks: list[_Picks]) -> dict | None:
    """An absent group has no observed rate, even if the other group missed every pick."""
    if not (n := sum(p.n for p in picks)):
        return None
    return dict(n=n, forecast=fsum(p.expected for p in picks) / n,
                observed=fsum(p.credit for p in picks))  # fmt: skip


@dataclass(slots=True)
class _Day:
    date: str
    brier: float = 0.0
    baseline: float = 0.0
    rating: float = 0.0
    vs_rating: float = 0.0
    vs_baseline: float = 0.0
    single: _Picks = field(default_factory=_Picks)
    tied: _Picks = field(default_factory=_Picks)
    shared_wins: int = 0

    @property
    def scored(self) -> int:
        return self.single.n + self.tied.n

    @property
    def expected(self) -> float:
        return self.single.expected + self.tied.expected

    @property
    def credit(self) -> float:
        return self.single.credit + self.tied.credit


class ScoredDate(Protocol):
    date: str

    @property
    def scored(self) -> int: ...


def omissions(days: Sequence[ScoredDate], totals: list[float], *, dates: bool = False) -> dict | None:
    """Range of event means when each date is omitted in turn, holding forecasts fixed."""
    if len(days) < 2:
        return None
    n = sum(d.scored for d in days)
    total = fsum(totals)
    # A date with even one event can account for nearly the entire difference.
    # Recover the rounding error once so subtracting that date retains the rest.
    residual = fsum([*totals, -total])
    remaining = [
        fsum((total, -value, residual)) / (n - day.scored)
        for day, value in zip(days, totals, strict=True)
    ]
    low, high = min(remaining), max(remaining)
    result = dict(low=low, high=high)
    if dates:
        result.update(
            low_date=days[remaining.index(low)].date, high_date=days[remaining.index(high)].date
        )
    return result


def _period(days: list[_Day], top: dict | None = None) -> dict:
    """Compare equal event weights with equal weights for the scored dates."""
    n = sum(day.scored for day in days)
    busiest = max(days, key=lambda d: d.scored)  # First in date order breaks ties.
    lightest = min(day.scored for day in days)
    means = dict(
        brier=fsum(day.brier for day in days) / n,
        baseline=fsum(day.baseline for day in days) / n,
        rating=fsum(day.rating for day in days) / n,
    )
    # On a balanced schedule the two methods agree exactly, even after rounding.
    daily = means
    if busiest.scored != lightest:
        daily = dict(
            brier=fsum(day.brier / day.scored for day in days) / len(days),
            baseline=fsum(day.baseline / day.scored for day in days) / len(days),
            rating=fsum(day.rating / day.scored for day in days) / len(days),
        )

    def comparison(deltas: list[float]) -> dict:
        return dict(difference=fsum(deltas) / n, omission=omissions(days, deltas, dates=True))

    return dict(
        first=days[0].date,
        last=days[-1].date,
        dates=len(days),
        scored=n,
        **means,
        by_date=dict(busiest=busiest.scored, busiest_date=busiest.date, lightest=lightest, **daily),
        comparisons=dict(
            rating=comparison([d.vs_rating for d in days]),
            baseline=comparison([d.vs_baseline for d in days]),
        ),
        shared_wins=sum(d.shared_wins for d in days),
        pick_groups=dict(
            single=_group([d.single for d in days]), tied=_group([d.tied for d in days])
        ),
        top=top
        or dict(
            n=n,
            forecast=fsum(day.expected for day in days) / n,
            observed=fsum(day.credit for day in days),
            tied=sum(day.tied.n for day in days),
        ),
    )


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
        day.brier += brier
        day.baseline += baseline
        day.rating += rating
        # Keep the paired differences even when the errors are almost equal.
        day.vs_rating += brier - rating
        day.vs_baseline += brier - baseline
        day.shared_wins += any(0 < y < 1 for _, y in outcomes)
        pick = self._top.add(outcomes)
        group = day.single if len(pick.indices) == 1 else day.tied
        group.add(pick)
        return pick.indices

    def summary(self) -> dict:
        """Show both halves of the scored dates without splitting or relearning a day."""
        days = self._days
        cut = len(days) // 2
        periods = [_period(days[:cut]), _period(days[cut:])] if cut else []
        top = self._top.summary() | {
            "leave_one_date": omissions(days, [d.credit - d.expected for d in days])
        }
        return _period(days, top) | {"periods": periods}


def winner_order(home: int, draws: int, away: int) -> dict | None:
    # A draw need not rule out a winner-first export. Require a full training
    # sample of decisive results before warning about their order.
    order = None
    if min(home, away) == 0 and home + away >= LEAST:
        order = dict(position="home" if home else "away", wins=home + away, draws=draws)
    return order


def check(
    rows: list[dict], about: str = "", tell: Tell = _quiet, *,
    details: bool = False, refit: bool = False,
) -> dict:
    """Compare all methods on the same games, optionally keeping each scored forecast."""
    calibration = {name: Bands() for name in OUTCOMES}
    scores = Scores()
    events = []
    any_neutral = False
    # replay either yields a checked game or explains why the file is too short.
    appearances = Counter() if details else None
    options = {"shown": True}
    if details:
        options |= {"timestamps": True, "appearances": appearances}
    if refit:
        options["refit"] = True
    issued = replay(rows, about, tell, **options)
    for n, game in enumerate(issued, 1):
        if n == 1:
            warmup = game.prior
            # Baseline frequencies on the first date recover the exact counts
            # in training. Include those results in the side-order check.
            counts = [round(p * warmup) for p in game.baseline]
        counts[game.outcome] += 1
        any_neutral |= game.neutral
        day = datetime.fromisoformat(game.date).date().isoformat() if details else game.date
        score = _error(game.prediction, game.outcome)
        baseline = _error(game.baseline, game.outcome)
        rating = _error(game.rating, game.outcome)
        outcomes = [(p, i == game.outcome) for i, p in enumerate(game.prediction)]
        picks = scores.add(day, score, baseline, rating, outcomes)
        for name, (p, observed) in zip(OUTCOMES, outcomes, strict=True):
            calibration[name].add(p, observed)
        if appearances is not None:
            events.append(dict(
                date=day, when=game.date, prior=game.prior, event="", neutral=game.neutral,
                names=[game.home, "", game.away], prediction=list(game.prediction),
                appearances=[appearances[game.home], None, appearances[game.away]],
                rating=list(game.rating), baseline=list(game.baseline),
                credit=[float(y) for _, y in outcomes], picks=picks,
                brier=score, rating_error=rating, baseline_error=baseline,
            ))  # fmt: skip
    home, draws, away = counts
    order = winner_order(home, draws, away)
    return dict(
        kind="history",
        **({"refit": True} if refit else {}),
        any_neutral=any_neutral,
        winner_order=order,
        winner_position=order["position"] if order and not draws else "",
        warmup=warmup,
        bands=calibration["home"].rows("wins"),  # Original home-only response.
        calibration={name: bands.rows() for name, bands in calibration.items()},
        **({"events": events} if details else {}),
        **scores.summary(),
    )
