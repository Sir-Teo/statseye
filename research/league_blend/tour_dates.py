"""Check earlier tennis dates shared with highly rated players. See tour_dates.md."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from functools import partial
from math import fsum
from pathlib import Path

import numpy as np

from statseye.any_sport import DAY, names

from .opponents import check_control, report, samples
from .paired import Comparison, adjustment_slopes, changed_picks
from .report import scores
from .sports import VERSIONS
from .strength import adjusted
from .tour_activity import report_completed
from .tour_records import check_previous
from .tour_upsets import season_from

Baseline = VERSIONS["v44"][1]


class Trial(Baseline):
    def __init__(self, **options):
        super().__init__(**options)
        self.credits = defaultdict(list)

    def learn_day(self, games):
        credits = []
        if self._tour is not None:
            matches = [names(g.contest) for g in games]
            counts = [sum(self._tour.elo.get(t, 0) >= 0.60 for t in pair) for pair in matches]
            total = sum(counts)
            for game, pair, count in zip(games, matches, counts, strict=True):
                at = game.contest.at
                share = (total - count) / max(1, 2 * len(matches) - 2)
                for t in pair:
                    if not self._tour.active(t, at):
                        credits.append((t, at, share))
        super().learn_day(games)
        for t, at, share in credits:
            self.credits[t].append((at, share))

    def average(self, player, at):
        fractions = [s for t, s in self.credits.get(player, ()) if 0 < at - t <= 60 * DAY]
        return fsum(fractions) / (3 + len(fractions))

    def components(self, game):
        q, a, p = super().components(game)
        if self._tour is None or not game.neutral or not min(self._match(game).seen):
            return q, a, p
        h, v = (self.average(t, game.at) for t in names(game))
        return q, a, adjusted(p, max(-0.15, min(0.15, 2 * (h - v))))


def summarize(results, label, restart, days, pair, y, *, control="v44"):
    z = np.log(pair[:, :, 0] / pair[:, :, 2])
    shift = abs(z[:, 1] - z[:, 0])
    if (shift > 0.15 + 1e-12).any():
        raise ValueError("Tennis shift exceeded cap")
    values = scores(pair, y)
    better = results.add(label, restart, values)
    changed = changed_picks(pair)
    results.rows[-1].extend([str((shift > 1e-12).sum()), str(changed.sum())])
    if label.startswith("both"):
        report(days, values)
        print("Slopes", *adjustment_slopes(pair, y).mean(0))
        print("Changed picks", changed.sum(), "correct", values[changed, :, 2].sum(0))
        if label == "both":
            check_control(restart, values, control)
    return better and values[:, 1, 2].sum() >= values[:, 0, 2].sum()


def timing(results, days, pair, y, restart, lag):
    """Check if the carryover difference lasts after the 60-day window."""
    early = days < date(2026, 1, 1).toordinal() + 60
    shifts = abs(np.diff(np.log(pair[:, :, 0] / pair[:, :, 2]), axis=1).ravel())
    changed = changed_picks(pair)
    values = scores(pair, y)
    for label, mask in (("first 60 days", early), ("later", ~early)):
        results.add(f"{lag}d {label}", restart, values[mask])
        results.rows[-1].extend(
            [
                str((shifts[mask] > 1e-12).sum()),
                str(changed[mask].sum()),
                f"{shifts[mask].mean():.9f}",
                str((shifts[mask] >= 0.15 - 1e-12).sum()),
            ]
        )


def development(results, group, workers, models, months):
    starts = [(key, month) for month in months for key, _ in group]
    replay = partial(season_from, models=models)
    tours = dict(group)
    with ProcessPoolExecutor(workers) as pool:
        jobs = pool.map(replay, *zip(*starts, strict=True))
        for (key, month), reset in zip(starts, jobs, strict=True):
            days, pair, y = tours[key]
            cutoff = date(2025, month, 1).toordinal()
            if (
                (reset[0] < cutoff).any()
                or not np.array_equal(days[-len(reset[0]) :], reset[0])
                or not np.array_equal(y[-len(reset[2]) :], reset[2])
            ):
                raise ValueError(f"Unexpected {key} reset in month {month}")
            if month != 7:
                summarize(results, f"{key} reset {month:02}", True, *reset)
                continue
            early = days < cutoff
            for label, mask in [("early", early), ("carry", ~early)]:
                summarize(
                    results, key + " " + label, label == "early", days[mask], pair[mask], y[mask]
                )
            summarize(results, key + " reset", True, *reset)


def run_study(
    source,
    description,
    candidate,
    expected,
    *,
    months=(7,),
    baseline=Baseline,
    control="v44",
    previous="tour_balance.csv",
    verified=None,
):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    models = (baseline, verified if args.check and verified else candidate)
    results = Comparison()
    results.rows[0].extend(["affected", "changed_picks"])
    periods = Comparison()
    periods.rows[0].extend(["affected", "changed_picks", "mean_absolute_shift", "capped"])
    passed = []
    for first, last, lag, suffix, group, pooled in samples(
        models, development=args.development, workers=args.workers
    ):
        for key, data in [*group, ("both", pooled)]:
            ok = summarize(results, key + suffix, first == last, *data, control=control)
            if key == "both" and lag == 1:
                passed.append(bool(ok))
        if args.development:
            development(results, group, args.workers, models, months)
        else:
            report_completed(group, first, last, lag)
            timing(periods, *pooled, first == last, lag)
    if not args.development:
        check_previous(results, Path(__file__).with_name(previous))
    print("Required comparisons", passed)
    if args.check:
        path = Path(source)
        results.check(path.with_name(path.stem + "_development.csv") if args.development else path)
        if not args.development:
            periods.check(path.with_name(path.stem + "_timing.csv"))
        if passed != ([True] if args.development else expected):
            parser.exit(1, "Unexpected tennis decision\n")
    else:
        if not args.development:
            for row in periods.rows:
                print(",".join(row))
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    run_study(__file__, __doc__, Trial, [False, False])
