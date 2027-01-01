"""Check whether soccer win odds overreact to recent home wins. See soccer_hosts.md."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import log
from pathlib import Path

import numpy as np

from statseye.any_sport import names

from . import draws, soccer_attack, soccer_mix, soccer_venue
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v44"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.appeared = set() if sport == "soccer" else None
        self.matches = self.balance = 0
        self.mass = self.recent_balance = 0.0

    def learn_day(self, games):
        super().learn_day(games)
        if self.appeared is None:
            return
        count = net = 0
        for g in games:
            c = g.contest
            self.appeared.update((c.season, t) for t in names(c))
            if not c.neutral:
                count += 1
                net += int(g.margin > 0) - int(g.margin < 0)
        self.matches += count
        self.balance += net
        decay = 0.5 ** (count / 50)
        self.mass = self.mass * decay + count
        self.recent_balance = self.recent_balance * decay + net

    def components(self, game):
        q, a, p = super().components(game)
        if (
            self.appeared is None
            or game.neutral
            or p.draw >= 1 / 3
            or abs(p.home - p.away) <= 1e-15
            or any((game.season, t) not in self.appeared for t in names(game))
        ):
            return q, a, p
        rate = (self.balance + 30) / (self.matches + 200)
        offset = 0.4 * (rate * self.mass - self.recent_balance) / (self.mass + 60)
        fade = min(1, abs(log(p.home / p.away)) / 0.30)
        return q, a, adjusted(p, fade * min(0.10, max(-0.10, offset)))


def season_report(records):
    """Compare the home share among decisive games and the losses on all games."""
    groups = defaultdict(list)
    for record, years, _, _, win, y, _ in records:
        group, restart, _, values, _, _ = record
        delta = values[:, 1, :2] - values[:, 0, :2]
        # The transfer source labels seasons by end year, the primary source by start.
        starts = years - 1 if group == "transfer" else years
        groups[group, restart].append((starts, win, y, delta))
    print(
        "Sample, history, season start, games, decisions, home wins, expected wins, trial expected wins, half Brier and log loss changes, both changes excluding this season"
    )
    for (group, restart), blocks in groups.items():
        years, win, y, delta = (np.concatenate(x) for x in zip(*blocks, strict=True))
        for year in np.unique(years):
            use = years == year
            decisive = use & (y != 1)
            print(
                group,
                "restart" if restart else "continuous",
                year,
                use.sum(),
                decisive.sum(),
                (y[use] == 0).sum(),
                *win[decisive].sum(0),
                *delta[use].mean(0),
                *delta[~use].mean(0),
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    run = partial(soccer_venue.evaluate, models=(Baseline, Trial))
    with ProcessPoolExecutor(args.workers) as workers:
        records = list(workers.map(run, draws.jobs(args.development)))
    if any(record[0][-1].any() for record in records):
        raise ValueError("Soccer favorites changed")
    season_report(records)
    soccer_attack.diagnostics(records)
    results, failures = soccer_mix.summarize(
        (r[0] for r in records), args.development, control="soccer_spread.csv", check_picks=True
    )
    print("Failed comparisons", failures)
    if args.check:
        file = Path(__file__)
        results.check(file.with_name("soccer_hosts_development.csv") if args.development else file)
        expected = (
            []
            if args.development
            else [("primary", "all", "restart"), ("primary", "all", "continuous")]
        )
        if failures != expected:
            parser.exit(1, f"Unexpected soccer decision {failures}\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
