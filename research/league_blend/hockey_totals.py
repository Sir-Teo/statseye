"""Check win odds using goals in the last one and three weeks. See hockey_totals.md."""

import argparse
import csv
from collections import defaultdict
from math import fsum
from pathlib import Path

import numpy as np

from statseye.any_sport import DAY, names
from statseye.league_blend import _clip

from . import hockey_losses, strength
from .paired import Comparison, changed_picks, loss_slopes
from .report import scores
from .sports import VERSIONS

Baseline = VERSIONS["v43"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.scores = defaultdict(list) if sport == "ice-hockey" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.scores is None:
            return
        for g in games:
            c = g.contest
            total = g.total
            if total is not None and not abs(g.margin) <= total <= 1e140:
                total = None
            for team in names(c):
                self.scores[c.season, team].append((c.at, total))

    def goals(self, game, team):
        week = []
        earlier = []
        for when, total in self.scores.get((game.season, team), ()):
            age = game.at - when
            if not 0 < age <= 21 * DAY:
                continue
            if total is None:
                return None
            (week if age <= 7 * DAY else earlier).append(total)
        return 2 * fsum(week) + fsum(earlier) if week else None

    def components(self, game):
        q, a, p = super().components(game)
        if self.scores is None or game.neutral:
            return q, a, p
        home, away = (self.goals(game, t) for t in names(game))
        if home is None or away is None:
            return q, a, p
        return q, a, strength.adjusted(p, _clip(0.002 * (away - home), 0.12))


def check_control(rows):
    with Path(__file__).with_name("hockey_pace.csv").open(newline="") as f:
        expected = [row[:3] + row[6:9] for row in list(csv.reader(f))[1:]]
    if [r[:6] for r in rows[1:] if not r[0].endswith("-swing")] != expected:
        raise ValueError("Unexpected v43 NHL control")


def loss_limit(pair, y):
    """Upper endpoint for strictly improving both losses along a probability mixture."""
    brier, log_loss = loss_slopes(pair, y).mean(0)
    if max(brier, log_loss) >= 0:
        return 0.0
    # The half Brier change is brier * weight + curvature * weight squared.
    curvature = 0.5 * np.square(pair[:, 1] - pair[:, 0]).sum(1).mean()
    high = min(1.0, -brier / curvature)
    observed = pair[np.arange(len(y)), :, y]
    relative = (observed[:, 1] - observed[:, 0]) / observed[:, 0]
    low = 0.0
    # The log loss is convex, so its improving weights form one interval.
    for _ in range(55):
        mid = (low + high) / 2
        if np.log1p(mid * relative).mean() > 0:
            low = mid
        else:
            high = mid
    return high


def crossings(pair, y):
    """Return crossing weights and changes in pick credit on this fixed-draw path."""
    if (pair[:, 0, 1] != pair[:, 1, 1]).any() or (pair[:, :, 1] >= 1 / 3).any():
        raise ValueError("Expected fixed draw chances below one third")
    gaps = pair[:, :, 0] - pair[:, :, 2]
    if (gaps == 0).any():
        raise ValueError("Tied endpoint requires separate attribution")
    flip = np.sign(gaps[:, 0]) != np.sign(gaps[:, 1])
    start, end = gaps[flip].T
    return start / (start - end), np.sign(end) * (1 - y[flip])


def diagnose(scored):
    details = Comparison()
    details.rows[0].append("loss_limit")
    limits = []
    paths = []
    for restart in (True, False):
        for label in ("primary", "transfer"):
            p, y = scored[label, restart]
            values = scores(p, y)
            changed = changed_picks(p)
            limit = loss_limit(p, y)
            limits.append(limit)
            for suffix, mask in [
                ("", np.ones(len(y), bool)),
                (" switched", changed),
                (" held", ~changed),
            ]:
                details.add(label + suffix, restart, values[mask])
                details.rows[-1].append(f"{limit:.10f}" if not suffix else "")
        both = [scored[k, restart] for k in ("primary", "transfer")]
        paths.append(crossings(*(np.concatenate(col) for col in zip(*both, strict=True))))
    summary = path_summary(paths, min(limits))
    print("Common limit", min(limits), "pick changes", summary)
    return details, summary


def path_summary(paths, limit):
    """Count open intervals and interior ties for probability mixtures below limit."""
    if limit <= 0:
        return {}
    cuts = np.unique(np.concatenate([x for x, _ in paths]))
    cuts = cuts[(cuts > 0) & (cuts < limit)]
    # Each crossing changes the credit from the following interval onward.
    # Accumulate simultaneous crossings before sharing credit at the cut.
    changes = np.zeros((len(paths), len(cuts) + 1))
    for row, (x, v) in zip(changes, paths, strict=True):
        inside = x < limit
        np.add.at(row, np.searchsorted(cuts, x[inside]) + 1, v[inside])
    credit = changes.cumsum(axis=1)
    tied = (credit[:, :-1] + credit[:, 1:]) / 2
    passes = (credit >= 0).all(0)
    return dict(
        intervals=len(cuts) + 1,
        passing=int(passes.sum()),
        width=round(float(np.diff(np.r_[0, cuts, limit])[passes].sum()), 9),
        passing_ties=int((tied >= 0).all(0).sum()),
        gains=int((credit > 0).all(0).sum()),
        gains_at_ties=int((tied > 0).all(0).sum()),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--picks", action="store_true", help="print the pick breakdown CSV")
    args = parser.parse_args()
    scored = {}
    results, passed = hockey_losses.run(
        args.workers,
        args.development,
        models=(Baseline, Trial),
        cap=0.12,
        control=check_control,
        scored=scored if args.picks or args.check else None,
    )
    if args.picks or args.check:
        details, summary = diagnose(scored)
        if args.check:
            details.check(Path(__file__).with_name("hockey_totals_picks.csv"))
            if summary != dict(
                intervals=318,
                passing=49,
                width=0.075340640,
                passing_ties=42,
                gains=17,
                gains_at_ties=21,
            ):
                parser.exit(1, "Unexpected probability mixture results\n")
        else:
            results = details
    if args.check:
        results.check(__file__)
        if passed:
            parser.exit(1, "Unexpected hockey result\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
