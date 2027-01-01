"""Compare Australian football margins with narrow wins. See afl_margins.md."""

import argparse
import csv
from itertools import groupby
from math import fsum, log
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import names
from statseye.league_blend import _chance, _clip

from .afl import check_control, evaluate
from .error_parts import measures, observations
from .paired import Comparison
from .records import season_check
from .sports import SEASONS, VERSIONS, inputs

Baseline = VERSIONS["v21"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.afl = sport == "australian-football"

    def record(self, name, scale):
        """Scan the completed results without using the forecast date."""
        history = self._quick.games if self._quick is not None else self._warmup
        total = 0.0
        count = 0
        for _, games in groupby(reversed(history), key=lambda g: g.contest.at):
            values = []
            for g in games:
                home, away = names(g.contest)
                if name not in (home, away):
                    continue
                venue = 0 if g.contest.neutral else 0.15
                m = _clip(g.margin / scale, 2.5) - venue
                values.append((1 if name == home else -1) * (m - _clip(m / 0.10, 1)))
            if values:
                take = min(15 - count, len(values))
                total += fsum(values) * take / len(values)
                count += take
                if count == 15:
                    break
        return total / (count + 5)

    def components(self, game):
        quick, adaptive, p = super().components(game)
        m = self._match(game)
        if not self.afl or not m.scale or not min(m.seen) or p.draw >= 1 / 3:
            return quick, adaptive, p
        h, a = (self.record(t, m.scale) for t in names(game))
        z = log(p.home / p.away)
        shift = 0.15 * _clip(h - a, 1) * min(1, abs(z) / 0.30)
        if not shift:
            return quick, adaptive, p
        win = _chance(z + shift)
        return quick, adaptive, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def diagnose(seasons, cutoff, restart, development):
    """Separate the control comparison by stage without changing the trial."""
    years, prior, p, y = map(
        np.asarray,
        zip(*observations("australian-football", seasons, cutoff, restart), strict=True),
    )
    values = measures(p, y)
    label = "restart" if restart else "continuous"
    if not development:
        with Path(__file__).with_name("error_parts.csv").open(newline="") as f:
            expected = [r for r in csv.reader(f) if r[:2] == [label, "australian-football"]]
        for row, scores in zip(expected, values.transpose(1, 0, 2), strict=True):
            actual = [
                str(len(scores)),
                *(f"{v:.10f}" for v in scores[:, :5].mean(0)),
                str(int(scores[:, 5].sum())),
            ]
            if actual != row[3:]:
                raise ValueError("AFL input or Blend score changed")
    print(label, "Blend minus Adaptive, by number of league games earlier this season")
    print("stage games half_brier log_loss net_picks draw_term win_gap_term zero_draw_change")
    for stage, mask in [
        ("all", prior >= 0),
        ("0-19", prior < 20),
        ("20-99", (prior >= 20) & (prior < 100)),
        ("100+", prior >= 100),
    ]:
        change = values[mask, 2] - values[mask, 1]
        avg = change.mean(0)
        print(
            stage,
            len(change),
            avg[0],
            avg[1],
            change[:, 2].sum(),
            avg[3],
            avg[4],
            change[:, 5].sum(),
        )
    for stage, mask in [
        ("overall", prior >= 0),
        ("opening with past seasons", (prior < 20) & (years > min(seasons))),
    ]:
        if restart and stage != "overall":
            continue
        wins, bounds = season_check(values[mask, 1:, :3], years[mask])
        advantage = values[mask, 2, :3] - values[mask, 1, :3]
        print(stage, len(advantage), "mean differences", *advantage.mean(0))
        print("Seasons favoring Blend", *wins, "intervals", *bounds.flat)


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
    passed = [
        evaluate(results, seasons, cutoff, r, models=(Baseline, Trial), preserve=True)
        for r in (True, False)
    ]
    if not args.development:
        check_control(results.rows)
    for restart in (True, False):
        diagnose(seasons, cutoff, restart, args.development)
    print("Passed", passed)
    if args.check:
        results.check(__file__)
        if passed != [True, False]:
            parser.exit(1, "Unexpected AFL margin decision\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
