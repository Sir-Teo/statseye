"""Revisit soccer opponents with all completed results. See soccer_ratings.md."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from math import log

import numpy as np

from statseye.any_sport import names
from statseye.league_blend import _clip

from . import draws, soccer_mix, strength
from .paired import adjustment_slopes
from .sports import VERSIONS, paired_models

Baseline = VERSIONS["v37"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.matches = [] if sport == "soccer" else None
        self.ratings = {}
        self.start = {}

    def learn_day(self, games):
        super().learn_day(games)
        if self.matches is None or not games:
            return
        if self.matches and self.matches[-1].contest.season != games[0].contest.season:
            self.start = {team: 0.9 * r for team, r in self.ratings.items()}
            self.matches.clear()
        self.matches.extend(games)

        # Fit margin and venue as separate columns so the scale used for both
        # this season and carried ratings can change before the next forecast.
        teams = sorted({t for g in self.matches for t in names(g.contest)})
        index = {t: i for i, t in enumerate(teams)}
        x = np.zeros((len(self.matches), len(teams)))
        y = np.empty((len(self.matches), 2))
        for i, g in enumerate(self.matches):
            home, away = names(g.contest)
            x[i, index[home]] = 1
            x[i, index[away]] = -1
            y[i] = g.margin, int(not g.contest.neutral)
        prior = np.array([self.start.get(t, (0, 0)) for t in teams])
        fitted = np.linalg.solve(x.T @ x + 10 * np.eye(len(teams)), x.T @ y + 10 * prior)
        self.ratings = dict(zip(teams, fitted, strict=True))

    def rating(self, game, team):
        if game.season != self.matches[-1].contest.season:
            return 0.9 * self.ratings.get(team, np.zeros(2))
        return self.ratings.get(team, self.start.get(team, np.zeros(2)))

    def components(self, game):
        q, a, p = super().components(game)
        if not self.matches or self.prior < 20:
            return q, a, p
        m = self._match(game)
        if not min(m.seen) or not m.scale:
            return q, a, p
        h, v = names(game)
        goals, venue = self.rating(game, h) - self.rating(game, v)
        target = 2 * goals / m.scale + 0.45 * (int(not game.neutral) - venue)
        shift = _clip(0.15 * (target - log(p.home / p.away)), 0.25)
        return q, a, strength.adjusted(p, shift)


def evaluate(job):
    _, _, seasons, cutoff, restart = job
    p, y, years = paired_models(
        "soccer", seasons, cutoff, restart, Baseline, Trial, check_inputs=True
    )
    record = soccer_mix.comparison(job, p, y)
    _, _, _, values, prior, changed = record
    if not np.array_equal(p[prior < 20, 0], p[prior < 20, 1]):
        raise ValueError("Unexpected change before 20 earlier matches")
    delta = values[:, 1, :3] - values[:, 0, :3]
    slopes = adjustment_slopes(p, y)
    years_better = sum((delta[years == year].sum(0)[:2] < 0).all() for year in np.unique(years))
    return record, slopes.sum(0), delta[changed].sum(0), delta[~changed].sum(0), years_better


def diagnostics(replays):
    totals = {}
    for record, slopes, changed, same, better in replays:
        group, restart, key, values, _, _ = record
        if group != "transfer":
            print(
                key, restart, "seasons improving both", better, "changed", *changed, "same", *same
            )
        total = totals.setdefault((group, restart), np.zeros(10))
        total += np.r_[len(values), slopes, changed, same]
    for (group, restart), row in totals.items():
        print(
            group, restart, "slopes", *(row[1:4] / row[0]), "changed", *row[4:7], "same", *row[7:]
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        replays = list(pool.map(evaluate, draws.jobs(args.development)))
    diagnostics(replays)
    results, failures = soccer_mix.summarize(
        (r[0] for r in replays),
        args.development,
        control="soccer_history.csv",
        check_picks=True,
    )
    print("Failed comparisons", failures)
    if args.check:
        results.check(__file__)
        if failures != [
            ("primary", "all", "restart"),
            ("pooled", "correct", "restart"),
            ("primary", "all", "continuous"),
        ]:
            parser.exit(1, f"Unexpected soccer decision {failures}\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
