"""Replay two fixed adjustments to conditional winner odds."""

import argparse
from collections import defaultdict
from math import exp

import numpy as np

from statseye.adaptive import Chances, league_days
from statseye.any_sport import names
from statseye.gui.history import _outcome

from .replay import DrawBlend
from .report import scores
from .sports import SEASONS, inputs


def shift(model, match, league):
    if league == "hbl":
        extra = 0.2 * (match.margin_logit or 0.0)
        return max(-0.35, min(0.35, extra)) * 0.5 ** (match.prior / 500)
    h, a = [model._adaptive.days_since(t, match.game) for t in names(match.game)]
    if h is None or a is None:
        return 0.0
    if 12 <= h <= 18 and 5 <= a <= 9:
        return -0.25
    if 12 <= a <= 18 and 5 <= h <= 9:
        return 0.25
    return 0.0


def adjusted(p, x):
    win = p.home / (p.home + p.away * exp(-x))
    return Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win)) if x else p


def compare(league, restart, development):
    first, cutoff, last = SEASONS[league]
    if development:
        cutoff, last = first, cutoff - 1
    sport, seasons = inputs(league, first, last)
    values = {}
    for year, rows in seasons.items():
        if restart and year < cutoff:
            continue
        if restart or year == first:
            old = DrawBlend(sport=sport, promotion=league == "hbl")
        days = defaultdict(list)
        for row in rows:
            days[row["date"]].append(row)
        ps, outcomes, affected = [], [], []
        for day in league_days(days):
            if year >= cutoff and old.prior >= 2 and old.prior > old.draws:
                for g in day.games:
                    p = old.forecast(g.contest)
                    x = shift(old, old._match(g.contest), league)
                    ps.append((p, adjusted(p, x)))
                    outcomes.append(_outcome(g.margin))
                    affected.append(x != 0)
            old.learn_day(day.games)
        if ps:
            values[year] = scores(np.array(ps), np.array(outcomes)), np.array(affected)
    return values


def report(values):
    all_games = np.concatenate([games for games, _ in values.values()])
    affected = np.concatenate([mask for _, mask in values.values()])
    for label, sample in [("all", all_games), ("affected", all_games[affected])]:
        print(label, len(sample), sample.mean(0), "picks", np.diff(sample.sum(0), axis=0)[0, 2])
    for year, (games, mask) in values.items():
        diff = (games[:, 1] - games[:, 0]).sum(0)
        print(year, len(games), mask.sum(), diff[:2] / len(games), diff[2])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", action="store_true")
    args = parser.parse_args()
    for league in ("hbl", "afl"):
        for restart in (True, False):
            print(league, "restart" if restart else "continuous")
            report(compare(league, restart, args.development))


if __name__ == "__main__":
    main()
