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


def _order(row: dict) -> tuple:
    """Keep updates in a reproducible order without sorting by the outcomes."""
    return (row["home"], row["away"], row.get("season") or "",
            row.get("neutral") in any_sport.YES, row["date"])  # fmt: skip


def _game(day: str, row: dict, index: int) -> Played:
    # Use only pregame identifiers here. In particular, converting odds to a line or
    # inferring pairs from the entire file would let later rows affect earlier games.
    at = datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp()
    contest = Contest(
        f"{day}-{index:09d}",
        at,
        row.get("season") or day[:4],
        any_sport.side(row["home"]),
        any_sport.side(row["away"]),
        neutral=row.get("neutral") in any_sport.YES,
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
                              _outcome(g.margin))  # fmt: skip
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


def check(rows: list[dict], about: str = "", tell: Tell = _quiet) -> dict:
    """Compare the model and earlier result frequencies on exactly the same games."""
    totals = [0] * BANDS
    expected = [0.0] * BANDS
    wins = [0] * BANDS
    score = baseline = 0.0
    # replay either yields a checked game or explains why the file is too short.
    for n, game in enumerate(replay(rows, about, tell), 1):
        if n == 1:
            first, warmup = game.date, game.prior
        score += _error(game.prediction, game.outcome)
        baseline += _error(game.baseline, game.outcome)
        p = game.prediction[0]
        band = min(int(p * BANDS), BANDS - 1)
        totals[band] += 1
        expected[band] += p
        wins[band] += game.outcome == 0
    return dict(
        kind="history",
        scored=n,
        warmup=warmup,
        first=first,
        last=game.date,
        brier=score / n,
        baseline=baseline / n,
        bands=[
            dict(low=i / BANDS, high=(i + 1) / BANDS, n=k, forecast=expected[i] / k, wins=wins[i])
            for i, k in enumerate(totals)
            if k
        ],
    )
