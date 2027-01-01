"""Check tennis forecasts after recent upsets. See tour_upsets.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from functools import partial
from math import log
from pathlib import Path

import numpy as np

from statseye.any_sport import DAY, names

from .opponents import model_forecasts, samples
from .paired import Comparison, adjustment_slopes
from .sports import VERSIONS, inputs
from .strength import adjusted
from .tour_activity import report_completed
from .tour_records import check_previous, summarize
from .tour_wins import by_direction

Baseline = VERSIONS["v39"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.results = defaultdict(list)

    def learn_day(self, games):
        batch = []
        if self._tour is not None and self.prior >= 2 and self.prior > self.draws:
            for g in games:
                if not g.contest.neutral or not g.margin:
                    continue
                p = super().components(g.contest)[2]
                winner = p.home if g.margin > 0 else p.away
                upset = winner / (p.home + p.away) < 0.35
                for player in names(g.contest):
                    batch.append((player, g.contest.at, upset))
        super().learn_day(games)
        for player, at, upset in batch:
            self.results[player].append((at, upset))

    def rate(self, player, at):
        recent = [flag for t, flag in self.results.get(player, ()) if 0 < at - t <= 21 * DAY]
        return sum(recent) / (4 + len(recent))

    def components(self, game):
        q, a, p = super().components(game)
        if (
            self._tour is None
            or not game.neutral
            or p.draw >= 1 / 3
            or abs(p.home - p.away) <= 1e-15
            or not min(self._match(game).seen)
        ):
            return q, a, p
        h, v = (self.rate(player, game.at) for player in names(game))
        shift = max(-0.15, min(0.15, 0.5 * (v - h))) * min(1, abs(log(p.home / p.away)) / 0.30)
        return q, a, adjusted(p, shift)


def july(tour, *, models=(Baseline, Trial)):
    return season_from(tour, 7, models=models)


def season_from(tour, month, *, models):
    _, seasons = inputs(tour, 2025, 2025)
    cutoff = date(2025, month, 1).isoformat()
    reset = {2025: [r for r in seasons[2025] if r["date"] >= cutoff]}
    rows = model_forecasts(reset, 2025, 1, models)
    days, old, new, y, _ = zip(*rows, strict=True)
    return np.array(days), np.stack((old, new), axis=1), np.array(y)


def development(group, workers, *, models=(Baseline, Trial), version="v39"):
    """Reproduce the six development views, including separate July resets."""
    results = Comparison()
    results.rows[0].append("affected")
    cutoff = date(2025, 7, 1).toordinal()
    with ProcessPoolExecutor(workers) as pool:
        for (key, (days, pair, y)), reset in zip(
            group, pool.map(partial(july, models=models), [k for k, _ in group]), strict=True
        ):
            early = days < cutoff
            if (
                not (reset[0] >= cutoff).all()
                or not np.array_equal(days[-len(reset[0]) :], reset[0])
                or not np.array_equal(y[-len(reset[2]) :], reset[2])
            ):
                raise ValueError("July restart does not match the full-season schedule")
            for label, p, outcomes in [
                ("early", pair[early], y[early]),
                ("carry", pair[~early], y[~early]),
                ("reset", reset[1], reset[2]),
            ]:
                view_days = (
                    reset[0] if label == "reset" else days[early if label == "early" else ~early]
                )
                if not summarize(
                    results,
                    key + " " + label,
                    label != "carry",
                    view_days,
                    p,
                    outcomes,
                    version=version,
                ):
                    raise ValueError("Changed tennis development result")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = Comparison()
    results.rows[0].append("affected")
    decisions = []
    for first, last, lag, suffix, group, pooled in samples(
        (Baseline, Trial), development=args.development, workers=args.workers
    ):
        for tour, data in [*group, ("both", pooled)]:
            passed = summarize(results, tour + suffix, first == last, *data, version="v39")
            if tour == "both" and lag == 1:
                decisions.append(passed)
        by_direction(*pooled[1:])
        print("Slopes", first, last, lag, *adjustment_slopes(*pooled[1:]).mean(0))
        if args.development:
            views = development(group, args.workers)
            path = Path(__file__).with_name("tour_upsets_development.csv")
            if args.check:
                with path.open(newline="") as stream:
                    if views.rows != list(csv.reader(stream)):
                        raise ValueError("Development scores or coverage changed")
            else:
                for row in views.rows:
                    print(",".join(row))
        else:
            report_completed(group, first, last, lag)
    if not args.development:
        check_previous(results, Path(__file__).with_name("tour_activity.csv"))
    print("Required comparisons", decisions)
    if args.check:
        if not args.development:
            results.check(__file__)
        expected = [True] if args.development else [False, False]
        if decisions != expected:
            parser.exit(1, "Unexpected tennis decision\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
