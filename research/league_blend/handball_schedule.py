"""Refit handball opponent ratings on completed dates. See handball_schedule.md."""

from collections import defaultdict
from math import log

import numpy as np

from statseye.adaptive import league_days
from statseye.any_sport import names
from statseye.league_blend import _clip

from . import handball_confidence, strength
from .paired import adjustment_slopes
from .report import scores
from .sports import VERSIONS, paired_models

Baseline = VERSIONS["v33"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "handball"
        self.games = []
        self.start = {}
        self.ratings = {}

    def learn_day(self, games):
        super().learn_day(games)
        if not self.enabled:
            return
        if self.games and games[0].contest.season != self.games[-1].contest.season:
            self.start = {name: 0.65 * x for name, x in self.ratings.items()}
            self.games.clear()
        self.games.extend(games)
        # One row per game, with a two-game penalty toward the season's prior.
        teams = sorted({name for g in self.games for name in names(g.contest)})
        index = {name: i for i, name in enumerate(teams)}
        x = np.zeros((len(self.games), len(teams)))
        y = np.zeros(len(self.games))
        for i, g in enumerate(self.games):
            h, v = names(g.contest)
            x[i, index[h]] = 1
            x[i, index[v]] = -1
            y[i] = g.margin / (self._adaptive._scale or 1) - (0 if g.contest.neutral else 0.25)
        prior = np.array([self.start.get(name, 0) for name in teams])
        fitted = np.linalg.solve(x.T @ x + 2 * np.eye(len(teams)), x.T @ y + 2 * prior)
        self.ratings = dict(zip(teams, fitted.tolist(), strict=True))

    def components(self, game):
        q, a, p = super().components(game)
        if not self.enabled or not min(self._match(game).seen):
            return q, a, p
        h, v = names(game)
        if game.season == self.games[-1].contest.season:
            gap = self.ratings.get(h, self.start.get(h, 0)) - self.ratings.get(
                v, self.start.get(v, 0)
            )
        else:
            gap = 0.65 * (self.ratings.get(h, 0) - self.ratings.get(v, 0))
        target = 3 * gap + (0 if game.neutral else 0.40)
        shift = _clip(0.10 * (target - log(p.home / p.away)), 0.30)
        return q, a, strength.adjusted(p, shift)


def previous_season_groups(seasons, cutoff, restart):
    """Attach previous-season participation after forecasting, even for restarts."""
    labels = []
    previous = set()
    prior = wins = 0
    for year, rows in sorted(seasons.items()):
        if restart:
            prior = wins = 0
        days = defaultdict(list)
        current = set()
        for row in rows:
            days[row["date"]].append(row)
        for day in league_days(days):
            for g in day.games:
                teams = names(g.contest)
                if year >= cutoff and prior >= 2 and wins:
                    labels.append(
                        (year, (g.margin < 0) - (g.margin > 0) + 1, previous.issuperset(teams))
                    )
                current.update(teams)
            prior += len(day.games)
            wins += sum(g.margin != 0 for g in day.games)
        previous = current
    return np.array(labels).T


def evaluate(results, seasons, cutoff, restart):
    p, y, years = paired_models(
        "handball", seasons, cutoff, restart, Baseline, Trial, check_inputs=True
    )
    z = np.log(p[:, :, 0] / p[:, :, 2])
    if (abs(z[:, 1] - z[:, 0]) > 0.30 + 1e-12).any():
        raise ValueError("Handball schedule adjustment exceeded limit")
    print("Mean slopes", *adjustment_slopes(p, y).mean(0))
    delta = abs(z[:, 1]) - abs(z[:, 0])
    for label, mask in (("higher", delta > 1e-12), ("lower", delta < -1e-12)):
        if mask.any():
            old, new = scores(p[mask], y[mask]).mean(0)
            print(label, mask.sum(), "mean score changes", *(new - old))
    if cutoff > min(seasons):
        season, outcome, both = previous_season_groups(seasons, cutoff, restart)
        if not np.array_equal(season, years) or not np.array_equal(outcome, y):
            raise ValueError("Unexpected handball season or result")
        values = scores(p, y)
        for year in np.unique(years):
            for flag in (True, False):
                mask = (years == year) & (both == flag)
                old, new = values[mask].sum(0)
                print(year, "both returning", flag, mask.sum(), "total changes", *(new - old))
    return handball_confidence.summarize(results, restart, p, y, years, keep_favorites=False)


if __name__ == "__main__":
    handball_confidence.run_study(__file__, __doc__, evaluate, expected=[False, False])
