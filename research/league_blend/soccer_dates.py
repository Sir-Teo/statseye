"""Test earlier soccer dates with four or fewer matches. See soccer_dates.md."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from statseye.any_sport import names

from . import draws, soccer_mix, soccer_venue
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v54"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.dates = defaultdict(list) if sport == "soccer" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.dates is None:
            return
        sizes = Counter(g.contest.season for g in games)
        for g in games:
            c = g.contest
            for team in names(c):
                self.dates[c.season, team].append(sizes[c.season])

    def offset(self, game):
        if self.dates is None or game.neutral:
            return 0.0
        histories = [self.dates.get((game.season, t), ()) for t in names(game)]
        n = min(map(len, histories))
        if not n:
            return 0.0
        home, away = (sum(size <= 4 for size in h) / len(h) for h in histories)
        return max(-0.10, min(0.10, 0.15 * n / (n + 4) * (home - away)))

    def components(self, game):
        q, a, p = super().components(game)
        return q, a, adjusted(p, self.offset(game))


def diagnostics(records):
    groups = defaultdict(list)
    for record, years, shift, slopes, win, y, _ in records:
        group, restart, _, values, _, picks = record
        delta = values[:, 1, :3] - values[:, 0, :3]
        groups[group, restart].append((years, shift, slopes, win, y, picks, delta))
    for (group, restart), samples in groups.items():
        years, shift, slopes, win, y, picks, delta = (
            np.concatenate(v) for v in zip(*samples, strict=True)
        )
        print(group, "restart" if restart else "continuous")
        print("Slope at baseline", slopes.mean(0))
        print(
            "Seasons improving both",
            sum((delta[years == year, :2].sum(0) < 0).all() for year in np.unique(years)),
            "of",
            len(np.unique(years)),
        )
        for label, mask in (("raised", shift > 1e-12), ("lowered", shift < -1e-12)):
            decisive = mask & (y != 1)
            if decisive.any():
                print(
                    label,
                    mask.sum(),
                    "switches",
                    picks[mask].sum(),
                    "total changes",
                    delta[mask].sum(0),
                    "decisive games",
                    decisive.sum(),
                    "home before and after",
                    win[decisive].mean(0),
                    "observed",
                    (y[decisive] == 0).mean(),
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    run = partial(soccer_venue.evaluate, models=(Baseline, Trial))
    with ProcessPoolExecutor(args.workers) as pool:
        records = list(pool.map(run, draws.jobs(args.development)))
    diagnostics(records)
    if not args.development:
        count, slopes = soccer_venue.short_slopes(records)
        print("Short continuous histories", count, "mean slopes", slopes)
        if count != 1925 or not (slopes > 0).all():
            parser.exit(1, "Unexpected change to the short-history comparison\n")
    results, failures = soccer_mix.summarize(
        (r[0] for r in records), args.development, control="soccer_spread.csv", check_picks=True
    )
    print("Failed comparisons", failures)
    if args.check:
        path = (
            Path(__file__).with_name("soccer_dates_development.csv")
            if args.development
            else __file__
        )
        results.check(path)
        expected = (
            []
            if args.development
            else [
                ("pooled", "correct", "restart"),
                ("primary", "all", "continuous"),
                ("pooled", "correct", "continuous"),
                ("earlier", "2-99", "continuous"),
            ]
        )
        if failures != expected:
            parser.exit(1, f"Unexpected soccer decision {failures}\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
