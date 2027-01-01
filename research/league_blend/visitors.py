"""Replay the college football adjustment for visitors with few earlier games."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from statseye.adaptive import league_days
from statseye.football_ratings import CollegeRatings
from statseye.gui.history import _outcome
from statseye.league_blend import _clip

from .football import CUTOFF, YEARS, college
from .paired import Comparison, changed_picks
from .records import season_check
from .report import scores
from .sports import VERSIONS


def bonus(game, seen):
    h, a = seen
    if game.neutral or a >= 4 or (a and h - a < 8):
        return 0
    return (4 - a) / 10


class Trial(CollegeRatings):
    def odds(self, game, scale, seen):
        old = super().odds(game, scale, seen)
        return old._replace(schedule=_clip(old.schedule + bonus(game, seen), 2))


def replay(seasons, cutoff, restart):
    rows, meta = [], []
    for year, games in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            old, new = (VERSIONS["v13"][1](sport="college-football") for _ in range(2))
            new._football = Trial()
        days = defaultdict(list)
        for row in games:
            days[row["date"]].append(row)
        for day in league_days(days):
            if year >= cutoff and old.prior >= 2 and old.prior > old.draws:
                for g in day.games:
                    c = g.contest
                    q, a, b = old.components(c)
                    quick, adaptive, p = new.components(c)
                    m = old._match(c)
                    if (q, a, b.draw) != (quick, adaptive, p.draw):
                        raise ValueError("Changed input or draw probability")
                    extra = bonus(c, m.seen)
                    if not extra and b != p:
                        raise ValueError("Changed ineligible fixture")
                    rows.append((b, p))
                    meta.append((year, m.seen[1], extra > 0, _outcome(g.margin)))
            old.learn_day(day.games)
            new.learn_day(day.games)
    p = np.asarray(rows)
    if not len(p) or not np.isfinite(p).all() or (p < 0).any() or (abs(p.sum(2) - 1) > 1e-12).any():
        raise ValueError("Invalid forecasts")
    return np.asarray(meta), p


def evaluate(job):
    restart, development = job
    seasons = college(CUTOFF - 1 if development else max(YEARS))
    return replay(seasons, min(YEARS) if development else CUTOFF, restart)


def check_old(rows):
    with Path(__file__).with_name("venues.csv").open(newline="") as f:
        control = list(csv.reader(f))[1:]
    current = [r[:6] for r in rows[1:] if r[0] == "all" or r[0].isdigit()]
    if current != [r[:6] for r in control]:
        raise ValueError("Unexpected college control")


def report(results, restart, meta, p, *, check=False):
    year, seen, eligible, y = meta.T
    values = scores(p, y)
    changed = changed_picks(p)
    print("Changed picks", int(changed.sum()))
    if check and year[changed].tolist() != ([2026] if restart else []):
        raise ValueError("Unexpected college pick changes")
    passed = results.add("all", restart, values)
    for label in np.unique(year):
        results.add(label, restart, values[year == label])
    for label, mask in [
        ("eligible", eligible == 1),
        ("unseen", (eligible == 1) & (seen == 0)),
        ("few", (eligible == 1) & (seen > 0)),
    ]:
        if mask.any():
            results.add(label, restart, values[mask])
            print(
                label, "home wins", int((y[mask] == 0).sum()), "predicted", *p[mask, :, 0].mean(0)
            )
    wins, interval = season_check(values, year)
    print("Improved", *wins, "intervals", *interval.flat)
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = Comparison()
    jobs = [(r, args.development) for r in (True, False)]
    with ProcessPoolExecutor(2) as pool:
        passed = [
            report(results, r, *v, check=args.check)
            for (r, _), v in zip(jobs, pool.map(evaluate, jobs), strict=True)
        ]
    if not args.development:
        check_old(results.rows)
    print("Both comparisons passed", all(passed))
    if args.check:
        results.check(__file__)
        if all(passed):
            parser.exit(1, "Unexpected college decision\n")


if __name__ == "__main__":
    main()
