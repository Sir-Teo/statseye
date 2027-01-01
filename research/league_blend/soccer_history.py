"""Test separate league and team weights on soccer win odds. See soccer_history.md."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import exp, log

from statseye.adaptive import Chances
from statseye.league_blend import _clip, _logit, _win

from . import draws, soccer_mix
from .paired import VerifyTrial
from .sports import VERSIONS

Baseline, Current = VERSIONS["v23"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.soccer = sport == "soccer"

    def components(self, game):
        q, a, p = super().components(game)
        if not self.soccer:
            return q, a, p
        m = self._match(game)
        n = min(m.seen)
        if not n or m.margin_logit is None:
            return q, a, p
        quick, adaptive = _logit(_win(q)), _logit(_win(a))
        early = (3 * adaptive + n * m.margin_logit) / (3 + n)
        target = (400 * early + m.prior * (quick + adaptive) / 2) / (400 + m.prior)
        shift = _clip(0.15 * (target - log(p.home / p.away)), 0.25)
        win = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


class Verified(VerifyTrial, Current):
    trial = Trial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    run = partial(soccer_mix.evaluate, models=(Baseline, Verified if args.check else Current))
    with ProcessPoolExecutor(args.workers) as pool:
        results, failures = soccer_mix.summarize(
            pool.map(run, draws.jobs(args.development)),
            args.development,
            control="draw_odds.csv",
            check_picks=True,
        )
    print("Failed comparisons", failures)
    if args.check:
        if failures:
            parser.exit(1, f"Soccer comparison failed in {failures}\n")
        results.check(__file__)
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
