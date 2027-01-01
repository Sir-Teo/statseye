"""Check tennis first appearances in both Blend and Debut. See tour_debuts.md."""

import argparse
import csv
from math import log
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.entrants import DebutForecasts, experience_group
from statseye.gui.history import _outcome
from statseye.league_blend import _chance

from .opponents import check_control, forecast_dates, grouped_samples, report
from .paired import Comparison, changed_picks
from .report import scores
from .sports import VERSIONS, inputs

Baseline = VERSIONS["v21"][1]


class Trial(Baseline):
    def components(self, game):
        q, a, p = super().components(game)
        h, v = self._match(game).seen
        if (
            self._tour is None
            or not game.neutral
            or p.draw >= 1 / 3
            or experience_group(h, v) != "debut"
        ):
            return q, a, p
        z = log(p.home / p.away)
        target = max(-1, min(1, (h - v) / 10))
        limit = min(0.30, abs(z) / 2)
        shift = max(-limit, min(limit, 0.25 * (target - z)))
        if not shift:
            return q, a, p
        win = _chance(z + shift)
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def forecasts(seasons, cutoff, lag):
    for day, old, new, games in forecast_dates(seasons, cutoff, lag, (Baseline, Trial)):
        prior, candidate = DebutForecasts(old), DebutForecasts(new)
        for g in games:
            c = g.contest
            before, after = old.components(c), new.components(c)
            first, second = before[2], after[2]
            if before[:2] != after[:2] or first.draw != second.draw:
                raise ValueError("Input or draw changed")
            eligible = c.neutral and experience_group(*old._match(c).seen) == "debut"
            left, right = prior(c, before), candidate(c, after)
            if not eligible and (first != second or left != right):
                raise ValueError("Ineligible match changed")
            if (
                eligible
                and max(
                    abs((x - y) - 2 * (u - v))
                    for x, y, u, v in zip(first, second, left, right, strict=True)
                )
                > 1e-12
            ):
                raise ValueError("Debut peer estimate changed")
            yield day, (first, second, left, right), _outcome(g.margin), eligible


def evaluate(job):
    tour, first, last, lag = job
    _, seasons = inputs(tour, first, last)
    days, p, y, eligible = map(np.asarray, zip(*forecasts(seasons, last, lag), strict=True))
    if not np.isfinite(p).all() or (p < 0).any() or (abs(p.sum(2) - 1) > 1e-12).any():
        raise ValueError("Invalid probabilities")
    z = np.log(p[:, :2, 0] / p[:, :2, 2])
    limit = np.minimum(0.30, abs(z[:, 0]) / 2)
    if (abs(z[:, 1] - z[:, 0]) > limit + 1e-12).any() or changed_picks(p).any():
        raise ValueError("Exceeded the shift limit or changed a Blend favorite")
    return days, p, y, eligible


def summarize(results, label, restart, days, p, y, eligible):
    values = scores(p, y)
    passed = []
    for sample, mask, pair in [
        ("all", np.ones_like(eligible), slice(2)),
        ("blend", eligible, slice(2)),
        ("debut", eligible, slice(2, 4)),
    ]:
        score = values[mask, pair]
        ok = results.add(f"{label} {sample}", restart, score)
        passed.append(bool(ok and (score[:, 1, 2] - score[:, 0, 2]).sum() >= 0))
        results.rows[-1].append(str(changed_picks(p[mask, pair]).sum()))
        if label.startswith("both"):
            report(days[mask], score)
            if label == "both" and sample == "all":
                check_control(restart, score, "v21")
    if label.startswith("both"):
        high = eligible & (p[:, 0].max(1) >= 0.8)
        if high.any():
            favorite = p[high, 0] >= 0.8
            confidence = (p[high] * favorite[:, None, :]).sum(2)
            print("Strong favorites", high.sum(), confidence.mean(0), values[high, 0, 2].mean())
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = Comparison()
    results.rows[0].append("changed_picks")
    passed = []
    for first, last, lag, suffix, group, pooled in grouped_samples(
        evaluate, development=args.development, workers=args.workers
    ):
        for tour, data in [*group, ("both", pooled)]:
            ok = summarize(results, tour + suffix, first == last, *data)
            if tour == "both" and lag == 1:
                passed.append(ok)
    if not args.development:
        with Path(__file__).with_name("tour_records.csv").open(newline="") as f:
            rows = csv.reader(f)
            next(rows)
            expected = [[r[0] + " all", *r[1:3], *r[6:9]] for r in rows]
        if expected != [r[:6] for r in results.rows[1::3]]:
            raise ValueError("Unexpected v21 scores")
    print("Required comparisons", passed)
    if args.check:
        results.check(__file__)
        if passed != [[True, True, True], [True, True, False]]:
            parser.exit(1, "Unexpected first appearance decision\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
