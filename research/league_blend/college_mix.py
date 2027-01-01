"""College confidence and longer histories. See college_mix.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import exp, log
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances, league_days
from statseye.gui.history import _outcome
from statseye.league_blend import _clip, _logit, _win

from .football import CUTOFF, YEARS, college
from .paired import Comparison, changed_picks
from .records import season_check
from .report import scores
from .sports import VERSIONS


def changes(p, quick, earlier, smaller):
    """Use the control alone to compute each part and verify the combined rule."""
    z = log(p.home / p.away)
    s = 400 / (400 + earlier)
    confidence = 0.15 * s * z
    mixture = 0.40 * (1 - s) * smaller / (smaller + 6) * (_logit(_win(quick)) - z)

    def shifted(amount):
        if not amount:
            return p
        win = 1 / (1 + exp(-z - _clip(amount, 0.40)))
        return Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))

    return shifted(confidence), shifted(mixture), shifted(confidence + mixture)


def replay(seasons, cutoff, restart):
    pairs, years, outcomes, expected = [], [], [], []
    for year in sorted(seasons):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            old, new = (cls(sport="college-football") for cls in VERSIONS["v18"])
        earlier = old.prior
        days = defaultdict(list)
        for row in seasons[year]:
            days[row["date"]].append(row)
        for day in league_days(days):
            if year >= cutoff and old.prior >= 2 and old.prior > old.draws:
                for g in day.games:
                    c = g.contest
                    q, a, b = old.components(c)
                    quick, adaptive, p = new.components(c)
                    if (q, a, b.draw) != (quick, adaptive, p.draw):
                        raise ValueError("College controls or draw chances changed")
                    confidence, mixture, both = changes(b, q, earlier, min(old._match(c).seen))
                    pairs.append((b, p, confidence, mixture, q, a))
                    expected.append(both)
                    years.append(year)
                    outcomes.append(_outcome(g.margin))
            old.learn_day(day.games)
            new.learn_day(day.games)
    probs = np.array(pairs)
    if not (
        len(probs)
        and np.isfinite(probs).all()
        and probs.min() >= 0
        and probs.max() <= 1
        and np.max(abs(probs.sum(2) - 1)) < 1e-12
        and np.max(abs(probs[:, 1] - expected)) < 1e-12
    ):
        raise ValueError("Invalid or inconsistent college forecast")
    return scores(probs, np.array(outcomes)), np.array(years), changed_picks(probs)


def evaluate(job):
    restart, development = job
    seasons = college(CUTOFF - 1 if development else max(YEARS))
    return replay(seasons, min(YEARS) if development else CUTOFF, restart)


def check_control(rows):
    with Path(__file__).with_name("coverage.csv").open(newline="") as f:
        previous = [r[:3] + r[6:9] for r in list(csv.reader(f))[1:]]
    if [r[:6] for r in rows[1:] if r[0] == "all" or r[0].isdigit()] != previous:
        raise ValueError("Unexpected v17 control or coverage")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    jobs = [(restart, args.development) for restart in (True, False)]
    results = Comparison()
    results.rows[0].append("changed_picks")
    decisions = []
    with ProcessPoolExecutor(2) as pool:
        for (restart, _), data in zip(jobs, pool.map(evaluate, jobs), strict=True):
            values, years, changed = data
            for label in ["all", *np.unique(years)]:
                mask = np.ones(len(years), bool) if label == "all" else years == label
                passed = results.add(label, restart, values[mask, :2])
                results.rows[-1].append(str(changed[mask].sum()))
                if label == "all":
                    decisions.append(passed)
            for i, name in enumerate(("confidence", "mixture", "Quick", "Adaptive"), 2):
                results.add(name, restart, values[:, [0, i]])
                results.rows[-1].append("")
            wins, bounds = season_check(values[:, :2], years)
            print("Improved", *wins, "intervals", *bounds.flat)
    if not args.development:
        check_control(results.rows)
    print("Required comparisons", decisions)
    if args.check:
        results.check(__file__)
        if decisions != [True, True]:
            parser.exit(1, "College improvement did not reproduce\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
