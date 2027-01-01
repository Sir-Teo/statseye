"""Soccer draws and the final winner odds. See draw_odds.md."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from statseye.adaptive import Chances

from . import draw_edge, draws
from .paired import VerifyTrial
from .sports import VERSIONS

Baseline, Current = VERSIONS["v22"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.soccer = sport == "soccer"

    def components(self, game):
        q, a, p = super().components(game)
        if (
            not self.soccer
            or self._mix.draw_mode == "never"
            or not self.draws
            or game.neutral
            or p.draw >= 1 / 3
            or not min(self._match(game).seen)
        ):
            return q, a, p
        home = p.home / (p.home + p.away)
        gap = abs(2 * home - 1)
        target = 0.30 * (1 - gap**2)
        delta = 0.15 * min(1, gap / 0.20) * (target - p.draw)
        draw = p.draw + min(0.025, max(-0.025, delta))
        if draw == p.draw:
            return q, a, p
        scale = (1 - draw) / (1 - p.draw)
        return q, a, Chances(p.home * scale, draw, p.away * scale)


class Verified(VerifyTrial, Current):
    trial = Trial


def compare(job, *, verify=False):
    record = draw_edge.compare(job, models=(Baseline, Verified if verify else Current))
    if record[-1].any():
        raise ValueError("Soccer draw adjustment changed a favorite")
    return record


def summarize(records, development):
    rows, issues = draw_edge.summarize(records, development, control="draw_edge.csv")
    if not development:
        with Path(__file__).with_name("draw_edge.csv").open(newline="") as f:
            control = list(csv.reader(f))[1:]
        for old, new in zip(control, rows[1:], strict=True):
            if old[:4] + old[8:12] != new[:8]:
                raise ValueError(f"Unexpected baseline for {new[:3]}")
    return rows, issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--development", action="store_true")
    modes.add_argument("--check", action="store_true")
    args = parser.parse_args()
    run = partial(compare, verify=args.check)
    with ProcessPoolExecutor(args.workers) as pool:
        rows, issues = summarize(pool.map(run, draws.jobs(args.development)), args.development)
    print("Failed comparisons", issues)
    if args.check:
        if issues:
            parser.exit(1, f"Soccer draw losses did not improve in {issues}\n")
        with Path(__file__).with_suffix(".csv").open(newline="") as f:
            if rows != list(csv.reader(f)):
                parser.exit(1, "Soccer draw comparison changed\n")
    else:
        for result in rows:
            print(",".join(result))


if __name__ == "__main__":
    main()
