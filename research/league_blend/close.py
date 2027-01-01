"""Test Quick's contribution in close baseball forecasts. See close.md."""

import argparse
import csv
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import exp, log
from pathlib import Path

import numpy as np

from statseye import any_sport
from statseye.adaptive import Chances, league_days
from statseye.gui.history import _outcome
from statseye.gui.league import _Form
from statseye.league_blend import _clip, _logit, _win

from .paired import Comparison, changed_picks
from .records import season_check
from .rematches import SPLIT
from .report import scores
from .sports import VERSIONS, inputs

Baseline = VERSIONS["v18"][1]


class Trial(Baseline):
    def __init__(self, **options):
        super().__init__(**options)
        self.played = Counter()

    def learn_day(self, games):
        super().learn_day(games)
        for g in games:
            for team in any_sport.names(g.contest):
                self.played[g.contest.season, team] += 1

    def components(self, game):
        quick, adaptive, old = super().components(game)
        if any(self.played[game.season, team] < 15 for team in any_sport.names(game)):
            return quick, adaptive, old
        z = log(old.home / old.away)
        weight = 0.40 * max(0, 1 - abs(z) / 0.10)
        shift = weight * _clip(_logit(_win(quick)) - z, 0.125)
        if not shift:
            return quick, adaptive, old
        win = old.home / (old.home + old.away * exp(-shift))
        return quick, adaptive, Chances((1 - old.draw) * win, old.draw, (1 - old.draw) * (1 - win))


def replay(seasons, cutoff, restart, *, models=(Baseline, Trial), limit=0.05):
    pairs, years, outcomes, swings = [], [], [], []
    for year in sorted(seasons):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            old, new = (cls(sport="baseball") for cls in models)
        form = _Form()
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
                        raise ValueError("Control or draw forecast changed")
                    pairs.append((b, p))
                    years.append(year)
                    outcomes.append(_outcome(g.margin))
                    swings.append(form.swung(c.season, *any_sport.names(c)))
            old.learn_day(day.games)
            new.learn_day(day.games)
            form.learn(day.games)
    p = np.asarray(pairs)
    if not len(p) or not np.isfinite(p).all() or (p < 0).any() or (abs(p.sum(2) - 1) > 1e-12).any():
        raise ValueError("Invalid baseball forecast")
    if (abs(np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1)) > limit + 1e-12).any():
        raise ValueError("Shift exceeded limit")
    return scores(p, np.asarray(outcomes)), np.asarray(years), np.asarray(swings), changed_picks(p)


def evaluate(job):
    key, restart, development = job
    first, cutoff, last = SPLIT[key]
    if development:
        cutoff, last = first, cutoff - 1
    _, seasons = inputs("mlb", cutoff if restart else first, last)
    return replay(seasons, cutoff, restart)


def check_control(rows):
    with Path(__file__).with_name("rematches.csv").open(newline="") as f:
        expected = [r[:6] for r in list(csv.reader(f))[1:]]
    current = [
        [row[0].removesuffix("-all"), *row[1:6]] for row in rows[1:] if row[0].endswith("-all")
    ]
    if current != expected:
        raise ValueError("Baseball coverage or control scores changed")


def passed(decisions, picks):
    return decisions == [True] * 4 and all(
        picks[restart, label] >= 0 for restart in (True, False) for label in ("all", "swing")
    )


def run(
    evaluator, source, *, expected, preserve_picks=False, control=check_control, description=__doc__
):
    """Use the same samples, scoring and decision rule for baseball studies."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    jobs = [(key, restart, args.development) for key in SPLIT for restart in (True, False)]
    results = Comparison()
    results.rows[0].append("changed_picks")
    decisions = []
    picks = Counter()
    with ProcessPoolExecutor(args.workers) as pool:
        for (key, restart, _), data in zip(jobs, pool.map(evaluator, jobs), strict=True):
            values, years, swings, changed = data
            if preserve_picks and changed.any():
                raise ValueError("Baseball trial changed a favorite")
            for label, mask in [("all", np.ones(len(years), bool)), ("swing", swings)]:
                ok = results.add(f"{key}-{label}", restart, values[mask])
                results.rows[-1].append(str(changed[mask].sum()))
                picks[restart, label] += (values[mask, 1, 2] - values[mask, 0, 2]).sum()
                if label == "all":
                    decisions.append(ok)
                wins, bounds = season_check(values[mask], years[mask])
                print("Improved", *wins, "intervals", *bounds.flat)
    if not args.development:
        control(results.rows)
    print("Probability checks", decisions, "correct picks", picks)
    print("Passed", passed(decisions, picks))
    if args.check:
        results.check(source)
        if passed(decisions, picks) != expected:
            parser.exit(1, "Unexpected baseball result\n")
    else:
        for row in results.rows:
            print(",".join(row))


def main():
    run(evaluate, __file__, expected=False)


if __name__ == "__main__":
    main()
