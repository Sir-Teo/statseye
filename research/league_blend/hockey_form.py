"""Test a correction for recent hockey surprises. See hockey_form.md."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import exp, fsum

import numpy as np

from statseye import any_sport
from statseye.adaptive import Chances
from statseye.league_blend import _clip

from .hockey import BLOCKS, DEV
from .paired import Comparison, adjustment_slopes, changed_picks
from .report import scores
from .sports import VERSIONS, inputs, paired_models
from .surprises import form_labels
from .workload import summarize

Baseline = VERSIONS["v31"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.errors = {} if sport == "ice-hockey" else None

    def learn_day(self, games):
        today = defaultdict(list)
        if self.errors is not None and self.prior >= 2 and self.prior > self.draws:
            for result in games:
                c = result.contest
                _, _, p = super().components(c)
                error = _clip(2 * result.margin / self._match(c).scale, 1) - (p.home - p.away)
                h, a = any_sport.names(c)
                today[c.season, h].append(error)
                today[c.season, a].append(-error)
        super().learn_day(games)
        for key, values in today.items():
            self.errors[key] = 0.85 ** len(values) * self.errors.get(key, 0.0) + fsum(values)

    def components(self, game):
        q, a, p = super().components(game)
        if self.errors is None:
            return q, a, p
        home, away = (self.errors.get((game.season, name)) for name in any_sport.names(game))
        if home is None or away is None or home == away:
            return q, a, p
        shift = _clip(0.01 * (away - home), 0.20)
        win = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def evaluate(job):
    key, (start, cutoff, end), restart = job
    sport, seasons = inputs("nhl", cutoff if restart else start, end)
    p, y, years = paired_models(sport, seasons, cutoff, restart, Baseline, Trial, check_inputs=True)
    shift = np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1)
    if (abs(shift) > 0.20 + 1e-12).any():
        raise ValueError("Hockey correction exceeds limit")
    swing = form_labels(seasons, cutoff, restart)
    return (
        scores(p, y),
        years,
        changed_picks(p),
        p[:, 0, 0] != p[:, 1, 0],
        adjustment_slopes(p, y),
        swing,
    )


def compare(results, key, restart, data):
    values, years, changed, affected, slopes, swing = data
    passed = summarize(results, key, restart, values, years, changed, affected)
    results.rows[-1].extend(f"{x:.10f}" for x in slopes.mean(0))
    print("After swings", swing.sum(), np.diff(values[swing].sum(0), axis=0))
    return passed, (values[:, 1, 2] - values[:, 0, 2]).sum()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    periods = DEV if args.development else BLOCKS
    jobs = [(k, block, r) for k, block in periods.items() for r in (True, False)]
    results = Comparison()
    results.rows[0].extend(["changed_picks", "affected", "brier_slope", "log_slope", "logit_slope"])
    transfer = defaultdict(list)
    main_picks = {}
    decisions = []
    with ProcessPoolExecutor(args.workers) as pool:
        for (key, _, restart), data in zip(jobs, pool.map(evaluate, jobs), strict=True):
            passed, picks = compare(results, key, restart, data)
            if args.development or key == "primary":
                decisions.append(passed)
                main_picks[restart] = picks
            if key in ("seventies", "later"):
                transfer[restart].append(data)
    for restart, blocks in transfer.items():
        data = map(np.concatenate, zip(*blocks, strict=True))
        passed, picks = compare(results, "transfer", restart, data)
        decisions.extend([passed, bool(main_picks[restart] + picks >= 0)])
    print("Required comparisons", decisions)
    if args.check:
        results.check(__file__)
        if decisions != [True, True, False, False, True, True]:
            parser.exit(1, "Unexpected hockey form result\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
