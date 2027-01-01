"""Test whether recent favorites stay stronger in Australian football."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path

import numpy as np

from statseye.any_sport import names

from .afl import summarize
from .paired import Comparison, adjustment_slopes
from .report import scores
from .sports import SEASONS, VERSIONS, inputs, paired_models
from .standings_picks import summarize as describe_picks
from .strength import adjusted

Baseline = VERSIONS["v39"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        enabled = sport == "australian-football" and self._mix.draw_mode == "auto"
        self.favorites = defaultdict(list) if enabled else None

    def learn_day(self, games):
        if self.favorites is None:
            return super().learn_day(games)
        batch = defaultdict(list)
        for g in games:
            game = g.contest
            h, v = names(game)
            edge = 0.0
            if self.prior >= 2 and self.prior > self.draws:
                p = super().components(game)[2]
                edge = 0.5 * ((p.home > p.away) - (p.home < p.away))
            batch[game.season, h].append(edge)
            batch[game.season, v].append(-edge)
        super().learn_day(games)
        for key, values in batch.items():
            self.favorites[key].append((len(values), sum(values)))

    def total(self, season, team):
        dates = self.favorites.get((season, team))
        if not dates:
            return None
        left = 3
        total = 0.0
        for count, edge in reversed(dates):
            total += edge * min(left, count) / count
            left -= count
            if left <= 0:
                break
        return total

    def components(self, game):
        q, a, p = super().components(game)
        if self.favorites is None:
            return q, a, p
        h, v = (self.total(game.season, team) for team in names(game))
        if h is None or v is None or h == v:
            return q, a, p
        return q, a, adjusted(p, 0.025 * (h - v))


def evaluate(results, seasons, cutoff, restart):
    p, y, years = paired_models(
        "australian-football", seasons, cutoff, restart, Baseline, Trial, check_inputs=True
    )
    z = np.log(p[:, :, 0] / p[:, :, 2])
    shift = z[:, 1] - z[:, 0]
    if np.max(abs(shift)) > 0.075 + 1e-12:
        raise ValueError("Exceeded the limit on changes in AFL odds")
    changed = abs(shift) > 1e-12
    groups = {
        "supports": changed & (z[:, 0] * shift > 0),
        "opposes": changed & (z[:, 0] * shift < 0),
    }
    losses, picks = summarize(results, restart, p, y, years, groups=groups)
    print("Changed favorites", *describe_picks(p, scores(p, y)))
    slopes = adjustment_slopes(p, y).mean(0)
    print("Slopes", *slopes)
    if cutoff == SEASONS["afl"][1] and not np.all(slopes * (1 if restart else -1) > 0):
        raise ValueError("Changed direction of AFL loss slopes")
    return losses and bool(picks >= 0)


def check_control(rows):
    with Path(__file__).with_name("afl_month.csv").open(newline="") as f:
        expected = [r[:3] + r[6:9] for r in csv.reader(f) if r[0] == "all" or r[0].isdigit()]
    if expected != [r[:6] for r in rows[1:] if r[0] == "all" or r[0].isdigit()]:
        raise ValueError("Unexpected v39 AFL scores")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    first, cutoff, last = SEASONS["afl"]
    if args.development:
        cutoff, last = first, cutoff - 1
    _, seasons = inputs("afl", first, last)
    results = Comparison()
    results.rows[0].extend(["changed_picks", "affected"])
    passed = [evaluate(results, seasons, cutoff, r) for r in (True, False)]
    if not args.development:
        check_control(results.rows)
    print("Passed", passed)
    if args.check:
        results.check(__file__)
        if passed != [False, False]:
            parser.exit(1, "Unexpected AFL decision\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
