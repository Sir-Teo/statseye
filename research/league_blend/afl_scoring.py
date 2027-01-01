"""Compare the visitor's recent home and away scores. See afl_scoring.md."""

import argparse
import csv
from functools import partial
from pathlib import Path

import numpy as np

from statseye.any_sport import names
from statseye.league_blend import _clip

from .afl import summarize
from .paired import Comparison, adjustment_slopes
from .sports import SEASONS, VERSIONS, inputs, paired_models
from .strength import adjusted
from .venue_scores import VenueScores

Baseline = VERSIONS["v43"][1]


class Trial(Baseline):
    def __init__(self, *, sport, latest=None, **options):
        super().__init__(sport=sport, **options)
        enabled = sport == "australian-football" and self._mix.draw_mode == "auto"
        self.points = VenueScores(totals=False) if enabled else None
        self.latest = latest

    def learn_day(self, games):
        super().learn_day(games)
        if self.points is not None:
            self.points.learn_day(games)

    def adjustment(self, game):
        scale = self._adaptive._scale
        if self.points is None or game.neutral or not scale:
            return 0, 0.0
        home, away = names(game)
        if (game.season, home) not in self.points.recent:
            return 0, 0.0
        recent, difference = self.points.difference(game, away)
        return recent, _clip(-0.1 * difference / scale, 0.15)

    def components(self, game):
        q, a, p = super().components(game)
        recent, shift = self.adjustment(game)
        if self.latest is not None:
            self.latest.append(recent)
        return q, a, adjusted(p, shift)


def evaluate(results, seasons, cutoff, restart):
    latest = []
    p, y, years = paired_models(
        "australian-football",
        seasons,
        cutoff,
        restart,
        Baseline,
        partial(Trial, latest=latest),
        check_inputs=True,
    )
    z = np.log(p[:, :, 0] / p[:, :, 2])
    shift = z[:, 1] - z[:, 0]
    if np.max(abs(shift)) > 0.15 + 1e-12:
        raise ValueError("Exceeded the limit on changes in AFL odds")
    groups = {
        "home last": np.array(latest) == 1,
        "away last": np.array(latest) == -1,
        "host boosted": shift > 1e-12,
        "visitor boosted": shift < -1e-12,
    }
    losses, picks = summarize(results, restart, p, y, years, groups=groups)
    slopes = adjustment_slopes(p, y)
    for group, mask in {"all": np.ones(len(y), bool), **groups}.items():
        print("Slopes", group, *slopes[mask].mean(0))
    if cutoff == SEASONS["afl"][1]:
        if not losses or picks >= 0 or min(slopes[groups["away last"], 1:].mean(0)) <= 0:
            raise ValueError("Unexpected AFL loss or pick direction")
    return losses and bool(picks >= 0)


def check_control(rows):
    with Path(__file__).with_name("afl_favorites.csv").open(newline="") as f:
        expected = [r[:6] for r in csv.reader(f) if r[0] == "all" or r[0].isdigit()]
    if expected != [r[:6] for r in rows[1:] if r[0] == "all" or r[0].isdigit()]:
        raise ValueError("Unexpected v43 AFL scores")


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
