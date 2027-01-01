"""Pair handball forecasts before and after adding short and longer win records."""

import argparse
import csv
from collections import defaultdict
from math import exp, fsum
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances, league_days
from statseye.any_sport import names
from statseye.gui.history import _outcome
from statseye.league_blend import _clip, _Records

from .paired import Comparison, changed_picks
from .records import season_check
from .report import scores
from .sports import SEASONS, VERSIONS, inputs


class Records(_Records):
    def _rate(self, name):
        games = list(self.teams[name])
        return fsum(fsum(games[-n:]) / (min(n, len(games)) + 4) for n in (5, 30))


def replay(seasons, cutoff, restart):
    rows, years, outcomes = [], [], []
    for year, fixtures in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            old = VERSIONS["v13"][1](sport="handball", promotion=True)
            records = Records()
        days = defaultdict(list)
        for row in fixtures:
            days[row["date"]].append(row)
        for day in league_days(days):
            if year >= cutoff and old.prior >= 2 and old.prior > old.draws:
                for g in day.games:
                    c = g.contest
                    p = old.forecast(c)
                    diff = records.difference(*names(c))
                    shift = _clip(0.2 * (diff or 0), 0.30)
                    win = p.home / (p.home + p.away * exp(-shift))
                    new = (
                        Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))
                        if shift
                        else p
                    )
                    years.append(year)
                    rows.append((p, new))
                    outcomes.append(_outcome(g.margin))
            old.learn_day(day.games)
            records.learn_day(day.games)
    p = np.asarray(rows)
    if not len(p) or not np.isfinite(p).all() or (p < 0).any() or (abs(p.sum(2) - 1) > 1e-12).any():
        raise ValueError("Invalid probabilities")
    return np.asarray(years), p, np.asarray(outcomes)


def compare(results, seasons, cutoff, restart, development, *, check=False):
    years, p, y = replay(seasons, cutoff, restart)
    values = scores(p, y)
    if not development:
        label = "restart" if restart else "continuous"
        with Path(__file__).with_name("v9.csv").open(newline="") as f:
            row = next(
                r for r in csv.DictReader(f) if r["history"] == label and r["sport"] == "handball"
            )
        metrics = [row[k] for k in ("half_brier", "log_loss", "correct")]
        if len(p) != int(row["games"]) or [f"{v:.7f}" for v in values[:, 0].mean(0)] != metrics:
            raise ValueError("Unexpected handball control")
    passed = results.add("all", restart, values)
    mask = np.any(abs(p[:, 0] - p[:, 1]) > 1e-12, axis=1)
    results.add("affected", restart, values[mask])
    for year in np.unique(years):
        results.add(year, restart, values[years == year])
    wins, interval = season_check(values, years)
    changed = changed_picks(p).sum()
    if check and changed != (23 if restart else 10):
        raise ValueError("Unexpected handball pick changes")
    print("Changed picks", changed, "improved", *wins, "intervals", *interval.flat)
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    first, cutoff, last = SEASONS["hbl"]
    if args.development:
        cutoff, last = first, cutoff - 1
    _, seasons = inputs("hbl", first, last)
    results = Comparison()
    passed = [
        compare(results, seasons, cutoff, r, args.development, check=args.check)
        for r in (True, False)
    ]
    print("Passed", all(passed))
    if args.check:
        results.check(__file__)
        if passed != [False, False]:
            parser.exit(1, "Unexpected handball decision\n")


if __name__ == "__main__":
    main()
