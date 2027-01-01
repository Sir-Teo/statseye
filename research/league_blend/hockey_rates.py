"""Test hockey win odds using season goal totals per game. See hockey_rates.md."""

import argparse
from collections import Counter
from pathlib import Path

from statseye.any_sport import names
from statseye.league_blend import _clip

from . import hockey_losses, strength
from .hockey_totals import check_control, diagnose
from .sports import VERSIONS

Baseline = VERSIONS["v47"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "ice-hockey"
        self.games_with_totals = Counter()
        self.goals = Counter()

    def learn_day(self, games):
        super().learn_day(games)
        if self.enabled:
            for g in games:
                if g.total is None or not abs(g.margin) <= g.total <= 1e140:
                    continue
                for team in (None, *names(g.contest)):
                    key = g.contest.season, team
                    self.games_with_totals[key] += 1
                    self.goals[key] += g.total

    def components(self, game):
        q, a, p = super().components(game)
        league = game.season, None
        h, v = ((game.season, team) for team in names(game))
        if (
            not self.enabled
            or game.neutral
            or self.goals[league] < 1e-140
            or not self.games_with_totals[h]
            or not self.games_with_totals[v]
        ):
            return q, a, p
        mean = self.goals[league] / self.games_with_totals[league]

        def excess(team):
            n = self.games_with_totals[team]
            return (self.goals[team] / mean - n) / (n + 20)

        shift = _clip(0.20 * (excess(v) - excess(h)), 0.20)
        return q, a, strength.adjusted(p, shift)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--picks", action="store_true", help="print the evaluation pick breakdown")
    args = parser.parse_args()
    if args.picks and args.development:
        parser.error("Pick breakdown requires evaluation games")
    scored = {} if args.picks or (args.check and not args.development) else None
    results, passed = hockey_losses.run(
        args.workers,
        args.development,
        models=(Baseline, Trial),
        control=check_control,
        scored=scored,
    )
    source = Path(__file__)
    if scored is not None:
        details, summary = diagnose(scored)
        if args.check:
            details.check(source.with_stem("hockey_rates_picks"))
            if summary != dict(
                intervals=272,
                passing=64,
                width=0.224250858,
                passing_ties=57,
                gains=34,
                gains_at_ties=37,
            ):
                parser.exit(1, "Unexpected probability mixture results\n")
        elif args.picks:
            results = details
    if args.check:
        results.check(source.with_stem("hockey_rates_development") if args.development else source)
        if passed != args.development:
            parser.exit(1, "Unexpected hockey result\n")
    else:
        for row in results.rows:
            print(",".join(row))
