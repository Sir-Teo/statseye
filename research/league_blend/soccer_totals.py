"""Test draw forecasts based on historical soccer goal totals. See soccer_totals.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances, league_days
from statseye.any_sport import names
from statseye.gui.history import _outcome

from . import draw_edge, draws
from .paired import changed_picks, loss_slopes
from .sports import VERSIONS

Baseline = VERSIONS["v39"][1]


class Totals:
    def __init__(self):
        self.season = None
        self.current = {}
        self.previous = {}

    def learn(self, day):
        for game, row in zip(day.games, day.rows, strict=True):
            c = game.contest
            if self.season != c.season:
                self.previous, self.current = self.current, {}
                self.season = c.season
            home, away = int(row["home_score"]), int(row["away_score"])
            if home - away != game.margin or min(home, away) < 0:
                raise ValueError("Invalid soccer score")
            for key in (None, *names(c)):
                n, total = self.current.get(key, (0, 0))
                self.current[key] = n + 1, total + home + away

    def counts(self, key, season):
        now = self.current.get(key, (0, 0)) if self.season == season else (0, 0)
        past = (self.previous if self.season == season else self.current).get(key, (0, 0))
        return now[0] + 0.5 * past[0], now[1] + 0.5 * past[1]

    def league(self, season):
        n, goals = self.counts(None, season)
        return (goals + 80 * 2.65) / (n + 80)

    def estimate(self, game):
        league = self.league(game.season)

        def adjustment(name):
            count, total = self.counts(name, game.season)
            return (total - count * league) / (count + 20)

        return league + sum(adjustment(t) for t in names(game))


def variants(model, game, p, totals):
    if (
        not model._mix.profile.soccer_history
        or model._mix.draw_mode == "never"
        or not model.draws
        or game.neutral
        or p.draw >= 1 / 3
        or not min(model._match(game).seen)
    ):
        return p, p, p
    return tuple(
        shift(p, goals) for goals in (2.65, totals.league(game.season), totals.estimate(game))
    )


def shift(p, goals):
    rate = max(0.20, min(0.32, 0.29 - 0.05 * (goals - 2.65)))
    gap = (p.home - p.away) / (p.home + p.away)
    target = rate * (1 - 0.80 * gap**2)
    draw = p.draw + max(-0.025, min(0.025, 0.25 * (target - p.draw)))
    scale = (1 - draw) / (1 - p.draw)
    return Chances(scale * p.home, draw, scale * p.away)


def compare(job):
    group, key, seasons, cutoff, restart = job
    prior, probs, outcomes = [], [], []
    for year, rows in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            model = Baseline(sport="soccer", promotion=True)
            totals = Totals()
        days = defaultdict(list)
        for row in rows:
            days[row["date"]].append(row)
        for day in league_days(days):
            if year >= cutoff and model.prior >= 2 and model.prior > model.draws:
                for g in day.games:
                    p = model.forecast(g.contest)
                    fixed, league, after = variants(model, g.contest, p, totals)
                    if abs(p.home * after.away - p.away * after.home) > 1e-12:
                        raise ValueError("Conditional win odds changed")
                    prior.append(model.prior)
                    probs.append((p, after, fixed, league))
                    outcomes.append(_outcome(g.margin))
            model.learn_day(day.games)
            totals.learn(day)
    pair = np.array(probs)
    if (
        not len(pair)
        or not np.isfinite(pair).all()
        or (pair < 0).any()
        or (abs(pair.sum(2) - 1) > 1e-12).any()
    ):
        raise ValueError("Invalid soccer forecasts")
    alternatives = pair[:, 2:]
    pair = pair[:, :2]
    changed = changed_picks(pair)
    if changed.any():
        raise ValueError("Changed soccer favorite")
    y = np.asarray(outcomes)
    scores = draw_edge.draw_scores(pair, y)
    intermediates = draw_edge.draw_scores(alternatives, y)
    slope = loss_slopes(pair, y)
    draw_slope = 2 * (pair[:, 0, 1] - (y == 1)) * (pair[:, 1, 1] - pair[:, 0, 1])
    # Keep the three contributions in order so their sum is trial minus v39.
    parts = np.diff(np.concatenate((scores[:, :1], intermediates, scores[:, 1:]), axis=1), axis=1)
    details = np.column_stack((parts[:, :, [0, 1, 3]].reshape(len(y), -1), slope, draw_slope))
    return (
        group,
        restart,
        key,
        scores,
        np.array(prior),
        changed,
        details,
    )


def summarize(records, development):
    groups = defaultdict(list)
    original = []
    for *record, details in records:
        original.append(record)
        sample, restart, key, _, n, _ = record
        groups[sample, restart, key].append(details)
        groups[sample, restart, "all"].append(details)
        for label, mask in [
            ("2-19", n < 20),
            ("20-99", (n >= 20) & (n < 100)),
            ("2-99", n < 100),
            ("100+", n >= 100),
        ]:
            groups["earlier", restart, label].append(details[mask])
    rows, issues = draw_edge.summarize(original, development, control="soccer_history.csv")
    rows[0].extend(
        f"{term}_{metric}"
        for term in ("balance", "league", "teams", "slope")
        for metric in ("brier", "log", "draw")
    )
    for row in rows[1:]:
        values = np.concatenate(groups[row[0], row[1] == "restart", row[2]])
        if len(values) != int(row[3]):
            raise ValueError("Wrong contribution coverage")
        row.extend(f"{x:.12f}" for x in values.mean(0))
    return rows, issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        rows, issues = summarize(
            pool.map(compare, draws.jobs(args.development)),
            args.development,
        )
    print("Failed comparisons", issues)
    if args.check:
        with Path(__file__).with_suffix(".csv").open(newline="") as stream:
            expected = [
                ("primary", "continuous", metric)
                for metric in ("half_brier", "log_loss", "draw_brier")
            ]
            if rows != list(csv.reader(stream)) or issues != expected:
                parser.exit(1, "Soccer outcome changed\n")
    else:
        for row in rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
