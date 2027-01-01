"""Compare recent fixture counts in Australian football. See afl_month.md."""

import argparse
import csv
from collections import defaultdict
from functools import partial
from math import exp
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import DAY, names

from .afl import summarize
from .paired import Comparison, VerifyTrial
from .report import scores
from .sports import SEASONS, VERSIONS, inputs, paired_models

Baseline, Current = VERSIONS["v29"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        enabled = sport == "australian-football" and self._mix.draw_mode == "auto"
        self.fixtures = defaultdict(list) if enabled else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.fixtures is not None:
            for g in games:
                for team in names(g.contest):
                    self.fixtures[g.contest.season, team].append(g.contest.at)

    def count(self, team, game):
        dates = self.fixtures.get((game.season, team), ())
        gaps = [(game.at - at) / DAY for at in dates if at < game.at]
        if not gaps or min(gaps) > 11:
            return None
        return sum(gap <= window for gap in gaps for window in range(28, 32)) / 4

    def components(self, game):
        q, a, p = super().components(game)
        if self.fixtures is None:
            return q, a, p
        home, away = (self.count(team, game) for team in names(game))
        shift = 0 if None in (home, away) else 0.15 * max(-1, min(1, away - home))
        if not shift:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


class Verified(VerifyTrial, Current):
    trial = Trial

    def __init__(self, *, counts=None, **options):
        super().__init__(**options)
        self.league_counts = counts

    def components(self, game):
        forecasts = super().components(game)
        if self.league_counts is not None:
            self.league_counts.append(self.prior)
        return forecasts


def evaluate(results, seasons, cutoff, restart):
    counts = []
    p, y, years = paired_models(
        "australian-football",
        seasons,
        cutoff,
        restart,
        Baseline,
        partial(Verified, counts=counts),
        check_inputs=True,
    )
    z = np.log(p[:, :, 0] / p[:, :, 2])
    size = abs(z[:, 1] - z[:, 0])
    if (size > 0.15 + 1e-12).any():
        raise ValueError("Unexpected change in AFL odds")
    full = size >= 0.15 - 1e-12
    groups = {"full": full, "partial": (size > 1e-12) & ~full}
    if restart:
        prior = np.asarray(counts)
        if prior.shape != years.shape or (prior < 2).any():
            raise ValueError("Missing earlier league counts")
        groups["2-19"] = prior < 20
        groups["20-99"] = (prior >= 20) & (prior < 100)
        groups["100+"] = prior >= 100
        touched = years[groups["2-19"] & (size > 1e-12)]
        print("Opening forecasts changed by year", np.unique(touched, return_counts=True))
    losses, picks = summarize(results, restart, p, y, years, groups=groups)
    # Sensitivity to the mix of scored games. Earlier seasons stay in training.
    values = scores(p, y)
    delta = values[:, 1] - values[:, 0]
    for year in np.unique(years):
        rest = delta[years != year]
        print(
            "Excluding",
            year,
            "mean loss changes",
            *rest[:, :2].mean(0),
            "net picks",
            rest[:, 2].sum(),
        )
    return losses and bool(picks >= 0)


def check_control(rows):
    with Path(__file__).with_name("afl_draw_odds.csv").open(newline="") as f:
        reader = csv.reader(f)
        next(reader)
        expected = [r[:3] + r[6:9] for r in reader if r[0] not in ("before", "after")]
    if expected != [r[:6] for r in rows[1:] if r[0] == "all" or r[0].isdigit()]:
        raise ValueError("Unexpected v28 AFL scores")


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
        if not all(passed):
            parser.exit(1, "AFL scores no longer pass both histories\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
