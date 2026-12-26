"""Check the scores-only model on completed games, one date at a time.

The file has dates but no release times. Every forecast on a day therefore precedes
every result from that day, including when a team plays twice.
"""

from collections import defaultdict
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from math import fsum
from typing import NamedTuple

from .. import any_sport
from ..adapt import LEAST, Live, Played
from ..skill import Contest

BANDS = 5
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
    neutral: bool = False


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


def replay(rows: list[dict], about: str = "", tell: Tell = _quiet) -> Iterator[Checked]:
    """Issue forecasts from earlier dates only, refitting as the available history grows."""
    finished = [r for r in rows if any_sport.score(r) is not None]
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
    warmup = []
    live = None
    for date in sorted(days):
        prior = sum(counts)
        today = [_game(date, r, i) for i, r in enumerate(sorted(days[date], key=_order))]
        if live is None and prior >= LEAST and counts[0] + counts[2]:
            tell(f"Learning from the first {prior:,} results")
            live = Live(warmup)
            warmup.clear()
        if live is not None:
            baseline = tuple(n / prior for n in counts)
            for g in today:
                forecast = live.forecast(g.contest)
                prediction = (float(forecast.home), float(forecast.draw), float(forecast.away))
                yield Checked(date, *any_sport.names(g.contest), prior, prediction, baseline,
                              _outcome(g.margin), g.contest.neutral)  # fmt: skip
        for g in today:
            counts[_outcome(g.margin)] += 1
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

    def __init__(self):
        self._totals = [0] * BANDS
        self._expected = [0.0] * BANDS
        self._observed: list[int | float] = [0] * BANDS

    def add(self, p: float, observed: int | float) -> None:
        # Each band includes its lower edge. The final one also includes 100%.
        i = min(int(p * BANDS), BANDS - 1)
        self._totals[i] += 1
        self._expected[i] += p
        self._observed[i] += observed

    def rows(self, count: str = "observed") -> list[dict]:
        return [
            {
                "low": i / BANDS,
                "high": (i + 1) / BANDS,
                "n": n,
                "forecast": self._expected[i] / n,
                count: self._observed[i],
            }
            for i, n in enumerate(self._totals)
            if n
        ]


def check(rows: list[dict], about: str = "", tell: Tell = _quiet) -> dict:
    """Compare the model and earlier result frequencies on exactly the same games."""
    calibration = {name: Bands() for name in OUTCOMES}
    score = baseline = 0.0
    any_neutral = False
    same_position = True
    # replay either yields a checked game or explains why the file is too short.
    for n, game in enumerate(replay(rows, about, tell), 1):
        if n == 1:
            first, warmup = game.date, game.prior
        # Some exports always put the winner first or last. Include the warmup
        # in this check using the result frequencies known before today's games.
        same_position &= game.baseline[game.outcome] == 1
        any_neutral |= game.neutral
        score += _error(game.prediction, game.outcome)
        baseline += _error(game.baseline, game.outcome)
        for i, name in enumerate(OUTCOMES):
            calibration[name].add(game.prediction[i], game.outcome == i)
    return dict(
        kind="history",
        any_neutral=any_neutral,
        winner_position=OUTCOMES[game.outcome] if same_position else "",
        scored=n,
        warmup=warmup,
        first=first,
        last=game.date,
        brier=score / n,
        baseline=baseline / n,
        bands=calibration["home"].rows("wins"),  # Original home-only response.
        calibration={name: bands.rows() for name, bands in calibration.items()},
    )
