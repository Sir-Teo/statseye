"""Check race winners from earlier results, with equal weight for each race."""

from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from itertools import combinations, groupby
from math import exp, fsum, inf, tanh
from operator import itemgetter
from typing import NamedTuple

from .. import any_race, race
from .._refit import Refits
from ..finishes import selected_places
from .history import Bands, Scores, Tell, _quiet


class Checked(NamedTuple):
    date: str
    event: str
    prior: int
    prediction: dict[str, float]
    winners: frozenset[str]
    rating: dict[str, float]


def _chances(ratings: dict[str, float], field: race.Race) -> dict[str, float]:
    """Softmax over this field only. New starters enter at zero."""
    best = max(ratings.get(n, 0.0) for n in field.entries)
    weights = {n: exp(ratings.get(n, 0.0) - best) for n in field.entries}
    total = fsum(weights.values())
    return {n: w / total for n, w in weights.items()}


def _rate(ratings: dict[str, float], today: list[race.Ran]) -> None:
    """Pairwise Elo with K=1 in natural log odds, averaged over each starter's rivals."""
    changes = defaultdict(float)
    for done in today:
        field = done.race.entries
        for a, b in combinations(field, 2):
            # Unclassified starters tie behind all finishers.
            pa, pb = done.places.get(a, inf), done.places.get(b, inf)
            actual = 0.5 if pa == pb else float(pa < pb)
            gap = ratings.get(a, 0.0) - ratings.get(b, 0.0)
            expected = (1 + tanh(gap / 2)) / 2  # Logistic without exponential overflow.
            change = (actual - expected) / (len(field) - 1)
            changes[a] += change
            changes[b] -= change
    # Even two starts on the same date use the same pre-day ratings.
    for name, change in changes.items():
        ratings[name] = ratings.get(name, 0.0) + change


def _past(rows: list[dict], about: str) -> list[race.Ran]:
    # Extra columns may have been filled in after the race. Even entry order can
    # give away the winner when the file came from a table of results.
    columns = ("date", "race", "name", "season", "place")
    plain = [{k: r.get(k, "") for k in columns} for r in selected_places(rows, about)]
    plain.sort(key=itemgetter("date", "race", "name"))
    past = []
    for field, places in any_race.read(plain, replay=True):
        if not places:
            continue
        # A timestamp distinguishes races, but tells us nothing about the time
        # the results were released. Learn from all of them the following day.
        at = field.at - field.at % any_race.DAY
        past.append(race.Ran(replace(field, at=at), places, at + any_race.DAY))
    return sorted(past, key=lambda r: (r.race.at, r.race.event))


def replay(
    rows: list[dict],
    tell: Tell = _quiet,
    *,
    about: str = "",
    appearances: Counter[str] | None = None,
) -> Iterator[Checked]:
    """Forecast one competition before revealing any result from each day.

    At each yield the optional counter holds starts per entrant up to the previous day.
    """
    past = _past(rows, about)
    model, prior = None, 0
    refits = Refits()
    ratings: dict[str, float] = {}
    for at, group in groupby(past, key=lambda r: r.race.at):
        today = list(group)
        if prior >= race.LEAST:
            if refits.due(past, prior, lambda r: len(r.places) < len(r.race.entries)):
                tell(f"Learning from {prior:,} of {len(past):,} completed races")
                model = race.fit(past[:prior]).model()
            day = datetime.fromtimestamp(at, UTC).date().isoformat()
            for done in today:
                prediction = model.forecast(done.race).win
                first = min(done.places.values())
                winners = frozenset(n for n, place in done.places.items() if place == first)
                rating = _chances(ratings, done.race)
                yield Checked(day, done.race.event, prior, prediction, winners, rating)
            for done in today:
                model.learn(done)
        if appearances is not None:
            for done in today:
                appearances.update(done.race.entries.keys())
        _rate(ratings, today)
        prior += len(today)
    if model is None:
        unit = "race" if len(past) == 1 else "races"
        raise ValueError(
            f"Found {len(past):,} completed {unit}. The check needs at least {race.LEAST} "
            "earlier races and one on a later date, each with two or more entrants and a finisher"
        )


def check(rows: list[dict], tell: Tell = _quiet, *, about: str = "", details: bool = False) -> dict:
    """Compare all methods on the same races, optionally keeping each scored forecast."""
    # In a large field even the favourite can sit below 20%. A single band
    # containing every starter would always have one expected and one actual win.
    bands = Bands((0.001, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.6, 0.8))
    entries = 0
    scores = Scores()
    events = []
    appearances = Counter() if details else None
    issued = replay(rows, tell, about=about, appearances=appearances)
    for n, result in enumerate(issued, 1):
        if n == 1:
            warmup = result.prior
        entries += len(result.prediction)
        even, credit = 1 / len(result.prediction), 1 / len(result.winners)
        score = baseline = rating = 0.0
        outcomes = []
        for name, p in result.prediction.items():
            observed = credit if name in result.winners else 0
            outcomes.append((p, observed))
            bands.add(p, observed)
            score += 0.5 * (p - observed) ** 2
            baseline += 0.5 * (even - observed) ** 2
            rating += 0.5 * (result.rating[name] - observed) ** 2
        picks = scores.add(result.date, score, baseline, rating, outcomes)
        if appearances is not None:
            names = list(result.prediction)
            events.append(dict(
                date=result.date, prior=result.prior, event=result.event,
                names=names, prediction=list(result.prediction.values()),
                appearances=[appearances[name] for name in names],
                rating=[result.rating[name] for name in names], baseline=[even] * len(names),
                credit=[float(y) for _, y in outcomes], picks=picks,
                brier=score, rating_error=rating, baseline_error=baseline,
            ))  # fmt: skip
    summary = scores.summary()
    return dict(
        kind="race_history",
        warmup=warmup,
        calibration={"winner": bands.rows()},
        entries=entries,
        ties=summary["shared_wins"],
        **({"events": events} if details else {}),
        **summary,
    )
