"""Exploratory comparison before the usual 20-result start, using local scores only.

    python -m research.adaptive.early
    python -m research.adaptive.early --validation

Use the same two-season files and synthetic leagues as the main comparison.
Both methods need two results including a win. Live skips its search below 20.
"""

import argparse
from collections import defaultdict
from datetime import datetime
from math import log

from statseye import any_sport
from statseye.adapt import Live
from statseye.adaptive import Adaptive
from statseye.gui.history import _error, _outcome

from .historical import DEVELOPMENT, VALIDATION, season
from .simulation import league, report


def losses(model, game):
    forecast = model.forecast(game.contest)
    chances = forecast.home, forecast.draw, forecast.away
    outcome = _outcome(game.margin)
    return _error(chances, outcome), -log(max(1e-9, chances[outcome]))


def compare(rows, *, promotion):
    days = defaultdict(list)
    for row in rows:
        day = datetime.fromisoformat(row["date"]).date().isoformat()
        days[day].append(row)
    warmup, pairs = [], []
    prior = 0
    original = None
    for day, fixtures in sorted(days.items()):
        if prior >= 20:
            break
        today = [
            any_sport.day_game(day, row, i)
            for i, row in enumerate(sorted(fixtures, key=any_sport.day_order))
        ]
        if original is None and prior >= 2 and any(g.margin for g in warmup):
            original = Live(warmup)
            adaptive = Adaptive(warmup, promotion=promotion)
        if original is None:
            warmup.extend(today)
        else:
            # Include the full final day even if it takes the total through 20.
            pairs.extend((losses(original, g), losses(adaptive, g)) for g in today)
            for g in today:
                original.learn(g)
            adaptive.learn_day(today)
        prior += len(today)
    return pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", action="store_true")
    args = parser.parse_args()
    football, synthetic = [], []
    for code, years in (VALIDATION if args.validation else DEVELOPMENT).items():
        for year in years:
            rows = season(code, year, False) + season(code, year + 1, False)
            football.append(compare(rows, promotion=True))
    start = 600 if args.validation else 0
    for seed in range(start, start + 48):
        rows, _ = league(seed)
        synthetic.append(compare(rows, promotion=False))
    print("Exploratory comparison with 2–19 prior results. Lower is better.")
    report({"football": football, "synthetic": synthetic})


if __name__ == "__main__":
    main()
