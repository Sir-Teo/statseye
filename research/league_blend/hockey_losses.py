"""Check whether large hockey defeats predict weaker results. See hockey_losses.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import exp
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import names

from .hockey import BLOCKS, DEV
from .paired import Comparison, VerifyTrial, adjustment_slopes, changed_picks
from .records import season_check
from .report import scores
from .sports import VERSIONS, inputs, paired_models
from .surprises import form_labels

Baseline, Current = VERSIONS["v37"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.margins = defaultdict(list) if sport == "ice-hockey" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.margins is None:
            return
        for result in games:
            c = result.contest
            h, a = names(c)
            self.margins[c.season, h].append(result.margin)
            self.margins[c.season, a].append(-result.margin)

    def shift(self, game):
        scale = self._adaptive._scale
        if self.margins is None or not scale:
            return 0.0
        h, a = (self.margins.get((game.season, name)) for name in names(game))
        if not h or not a:
            return 0.0

        def rate(past):
            return sum(m < -1.5 * scale for m in past) / (10 + len(past))

        return 0.20 * (rate(a) - rate(h))

    def components(self, game):
        q, a, p = super().components(game)
        shift = self.shift(game)
        if not shift:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


class Verified(VerifyTrial, Current):
    trial = Trial


def evaluate(job, *, models=(Baseline, Verified), cap=0.20):
    (start, cutoff, end), restart = job
    sport, seasons = inputs("nhl", cutoff if restart else start, end)
    p, y, years = paired_models(sport, seasons, cutoff, restart, *models, check_inputs=True)
    shift = np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1)
    if (abs(shift) > cap + 1e-12).any():
        raise ValueError("Hockey shift exceeded limit")
    return p, y, years, form_labels(seasons, cutoff, restart)


def report(results, label, restart, data):
    p, y, years, swing = data
    values = scores(p, y)
    changed = changed_picks(p)
    affected = abs(p[:, 0, 0] - p[:, 1, 0]) > 1e-12
    slopes = adjustment_slopes(p, y)
    for suffix, mask in (("", np.ones(len(y), bool)), ("-swing", swing)):
        block = values[mask]
        passed = results.add(label + suffix, restart, block)
        if not suffix:
            decision = passed, (block[:, 1, 2] - block[:, 0, 2]).sum()
        improved, bounds = season_check(block, years[mask])
        results.rows[-1].extend(
            [
                str(changed[mask].sum()),
                str(affected[mask].sum()),
                *(f"{v:.10f}" for v in slopes[mask].mean(0)),
                *(str(v) for v in improved),
                *(f"{v:.9f}" for v in bounds.T.flat),
            ]
        )
    return decision


def check_control(rows):
    with Path(__file__).with_name("hockey_form.csv").open(newline="") as f:
        expected = [row[:6] for row in list(csv.reader(f))[1:]]
    if [r[:6] for r in rows[1:] if not r[0].endswith("-swing")] != expected:
        raise ValueError("NHL control coverage or scores changed")


def run(
    workers,
    development,
    *,
    models=(Baseline, Verified),
    cap=0.20,
    control=check_control,
    scored=None,
    annual=None,
):
    periods = DEV if development else BLOCKS
    jobs = [(k, block, r) for k, block in periods.items() for r in (True, False)]
    results = Comparison()
    results.rows[0].extend(
        [
            "changed_picks",
            "affected",
            "brier_slope",
            "log_slope",
            "logit_slope",
            "lower_brier_seasons",
            "lower_log_seasons",
            "brier_low95",
            "brier_high95",
            "log_low95",
            "log_high95",
            "correct_low95",
            "correct_high95",
        ]
    )
    transfer = defaultdict(list)
    picks = defaultdict(float)
    decisions = []
    with ProcessPoolExecutor(workers) as pool:
        for (key, _, restart), data in zip(
            jobs,
            pool.map(partial(evaluate, models=models, cap=cap), [j[1:] for j in jobs]),
            strict=True,
        ):
            passed, delta = report(results, key, restart, data)
            if scored is not None:
                scored[key, restart] = data[:2]
            if annual is not None:
                p, y, years, _ = data
                values = scores(p, y)
                for year in np.unique(years):
                    annual.add(year, restart, values[years == year])
            if development or key == "primary":
                decisions.append(passed)
                picks[restart] += delta
            if key in ("seventies", "later"):
                transfer[restart].append(data)
    for restart, blocks in transfer.items():
        data = tuple(np.concatenate(v) for v in zip(*blocks, strict=True))
        passed, delta = report(results, "transfer", restart, data)
        if scored is not None:
            scored["transfer", restart] = data[:2]
        decisions.append(passed)
        picks[restart] += delta
    if not development:
        control(results.rows)
    print("Probability checks", decisions, "net picks", dict(picks))
    return results, all(decisions) and min(picks.values()) >= 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results, passed = run(args.workers, args.development)
    if args.check:
        results.check(__file__)
        if not passed:
            parser.exit(1, "Unexpected hockey result\n")
    else:
        for row in results.rows:
            print(",".join(row))
