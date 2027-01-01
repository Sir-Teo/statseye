"""Check second through fifth appearances after a season away. See soccer_entry.md."""

import argparse
import csv
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import exp
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import names

from . import draws
from .paired import Comparison, adjustment_slopes, changed_picks
from .report import scores
from .sports import VERSIONS, paired_models

Baseline = VERSIONS["v31"][1]


class Trial(Baseline):
    def __init__(self, *, sport, promotion=False, labels=None, **options):
        super().__init__(sport=sport, promotion=promotion, **options)
        self.enabled = sport == "soccer" and promotion
        self.seasons = []
        self.played = Counter()
        self.labels = labels

    def learn_day(self, games):
        super().learn_day(games)
        for g in games:
            c = g.contest
            if not self.seasons or c.season != self.seasons[-1]:
                self.seasons.append(c.season)
            for team in names(c):
                self.played[c.season, team] += 1

    def entry(self, game):
        if not self.enabled or len(self.seasons) < 2 or game.season != self.seasons[-1]:
            return 0
        h, a = names(game)
        last = self.seasons[-2]
        if not min(self.played[game.season, h], self.played[game.season, a]):
            return 0
        direction = int(bool(self.played[last, a])) - int(bool(self.played[last, h]))
        team = h if direction == 1 else a
        if not direction or self.played[game.season, team] > 4:
            return 0
        return direction

    def components(self, game):
        q, a, p = super().components(game)
        side = self.entry(game)
        if self.labels is not None:
            # Reporting only. The trial uses the same shift for both groups.
            home, away = names(game)
            t = home if side == 1 else away
            returning = self.counts[t] > self.played[game.season, t]
            self.labels.append((side, returning))
        if not side:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-0.20 * side))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def evaluate(job):
    group, key, seasons, cutoff, restart = job
    labels = []
    p, y, _ = paired_models(
        "soccer",
        seasons,
        cutoff,
        restart,
        Baseline,
        partial(Trial, labels=labels),
        check_inputs=True,
    )
    side, returning = np.asarray(labels).T
    shift = np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1).ravel()
    if not np.allclose(shift, 0.20 * side, rtol=0, atol=1e-12):
        raise ValueError("Unexpected change to soccer odds")
    if (restart and side.any()) or (p[side == 0, 0] != p[side == 0, 1]).any():
        raise ValueError("Unexpected change outside entry games")
    expected = p[np.arange(len(y)), :, 1 - side]
    actual = y == 1 - side
    error = (p[:, :, 1] - (y == 1)[:, None]) ** 2
    return (
        group,
        restart,
        key,
        (
            np.dstack((scores(p, y), error)),
            side != 0,
            returning.astype(bool),
            changed_picks(p),
            expected,
            actual,
            adjustment_slopes(p, y),
        ),
    )


def summarize(records, development):
    groups = defaultdict(dict)
    for group, restart, key, data in records:
        if key in groups[group, restart]:
            raise ValueError("Duplicate soccer division")
        groups[group, restart][key] = data
    if not development:
        coverage = {k: (len(v), sum(len(t[0]) for t in v.values())) for k, v in groups.items()}
        if coverage != draws.EXPECTED:
            raise ValueError("Unexpected soccer coverage")
    results = Comparison()
    results.rows[0][:1] = ["group", "division"]
    results.rows[0].extend(
        ["affected", "changed_picks", "base_expected_wins", "trial_expected_wins", "wins"]
    )
    failures = []

    def add(group, key, restart, data):
        values, affected, returning, changed, expected, actual, slopes = data
        ok = results.add(key, restart, values[:, :, :3])
        row = results.rows[-1]
        row.insert(0, group)
        row.extend(
            [
                str(affected.sum()),
                str(changed.sum()),
                *(f"{v:.6f}" for v in expected[affected].sum(0)),
                str(actual[affected].sum()),
            ]
        )
        if key == "all" and not restart:
            print(
                group,
                "affected games",
                affected.sum(),
                "expected and actual",
                *row[-3:],
                "mean slopes",
                *slopes.mean(0),
            )
            for label, mask in (
                ("first season", affected & ~returning),
                ("returning", affected & returning),
            ):
                print(
                    group,
                    label,
                    mask.sum(),
                    "expected and actual",
                    *expected[mask].sum(0),
                    actual[mask].sum(),
                    "total changes",
                    *(values[mask, 1, :3] - values[mask, 0, :3]).sum(0),
                )
            if not ok:
                failures.append(group)

    for restart in (True, False):
        picks = 0
        for (group, reset), leagues in groups.items():
            if reset != restart:
                continue
            for key, data in sorted(leagues.items()):
                add(group, key, restart, data)
            data = tuple(np.concatenate(v) for v in zip(*leagues.values(), strict=True))
            add(group, "all", restart, data)
            values = data[0]
            picks += (values[:, 1, 2] - values[:, 0, 2]).sum()
            if not restart:
                draws.report({k: t[0] for k, t in leagues.items()})
        if picks < 0:
            failures.append("picks")
    if not development:
        with Path(__file__).with_name("soccer_history.csv").open(newline="") as f:
            controls = [r[:4] + r[7:10] for r in csv.reader(f) if r[0] in ("primary", "transfer")]
        if controls != [r[:7] for r in results.rows[1:]]:
            raise ValueError("Coverage or v31 control changed")
    return results, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        results, failures = summarize(
            pool.map(evaluate, draws.jobs(args.development)), args.development
        )
    print("Failed comparisons", failures)
    if args.check:
        results.check(__file__)
        if failures != ["primary", "transfer", "picks"]:
            parser.exit(1, "Unexpected soccer entry decision\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
