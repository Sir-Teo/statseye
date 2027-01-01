"""Test scoring patterns in soccer winner odds. See soccer_attack.md."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from statseye.any_sport import names

from . import draws, soccer_mix, soccer_venue
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v44"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.league = defaultdict(lambda: (0, 0.0)) if sport == "soccer" else None
        self.teams = defaultdict(lambda: (0, 0.0, 0.0))

    def learn_day(self, games):
        super().learn_day(games)
        if self.league is None:
            return
        for g in games:
            if g.total is None or not abs(g.margin) <= g.total <= 1e140:
                continue
            c = g.contest
            n, goals = self.league[c.season]
            self.league[c.season] = n + 1, goals + g.total
            for team, side in zip(names(c), (1, -1), strict=True):
                key = c.season, team
                n, goals, margin = self.teams[key]
                self.teams[key] = n + 1, goals + g.total, margin + side * g.margin

    def offset(self, game, p):
        if self.league is None or game.neutral:
            return 0.0
        n, goals = self.league.get(game.season, (0, 0))
        teams = [(game.season, t) for t in names(game)]
        if not goals or any(key not in self.teams for key in teams):
            return 0.0
        gap = (p.home - p.away) / (p.home + p.away)

        def terms(key):
            count, total, diff = self.teams[key]
            return (total / goals * n - count) / (count + 10), diff / goals * n / (count + 10)

        home, away = map(terms, teams)
        shift = 0.25 * (home[0] - away[0] + gap * (home[1] + away[1]))
        return min(0.10, max(-0.10, shift))

    def components(self, game):
        quick, adaptive, p = super().components(game)
        return quick, adaptive, adjusted(p, self.offset(game, p))


def diagnostics(records):
    groups = defaultdict(list)
    for record, years, shift, slopes, win, *_ in records:
        group, restart, _, values, _, picks = record
        delta = values[:, 1, :3] - values[:, 0, :3]
        groups[group, restart].append((years, shift, slopes, abs(win[:, 0] - 0.5), picks, delta))
    for (group, restart), samples in groups.items():
        years, shift, slopes, gap, picks, delta = (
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
        for label, mask in [
            ("below 55%", gap < 0.05),
            ("55 to 70%", (gap >= 0.05) & (gap < 0.2)),
            ("70% or above", gap >= 0.2),
            ("capped", abs(shift) >= 0.1 - 1e-12),
        ]:
            print(
                label,
                mask.sum(),
                "changed picks",
                picks[mask].sum(),
                "total change",
                delta[mask].sum(0),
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
    results, failures = soccer_mix.summarize(
        (r[0] for r in records), args.development, control="soccer_spread.csv", check_picks=True
    )
    print("Failed comparisons", failures)
    if args.check:
        if args.development:
            results.check(Path(__file__).with_name("soccer_attack_development.csv"))
            if failures != [("earlier", "2-99", "continuous")]:
                parser.exit(1, f"Unexpected development results {failures}\n")
            return
        results.check(__file__)
        if failures != [
            ("pooled", "correct", "restart"),
            ("primary", "all", "continuous"),
            ("pooled", "correct", "continuous"),
        ]:
            parser.exit(1, f"Unexpected soccer decision {failures}\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
