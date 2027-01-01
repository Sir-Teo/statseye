"""Test soccer teams with one venue role this season. See soccer_roles.md."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import exp

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import names

from . import draws, soccer_mix, soccer_venue
from .paired import VerifyTrial
from .sports import VERSIONS

Baseline, Current = VERSIONS["v41"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.roles = {} if sport == "soccer" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.roles is None:
            return
        for g in games:
            c = g.contest
            for team, side in zip(names(c), (1, -1), strict=True):
                key = c.season, team
                if c.neutral or self.roles.get(key, side) != side:
                    self.roles[key] = 0
                else:
                    self.roles[key] = side

    def offset(self, game):
        if self.roles is None or game.neutral:
            return 0.0
        home, away = names(game)
        if any((game.season, team) not in self.roles for team in (home, away)):
            return 0.0

        def contribution(team):
            count = self._ratings._before(team, game.season).games
            return 0.35 * self.roles[game.season, team] / (6 + count)

        return contribution(home) - contribution(away)

    def components(self, game):
        quick, adaptive, p = super().components(game)
        shift = self.offset(game)
        if shift:
            win = p.home / (p.home + p.away * exp(-shift))
            p = Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))
        return quick, adaptive, p


class Verified(VerifyTrial, Current):
    trial = Trial


def diagnostics(records):
    soccer_venue.diagnostics(records)
    for group in sorted({record[0] for record, *_ in records}):
        for reset in (True, False):
            parts = []
            for record, _, shift, *_ in records:
                sample, restart, _, scores, _, changed = record
                if (sample, restart) != (group, reset):
                    continue
                if changed[abs(shift) < 1e-12].any():
                    raise ValueError("Unadjusted pick changed")
                parts.append((abs(shift), scores[:, 1, :3] - scores[:, 0, :3]))
            shifts, delta = (np.concatenate(items) for items in zip(*parts, strict=True))
            print(group, "restart" if reset else "continuous")
            for label, mask in [
                ("absolute log odds shift up to 0.05", (shifts > 1e-12) & (shifts <= 0.05 + 1e-12)),
                ("larger", shifts > 0.05 + 1e-12),
            ]:
                print(label, mask.sum(), "total change", delta[mask].sum(0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    run = partial(soccer_venue.evaluate, models=(Baseline, Verified if args.check else Trial))
    with ProcessPoolExecutor(args.workers) as pool:
        records = list(pool.map(run, draws.jobs(args.development)))
    diagnostics(records)
    results, failures = soccer_mix.summarize(
        (r[0] for r in records), args.development, control="soccer_pace.csv", check_picks=True
    )
    print("Failed comparisons", failures)
    if args.check:
        results.check(__file__)
        if failures:
            parser.exit(1, f"Unexpected soccer decision {failures}\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
