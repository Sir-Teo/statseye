"""Check race winners from earlier results, with equal weight for each race."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from itertools import groupby
from operator import itemgetter
from typing import NamedTuple

from .. import any_race, race
from ..adapt import GROW
from .history import Bands, Tell, _quiet


class Checked(NamedTuple):
    date: str
    event: str
    prior: int
    prediction: dict[str, float]
    winners: frozenset[str]


def _past(rows: list[dict]) -> list[race.Ran]:
    # Extra columns may have been filled in after the race. Even entry order can
    # give away the winner when the file came from a table of results.
    if not rows:
        return []
    columns = ("date", "race", "name", "season", "place")
    plain = [{k: r.get(k, "") for k in columns} for r in rows]
    plain.sort(key=itemgetter("date", "race", "name"))
    past = []
    for field, places in any_race.read(plain):
        if not places:
            continue
        # A timestamp distinguishes races, but tells us nothing about the time
        # the results were released. Learn from all of them the following day.
        at = field.at - field.at % any_race.DAY
        past.append(race.Ran(replace(field, at=at), places, at + any_race.DAY))
    return sorted(past, key=lambda r: (r.race.at, r.race.event))


def replay(rows: list[dict], tell: Tell = _quiet) -> Iterator[Checked]:
    """Forecast every entrant before revealing any result from that day."""
    past = _past(rows)
    model, looked, prior = None, 0, 0
    for at, group in groupby(past, key=lambda r: r.race.at):
        today = list(group)
        if prior >= race.LEAST:
            if model is None or prior >= GROW * looked:
                tell(f"Learning from {prior:,} of {len(past):,} completed races")
                model = race.fit(past[:prior]).model()
                looked = prior
            day = datetime.fromtimestamp(at, UTC).date().isoformat()
            for done in today:
                prediction = model.forecast(done.race).win
                first = min(done.places.values())
                winners = frozenset(n for n, place in done.places.items() if place == first)
                yield Checked(day, done.race.event, prior, prediction, winners)
            for done in today:
                model.learn(done)
        prior += len(today)
    if model is None:
        unit = "race" if len(past) == 1 else "races"
        raise ValueError(
            f"Found {len(past):,} completed {unit}. The check needs at least {race.LEAST} "
            "earlier races and one on a later date, each with two or more entrants and a finisher"
        )


def check(rows: list[dict], tell: Tell = _quiet) -> dict:
    """Compare winner chances with an equal chance per starter, sharing ties equally."""
    bands = Bands()
    entries = ties = 0
    score = baseline = 0.0
    for n, result in enumerate(replay(rows, tell), 1):
        if n == 1:
            first, warmup = result.date, result.prior
        entries += len(result.prediction)
        ties += len(result.winners) > 1
        even, credit = 1 / len(result.prediction), 1 / len(result.winners)
        for name, p in result.prediction.items():
            observed = credit if name in result.winners else 0
            bands.add(p, observed)
            score += 0.5 * (p - observed) ** 2
            baseline += 0.5 * (even - observed) ** 2
    return dict(
        kind="race_history",
        scored=n,
        warmup=warmup,
        first=first,
        last=result.date,
        brier=score / n,
        baseline=baseline / n,
        calibration={"winner": bands.rows()},
        entries=entries,
        ties=ties,
    )
