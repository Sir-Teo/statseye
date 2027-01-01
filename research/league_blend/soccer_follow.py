"""Test earlier opponents' subsequent results in soccer. See soccer_follow.md."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import fsum
from pathlib import Path

from statseye.any_sport import names

from . import draws, soccer_attack, soccer_mix, soccer_venue
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v48"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.meetings = defaultdict(list) if sport == "soccer" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.meetings is None:
            return
        for g in games:
            c = g.contest
            home, away = names(c)
            result = 1 if g.margin > 0 else -1 if g.margin < 0 else 0
            self.meetings[c.season, home].append((c.at, away, result))
            self.meetings[c.season, away].append((c.at, home, -result))

    def offset(self, game):
        if self.meetings is None or game.neutral:
            return 0.0
        home, away = names(game)
        if any((game.season, t) not in self.meetings for t in (home, away)):
            return 0.0

        def effect(team):
            history = self.meetings[game.season, team]
            terms = []
            for at, opponent, result in history:
                if not result:
                    continue
                later = [
                    outcome
                    for when, other, outcome in self.meetings[game.season, opponent]
                    if when > at and other != team
                ]
                terms.append(result * sum(later) / (6 + len(later)))
            return 2 * fsum(terms) / (30 + len(history))

        return max(-0.10, min(0.10, effect(home) - effect(away)))

    def components(self, game):
        quick, adaptive, p = super().components(game)
        return quick, adaptive, adjusted(p, self.offset(game))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    run = partial(soccer_venue.evaluate, models=(Baseline, Trial))
    with ProcessPoolExecutor(args.workers) as pool:
        records = list(pool.map(run, draws.jobs(args.development)))
    soccer_attack.diagnostics(records)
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
            Path(__file__).with_name("soccer_follow_development.csv")
            if args.development
            else __file__
        )
        results.check(path)
        expected = (
            []
            if args.development
            else [
                ("transfer", "all", "restart"),
                ("pooled", "correct", "restart"),
                ("transfer", "all", "continuous"),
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
