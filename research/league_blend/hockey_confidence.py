"""Test hockey confidence using team scoring rates. See hockey_confidence.md."""

import argparse
from collections import Counter, defaultdict
from math import fsum, log
from pathlib import Path

from statseye.any_sport import names
from statseye.league_blend import _clip

from . import hockey_losses
from .hockey_totals import check_control
from .paired import Comparison, VerifyTrial
from .sports import VERSIONS
from .strength import adjusted

Baseline, Current = VERSIONS["v53"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        self.enabled = sport == "ice-hockey" and options.get("draws", "auto") == "auto"
        self.totals = defaultdict(list)
        self.goals = Counter()
        self.games = Counter()
        super().__init__(sport=sport, **options)

    def learn_day(self, games):
        super().learn_day(games)
        if self.enabled:
            for g in games:
                c = g.contest
                if g.total is None or not abs(g.margin) <= g.total <= 1e140:
                    continue
                self.goals[c.season] += g.total
                self.games[c.season] += 1
                for team in names(c):
                    self.totals[c.season, team].append(g.total)

    def components(self, game):
        q, a, p = super().components(game)
        if (
            not self.enabled
            or game.neutral
            or self.goals[game.season] < 1e-140
            or p.draw >= 1 / 3
            or abs(p.home - p.away) <= 1e-15
        ):
            return q, a, p
        home, away = (self.totals.get((game.season, t)) for t in names(game))
        if not home or not away:
            return q, a, p
        mean = self.goals[game.season] / self.games[game.season]

        def rate(totals):
            return (fsum(totals) + 5 * mean) / (len(totals) + 5)

        bound = min(0.10, abs(log(p.home / p.away)) / 2)
        shift = _clip(0.20 * log(rate(away) / rate(home)), bound)
        return q, a, adjusted(p, shift)


class Verified(VerifyTrial, Current):
    trial = Trial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--annual", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    annual = Comparison()
    results, passed = hockey_losses.run(
        args.workers,
        args.development,
        models=(Baseline, Verified),
        cap=0.10,
        control=check_control,
        annual=annual,
    )
    if any(int(row[10]) for row in results.rows[1:]):
        raise ValueError("Hockey confidence changed a favorite")
    source = Path(__file__)
    if args.development:
        source = source.with_stem(source.stem + "_development")
    if args.check:
        results.check(source)
        annual.check(source.with_stem(source.stem + "_annual"))
        if not passed:
            parser.exit(1, "Unexpected hockey confidence result\n")
    else:
        for row in (annual if args.annual else results).rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
