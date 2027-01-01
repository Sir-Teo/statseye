"""Paired evaluation of relative soccer scoring. See soccer_pace.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import sqrt
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances, league_days
from statseye.any_sport import names
from statseye.gui.history import _outcome

from . import draw_edge, draws
from .paired import changed_picks
from .soccer_totals import Baseline, Totals
from .sports import VERSIONS


def adjust(model, game, p, totals, *, relative=True):
    if (
        not model._mix.profile.soccer_history
        or model._mix.draw_mode == "never"
        or not model.draws
        or game.neutral
        or p.draw >= 1 / 3
        or not min(model._match(game).seen)
    ):
        return p
    games, goals = totals.counts(None, game.season)
    if not goals:
        return p
    league = goals / games

    def ratio(team):
        n, g = totals.counts(team, game.season)
        return (g + 20 * league) / ((n + 20) * league)

    home, away = names(game)
    pace = sqrt(ratio(home) * ratio(away)) if relative else 1.0
    gap = (p.home - p.away) / (p.home + p.away)
    balance = 0.29 * (1 - 0.80 * gap**2) - p.draw
    shift = 0.25 * (p.draw * (1 / pace - 1) + 100 / (100 + model.prior) * balance)
    draw = p.draw + max(-0.025, min(0.025, (1 / 3 - p.draw) / 2, shift))
    scale = (1 - draw) / (1 - p.draw)
    return Chances(scale * p.home, draw, scale * p.away)


def compare(job, *, opening=False):
    group, key, seasons, cutoff, restart = job
    prior, probs, outcomes, balance = [], [], [], []
    for year, rows in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            model = Baseline(sport="soccer", promotion=True)
            candidate = VERSIONS["v40"][1](sport="soccer", promotion=True)
            totals = Totals()
        days = defaultdict(list)
        for row in rows:
            days[row["date"]].append(row)
        for day in league_days(days):
            if opening and model.prior >= 100:
                break
            if year >= cutoff and model.prior >= 2 and model.prior > model.draws:
                for g in day.games:
                    q, a, p = model.components(g.contest)
                    quick, adaptive, after = candidate.components(g.contest)
                    if (q, a) != (quick, adaptive):
                        raise ValueError("Control forecasts diverged")
                    expected = adjust(model, g.contest, p, totals)
                    if any(abs(x - y) > 1e-12 for x, y in zip(expected, after, strict=True)):
                        raise ValueError("Blend diverged from the fixed rule")
                    if abs(p.home * after.away - p.away * after.home) > 1e-12:
                        raise ValueError("Conditional win odds changed")
                    if opening:
                        balance.append(adjust(model, g.contest, p, totals, relative=False))
                    prior.append(model.prior)
                    probs.append((p, after))
                    outcomes.append(_outcome(g.margin))
            model.learn_day(day.games)
            candidate.learn_day(day.games)
            totals.learn(day)
    if opening:
        if not probs:
            return restart, None
        triples = np.insert(np.asarray(probs), 1, np.asarray(balance), axis=1)
        losses = draw_edge.draw_scores(triples, np.asarray(outcomes))
        return restart, np.column_stack(
            (prior, triples[:, :, 1], np.asarray(outcomes) == 1, losses[:, :, 0])
        )
    pair = np.asarray(probs)
    if (
        not len(pair)
        or not np.isfinite(pair).all()
        or (pair < 0).any()
        or (abs(pair.sum(2) - 1) > 1e-12).any()
    ):
        raise ValueError("Invalid soccer forecasts")
    changed = changed_picks(pair)
    if changed.any():
        raise ValueError("Changed soccer favorite")
    scores = draw_edge.draw_scores(pair, np.asarray(outcomes))
    return group, restart, key, scores, np.array(prior), changed


def openings(records):
    """Attribute early half Brier changes in order, holding winner odds fixed."""
    samples = defaultdict(list)
    for restart, values in records:
        if values is not None:
            samples[restart].append(values)
    with Path(__file__).with_suffix(".csv").open() as f:
        for row in csv.DictReader(f):
            if row["group"] != "earlier" or row["division"] not in ("2-19", "20-99"):
                continue
            games = np.concatenate(samples[row["history"] == "restart"])
            games = games[(games[:, 0] < 20) == (row["division"] == "2-19")]
            means = games.mean(0)
            if len(games) != int(row["games"]) or any(
                f"{means[i]:.9f}" != row[k]
                for i, k in [(5, "base_half_brier"), (7, "trial_half_brier")]
            ):
                raise ValueError("Opening sample changed")
            print(row["history"], row["division"], len(games))
            print("Draw probability v39, balance only, v40 and observed rate", means[1:5])
            print("Half Brier changes from balance then relative scoring", np.diff(means[5:]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--openings", action="store_true")
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        if args.openings:
            openings(pool.map(partial(compare, opening=True), draws.jobs(False)))
            return
        rows, issues = draw_edge.summarize(
            pool.map(compare, draws.jobs(args.development)),
            args.development,
            control="soccer_history.csv",
        )
    print("Failed comparisons", issues)
    if args.check:
        with Path(__file__).with_suffix(".csv").open(newline="") as stream:
            if rows != list(csv.reader(stream)) or issues:
                parser.exit(1, "Soccer pace comparison changed\n")
    else:
        for row in rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
