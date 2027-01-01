"""Evaluate the prior for rare Australian football draws. See rare_draws.md."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances, league_days
from statseye.gui.history import _outcome

from .paired import Comparison, changed_picks, loss_slopes
from .records import season_check
from .report import brier_parts, scores
from .sports import SEASONS, VERSIONS, inputs

Baseline = VERSIONS["v19"][1]


class Trial(Baseline):
    def components(self, game):
        quick, adaptive, p = super().components(game)
        if self._mix.draw_mode == "never":
            return quick, adaptive, p
        m = self._match(game)
        _, _, w = self._mix._project(m)
        shape = (1 - 0.65 * (2 * w - 1) ** 2) * (self._mix.games + 32) / (self._mix.balance + 32)
        old = min(0.99, (m.draws + 0.32) / (m.prior + 32) * shape)
        new = min(0.99, (m.draws + 4) / (m.prior + 400) * shape)
        draw = p.draw + 32 / (32 + m.draws) * (new - old)
        return (
            quick,
            adaptive,
            Chances(p.home * (1 - draw) / (1 - p.draw), draw, p.away * (1 - draw) / (1 - p.draw)),
        )


def replay(seasons, cutoff, restart, *, models=(Baseline, Trial), sport="australian-football"):
    predictions, outcomes, years, prior_draws = [], [], [], []
    for year, fixtures in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            old, new = (cls(sport=sport, promotion=sport == "handball") for cls in models)
        days = defaultdict(list)
        for row in fixtures:
            days[row["date"]].append(row)
        for day in league_days(days):
            if year >= cutoff and old.prior >= 2 and old.prior > old.draws:
                for game in day.games:
                    q, a, p = old.components(game.contest)
                    quick, adaptive, trial = new.components(game.contest)
                    if (q, a) != (quick, adaptive):
                        raise ValueError("Changed input forecasts")
                    if abs(p.home * trial.away - p.away * trial.home) > 1e-12:
                        raise ValueError("Changed conditional win odds")
                    predictions.append((p, trial))
                    years.append(year)
                    outcomes.append(_outcome(game.margin))
                    prior_draws.append(old.draws)
            old.learn_day(day.games)
            new.learn_day(day.games)
    p = np.asarray(predictions)
    if not len(p) or not np.isfinite(p).all() or (p < 0).any() or (abs(p.sum(2) - 1) > 1e-12).any():
        raise ValueError("Invalid forecast")
    return p, np.asarray(outcomes), np.asarray(years), np.asarray(prior_draws)


def compare(
    results, seasons, cutoff, restart, *, models=(Baseline, Trial), sport="australian-football"
):
    p, y, years, draws = replay(seasons, cutoff, restart, models=models, sport=sport)
    values = scores(p, y)
    error = (p[:, :, 1] - (y == 1)[:, None]) ** 2
    parts = brier_parts(p, y)
    if not np.allclose(parts.sum(2), values[:, :, 0], rtol=0, atol=1e-12):
        raise ValueError("Half Brier breakdown does not sum to the game scores")
    contributions = parts[:, 1] - parts[:, 0]
    changed = changed_picks(p)
    groups = [("all", np.ones(len(y), bool)), ("before", draws == 0), ("after", draws > 0)]
    if sport == "handball":
        if not np.array_equal(p[draws == 0, 0], p[draws == 0, 1]):
            raise ValueError("Changed handball forecast before the first draw")
        slopes = loss_slopes(p, y)
        draw_slope = 2 * (p[:, 0, 1] - (y == 1)) * (p[:, 1, 1] - p[:, 0, 1])
        print("Initial probability mixture slopes", *slopes.mean(0), draw_slope.mean())
        groups.append(("affected", np.abs(p[:, 1, 1] - p[:, 0, 1]) > 1e-12))
    groups.extend((str(yr), years == yr) for yr in np.unique(years))
    for label, mask in groups:
        if not mask.any():
            continue
        ok = results.add(label, restart, values[mask])
        results.rows[-1].extend(
            [
                str((y[mask] == 1).sum()),
                *(f"{v:.9f}" for v in p[mask, :, 1].sum(0)),
                *(f"{v:.9f}" for v in error[mask].mean(0)),
                str(changed[mask].sum()),
                *(f"{v:.12f}" for v in contributions[mask].mean(0)),
            ]
        )
        if label == "all":
            passed = ok and error[:, 1].mean() < error[:, 0].mean() and not changed.any()
    losses = np.dstack((values[:, :, :2], error))
    _, interval = season_check(losses, years)
    print("Intervals", *interval.flat)
    # Leave the training histories intact and vary only which games are scored.
    if len(np.unique(years)) > 1:
        delta = losses[:, 1] - losses[:, 0]
        for year in np.unique(years):
            print("Excluding", year, *delta[years != year].mean(0))
    return bool(passed)


def check_control(rows):
    with Path(__file__).with_name("v19.csv").open(newline="") as f:
        expected = {r[0]: r[2:] for r in csv.reader(f) if r[1] == "australian-football"}
    for r in rows:
        if r[0] == "all":
            if [r[2], *(f"{float(x):.7f}" for x in r[3:6])] != expected.pop(r[1]):
                raise ValueError("Unexpected AFL control")
    if expected:
        raise ValueError("Missing AFL sample")


def run(models, source, expected, description, *, league="afl", control=check_control):
    parser = argparse.ArgumentParser(description=description)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    first, cutoff, last = SEASONS[league]
    if args.development:
        cutoff, last = first, cutoff - 1
    sport, seasons = inputs(league, first, last)
    results = Comparison()
    results.rows[0].extend(
        [
            "draws",
            "base_expected",
            "trial_expected",
            "base_draw_brier",
            "trial_draw_brier",
            "changed_picks",
            "draw_contribution_delta",
            "win_gap_contribution_delta",
        ]
    )
    passed = [
        compare(results, seasons, cutoff, r, models=models, sport=sport) for r in (True, False)
    ]
    if not args.development:
        control(results.rows)
    print("Passed", passed)
    if args.check:
        results.check(source)
        if passed != expected:
            parser.exit(1, f"Unexpected {league} decision\n")
    else:
        for row in results.rows:
            print(",".join(row))


def main():
    run((Baseline, Trial), __file__, [True, False], __doc__)


if __name__ == "__main__":
    main()
