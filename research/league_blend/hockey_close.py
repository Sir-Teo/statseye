"""Test automatic draw estimates from one-goal games. See hockey_close.md."""

import csv
from collections import Counter
from math import sqrt
from pathlib import Path

from statseye.adaptive import Chances
from statseye.any_sport import names

from . import hockey_split
from .sports import VERSIONS

Baseline = VERSIONS["v44"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "ice-hockey" and self._mix.draw_mode == "auto"
        self.games = Counter()
        self.close = Counter()
        self.goals = Counter()
        self.wins = Counter()
        self.seasons = []

    def learn_day(self, games):
        super().learn_day(games)
        if not self.enabled:
            return
        for g in games:
            season = g.contest.season
            if not self.seasons or self.seasons[-1] != season:
                self.seasons.append(season)
            if g.total is None or not abs(g.margin) <= g.total <= 1e140:
                continue
            self.goals[season] += g.total
            self.wins[season] += g.margin != 0
            for team in (None, *names(g.contest)):
                self.games[season, team] += 1
                self.close[season, team] += abs(g.margin) == 1

    def components(self, game):
        q, a, p = super().components(game)
        if (
            not self.enabled
            or not self.draws
            or p.draw >= 1 / 3
            or abs(p.home - p.away) <= 1e-15
            or not min(self._match(game).seen)
        ):
            return q, a, p
        season = game.season
        previous = next((s for s in reversed(self.seasons) if s != season), None)
        goals = self.goals[season] + self.goals[previous] / 2
        if goals < 1e-140:
            return q, a, p
        wins = self.wins[season] + self.wins[previous] / 2

        def counts(team):
            return tuple(c[season, team] + c[previous, team] / 2 for c in (self.games, self.close))

        games, one = counts(None)
        pace = sqrt(6 * (games + 20) / (goals + 120))
        excess = (one - 0.28 * pace * wins) / (wins + 200)

        def team_rate(team):
            n, o = counts(team)
            return (o - n * one / games) / (n + 20)

        home, away = map(team_rate, names(game))
        gap = (p.home - p.away) / (p.home + p.away)
        target = 0.16 * pace * (1 - 0.30 * gap**2) - 0.75 * excess
        shift = 0.15 * (target - p.draw) + 0.05 * ((1 - gap) * home + (1 + gap) * away)
        draw = p.draw + min(0.025, (1 / 3 - p.draw) / 2, max(-0.025, -p.draw / 2, shift))
        scale = (1 - draw) / (p.home + p.away)
        return q, a, Chances(p.home * scale, draw, p.away * scale)


def check_control(rows):
    with Path(__file__).with_name("hockey_pace.csv").open(newline="") as f:
        for row, old in zip(rows[1:], csv.DictReader(f), strict=True):
            current = dict(zip(rows[0], row, strict=True))
            if any(current[k] != old[k] for k in ("sample", "history", "games")) or any(
                current[f"base_{k}"] != old[f"trial_{k}"]
                for k in ("half_brier", "log_loss", "correct", "draw_brier")
            ):
                raise ValueError("Unexpected NHL coverage or control scores")


if __name__ == "__main__":
    hockey_split.run(
        (Baseline, Trial),
        __file__,
        __doc__,
        after_tie=True,
        check_control=check_control,
        expected_failures=(("primary", False),),
    )
