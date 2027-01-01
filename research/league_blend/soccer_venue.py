"""Check short soccer histories and the last venue. See soccer_venue.md."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import exp

import numpy as np

from statseye.adaptive import Chances, league_days
from statseye.any_sport import names

from . import draws, soccer_mix
from .paired import adjustment_slopes
from .sports import VERSIONS, paired_models

Baseline = VERSIONS["v40"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.venues = {} if sport == "soccer" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.venues is None:
            return
        today = defaultdict(list)
        for g in games:
            c = g.contest
            for team, side in zip(names(c), (1, -1), strict=True):
                today[c.season, team].append(0 if c.neutral else side)
        for key, visits in today.items():
            count, _ = self.venues.get(key, (0, 0))
            self.venues[key] = count + len(visits), sum(visits) / len(visits)

    def offset(self, game):
        if self.venues is None or game.neutral:
            return 0.0
        home, away = (self.venues.get((game.season, t), (0, 0)) for t in names(game))
        n = min(home[0], away[0])
        return 0.10 * (home[1] - away[1]) / (1 + n**2) if n else 0.0

    def components(self, game):
        quick, adaptive, p = super().components(game)
        shift = self.offset(game)
        if shift:
            win = p.home / (p.home + p.away * exp(-shift))
            p = Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))
        return quick, adaptive, p


def previous_season(seasons, cutoff, restart):
    """Label scored games after replay. Never supply these labels to the trial."""
    present = set()
    prior = wins = 0
    labels = []
    for year, fixtures in sorted(seasons.items()):
        if restart:
            prior = wins = 0
        days = defaultdict(list)
        for row in fixtures:
            days[row["date"]].append(row)
        earlier, present = present, set()
        for day in league_days(days):
            for game in day.games:
                teams = names(game.contest)
                if year >= cutoff and prior >= 2 and wins:
                    labels.append((year, sum(t in earlier for t in teams) if earlier else -1))
                present.update(teams)
            prior += len(day.games)
            wins += sum(g.margin != 0 for g in day.games)
    return np.asarray(labels)


def evaluate(job, *, models=(Baseline, Trial)):
    _, _, seasons, cutoff, restart = job
    p, y, years = paired_models("soccer", seasons, cutoff, restart, *models, check_inputs=True)
    record = soccer_mix.comparison(job, p, y)
    shift = np.log(p[:, 1, 0] / p[:, 1, 2]) - np.log(p[:, 0, 0] / p[:, 0, 2])
    if (abs(shift) > 0.10 + 1e-12).any():
        raise ValueError("Previous venue shift exceeded its bound")
    labels = previous_season(seasons, cutoff, restart)
    if not np.array_equal(years, labels[:, 0]):
        raise ValueError("Wrong coverage for previous season labels")
    wins = p[:, :, 0] / (1 - p[:, :, 1])
    return record, years, shift, adjustment_slopes(p, y), wins, y, labels[:, 1]


def short_slopes(records):
    """Pool by match over continuous histories with 2–99 prior league results."""
    rows = []
    for record, _, _, slopes, *_ in records:
        _, restart, _, _, prior, _ = record
        if not restart:
            rows.append(slopes[(prior >= 2) & (prior < 100)])
    pooled = np.concatenate(rows)
    if not len(pooled):
        raise ValueError("Missing short continuous histories")
    return len(pooled), pooled.mean(0)


def diagnostics(records):
    groups = defaultdict(list)
    for record, *data in records:
        group, restart, _, values, _, _ = record
        delta = values[:, 1, :3] - values[:, 0, :3]
        groups[group, restart].append((*data, delta))
    for (group, restart), samples in groups.items():
        years, shift, slopes, win, y, returning, delta = (
            np.concatenate(v) for v in zip(*samples, strict=True)
        )
        print(group, "restart" if restart else "continuous")
        print("Mean slopes", slopes.mean(0))
        print(
            "Seasons improving both",
            sum((delta[years == year, :2].sum(0) < 0).all() for year in np.unique(years)),
            "of",
            len(np.unique(years)),
        )
        switch = np.isclose(shift, -0.10, rtol=0, atol=1e-12)
        repeat = np.isclose(shift, 0.10, rtol=0, atol=1e-12)
        changed = abs(shift) > 1e-12
        for label, mask in [
            ("switch", switch),
            ("repeat", repeat),
            ("other changes", changed & ~switch & ~repeat),
            ("first season", changed & (returning == -1)),
            ("at least one absent", changed & (returning >= 0) & (returning < 2)),
            ("both returning", changed & (returning == 2)),
        ]:
            decisive = mask & (y != 1)
            print(label, mask.sum(), "total change", delta[mask].sum(0))
            if decisive.any():
                print(
                    "Decisive",
                    decisive.sum(),
                    "home wins",
                    (y[decisive] == 0).sum(),
                    "predicted",
                    win[decisive].mean(0),
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        records = list(pool.map(evaluate, draws.jobs(args.development)))
    diagnostics(records)
    results, failures = soccer_mix.summarize(
        (r[0] for r in records), args.development, control="soccer_pace.csv", check_picks=True
    )
    print("Failed comparisons", failures)
    if args.check:
        results.check(__file__)
        if failures != [("transfer", "all", "continuous")]:
            parser.exit(1, f"Unexpected soccer decision {failures}\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
