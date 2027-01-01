"""Test variation in goals conceded relative to league scoring. See hockey_conceded.md."""

import argparse
from collections import defaultdict
from math import fsum
from pathlib import Path

from statseye.any_sport import names
from statseye.league_blend import _clip

from . import hockey_losses
from .hockey_totals import check_control, diagnose
from .paired import Comparison
from .sports import VERSIONS
from .strength import adjusted

Baseline = VERSIONS["v52"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        self.conceded = defaultdict(list) if sport == "ice-hockey" else None
        self.league = {}
        super().__init__(sport=sport, **options)

    def learn_day(self, games):
        super().learn_day(games)
        if self.conceded is None:
            return
        for g in games:
            if g.total is None or not abs(g.margin) <= g.total <= 1e140:
                continue
            season = g.contest.season
            h, a = names(g.contest)
            n, mean, ss = self.league.get(season, (0, 0.0, 0.0))
            for team, x in ((h, (g.total - g.margin) / 2), (a, (g.total + g.margin) / 2)):
                self.conceded[season, team].append(x)
                n += 1
                diff = x - mean
                mean += diff / n
                ss += diff * (x - mean)
            self.league[season] = n, mean, ss

    def components(self, game):
        q, a, p = super().components(game)
        if self.conceded is None or game.neutral or game.season not in self.league:
            return q, a, p
        n, mean, ss = self.league[game.season]
        home, away = (self.conceded.get((game.season, t)) for t in names(game))
        variance = ss / n
        if not home or not away or variance <= 0:
            return q, a, p

        def rate(goals):
            squares = fsum((x - mean) ** 2 for x in goals)
            return (squares / variance - len(goals)) / (len(goals) + 40)

        return q, a, adjusted(p, _clip(0.075 * (rate(away) - rate(home)), 0.20))


def run(source, description, models, *, expected, mixture=None):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--check", action="store_true")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--picks", action="store_true")
    output.add_argument("--annual", action="store_true")
    args = parser.parse_args()
    if (args.picks or args.annual) and args.development:
        parser.error("Breakdowns require evaluation games")
    annual = Comparison() if args.annual or (args.check and not args.development) else None
    scored = None if args.development else {}
    results, passed = hockey_losses.run(
        args.workers,
        args.development,
        models=models,
        control=check_control,
        scored=scored,
        annual=annual,
    )
    source = Path(source)
    if scored is not None:
        details, summary = diagnose(scored)
        if args.check:
            annual.check(source.with_stem(source.stem + "_annual"))
            details.check(source.with_stem(source.stem + "_picks"))
            if summary != mixture:
                parser.exit(1, "Unexpected mixture results\n")
        elif args.picks:
            results = details
        elif args.annual:
            results = annual
    if args.check:
        results.check(
            source.with_stem(source.stem + "_development") if args.development else source
        )
        if passed != (args.development or expected):
            parser.exit(1, "Unexpected hockey result\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    run(
        __file__,
        __doc__,
        (Baseline, Trial),
        expected=False,
        mixture=dict(
            intervals=206, passing=4, width=0.010084133, passing_ties=2, gains=0, gains_at_ties=0
        ),
    )
