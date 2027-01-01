"""Forecast a tennis match shortly after a loss. See tour_losses.md."""

import argparse
import csv
from collections import defaultdict
from datetime import timedelta
from functools import lru_cache
from math import exp
from pathlib import Path

import numpy as np

from research.universal import tour
from statseye.adaptive import Chances
from statseye.any_sport import DAY, names

from .opponents import check_control, report, samples
from .paired import Comparison, VerifyTrial, changed_picks
from .report import scores
from .sports import VERSIONS
from .tour_records import check_previous

Baseline, Current = VERSIONS["v31"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.results = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        for g in games:
            a, b = names(g.contest)
            self.results[a].append((g.contest.at, g.margin))
            self.results[b].append((g.contest.at, -g.margin))

    def recent_loss(self, name, at):
        week = [(at - t, m) for t, m in self.results.get(name, ()) if 0 < at - t <= 7 * DAY]
        return any(age <= 4 * DAY for age, _ in week) and all(m < 0 for _, m in week)

    def components(self, game):
        q, a, p = super().components(game)
        if self._tour is None or not game.neutral or not min(self._match(game).seen):
            return q, a, p
        h, v = (self.recent_loss(name, game.at) for name in names(game))
        if h == v:
            return q, a, p
        win = p.home / (p.home + p.away * exp(0.40 * (h - v)))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


class Verified(VerifyTrial, Current):
    trial = Trial


@lru_cache(maxsize=2)
def source(key):
    """Attach competition codes to the pinned matches only for diagnostics."""
    levels = {}
    for year in (2025, 2026):
        with (tour.ROOT / f"{key}_matches_{year}.csv").open(encoding="utf8") as f:
            for row in csv.DictReader(f):
                levels[row["match_id"]] = row["tourney_level"]
    return levels, tour.read(key)


def competition_labels(key, first, last, lag):
    """Rebuild activity flags independently after forecasting."""
    levels, rows = source(key)
    calendar = defaultdict(list)
    for q, r, _, _, retired in rows:
        if first <= int(q.key.scope.season) <= last and r.outcome:
            day = (q.at + timedelta(minutes=30)).date().toordinal()
            calendar[day].append((tuple(q.data["participants"]), q, r, retired))
    past = defaultdict(list)
    labels = []
    for day, matches in sorted(calendar.items()):
        prior = sum(len(v) for d, v in calendar.items() if day - d >= lag)
        today = []
        for (home, away), q, r, retired in sorted(matches, key=lambda x: x[0]):
            y = 0 if r.outcome == "home" else 2
            if prior >= 2 and int(q.key.scope.season) == last:
                eligible = []
                for name in (home, away):
                    history = [a for a in past[name] if day - a[0] >= lag]
                    week = [a for a in history if day - a[0] <= 7]
                    eligible.append(
                        bool(week and day - week[-1][0] <= 4 and not any(a[1] for a in week))
                    )
                penalized = -1
                late = False
                if (
                    all(any(day - a[0] >= lag for a in past[name]) for name in (home, away))
                    and eligible[0] != eligible[1]
                ):
                    penalized = 0 if eligible[0] else 2
                    name = home if eligible[0] else away
                    late = any(
                        release > q.at for when, _, release in past[name] if lag <= day - when <= 4
                    )
                labels.append((day, y, penalized, levels[q.key.event] == "D", retired, late))
            today.extend([(home, y == 0, r.at), (away, y == 2, r.at)])
        for name, win, release in today:
            past[name].append((day, win, release))
    return np.array(labels)


def audit(group, first, last, lag):
    for key, (days, pair, y) in group:
        labels = competition_labels(key, first, last, lag)
        when, outcome, player, team, retired, late = labels.T
        if not np.array_equal(when, days) or not np.array_equal(outcome, y):
            raise ValueError("Source labels differ from scored tennis matches")
        changed = player >= 0
        delta = pair[:, 1, 0] - pair[:, 0, 0]
        if not np.array_equal(np.sign(delta), np.where(changed, player - 1, 0)):
            raise ValueError("Incorrect tennis return after loss")
        print(key, "late loss records", late.sum(), "retirements", retired[changed].sum())
        values = scores(pair, y)
        for label, flag in (("team", team == 1), ("other", team == 0)):
            mask = changed & flag
            total = values[mask].sum(0)
            print(
                key,
                label,
                mask.sum(),
                "wins",
                (player[mask] == y[mask]).sum(),
                "score deltas (sum)",
                total[1] - total[0],
            )


def summarize(results, label, restart, days, pair, y):
    values = scores(pair, y)
    passed = results.add(label, restart, values)
    z = np.log(pair[:, :, 0] / pair[:, :, 2])
    shift = z[:, 1] - z[:, 0]
    changed = abs(shift) > 1e-12
    if (abs(abs(shift[changed]) - 0.40) > 1e-12).any():
        raise ValueError("Unexpected tennis adjustment")
    net = (values[:, 1, 2] - values[:, 0, 2]).sum()
    index = np.where(shift[changed] < 0, 0, 2)
    wins = (y[changed] == index).sum()
    expected = pair[changed][np.arange(len(index)), :, index].sum(0)
    results.rows[-1].extend(
        [
            str(changed.sum()),
            str(changed_picks(pair).sum()),
            str(wins),
            *(f"{x:.5f}" for x in expected),
        ]
    )
    if label.startswith("both"):
        report(days, values)
        if label == "both":
            check_control(restart, values, "v30")
    return passed and bool(net >= 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = Comparison()
    results.rows[0].extend(
        ["affected", "changed_picks", "wins_after_loss", "base_expected", "trial_expected"]
    )
    passed = []
    for first, last, lag, suffix, group, pooled in samples(
        (Baseline, Verified if args.check else Current),
        development=args.development,
        workers=args.workers,
    ):
        audit(group, first, last, lag)
        for key, data in [*group, ("both", pooled)]:
            ok = summarize(results, key + suffix, first == last, *data)
            if key == "both" and lag == 1:
                passed.append(ok)
    if not args.development:
        check_previous(results, Path(__file__).with_name("tour_field.csv"))
    print("Required comparisons", passed)
    if args.check:
        results.check(__file__)
        if passed != [True, True]:
            parser.exit(1, "Tennis schedule or pick criteria failed\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
