"""Evaluate NHL tie estimates from earlier goal totals. See hockey_pace.md."""

import csv
from collections import Counter
from math import sqrt
from pathlib import Path

from statseye.adaptive import Chances
from statseye.any_sport import names

from . import hockey_split
from .paired import VerifyTrial
from .sports import VERSIONS

Baseline, Current = VERSIONS["v42"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.enabled = sport == "ice-hockey" and self._mix.draw_mode == "auto"
        self.n = Counter()
        self.goals = Counter()
        self.seasons = []

    def learn_day(self, games):
        super().learn_day(games)
        if not self.enabled:
            return
        for g in games:
            c = g.contest
            if not self.seasons or self.seasons[-1] != c.season:
                self.seasons.append(c.season)
            if g.total is None or not abs(g.margin) <= g.total <= 1e140:
                continue
            for key in (None, *names(c)):
                self.n[c.season, key] += 1
                self.goals[c.season, key] += g.total

    def components(self, game):
        q, a, p = super().components(game)
        if (
            not self.enabled
            or not self.draws
            or p.draw >= 1 / 3
            or not min(self._match(game).seen)
            or abs(p.home - p.away) <= 1e-15
        ):
            return q, a, p
        season = game.season
        previous = next((key for key in reversed(self.seasons) if key != season), None)

        def counts(team):
            return tuple(c[season, team] + c[previous, team] / 2 for c in (self.n, self.goals))

        n, goals = counts(None)
        if goals < 1e-140:
            return q, a, p
        league = goals / n

        def ratio(team):
            count, scored = counts(team)
            return (scored / league + 20) / (count + 20)

        home, away = names(game)
        pace = sqrt(ratio(home) * ratio(away))
        gap = (p.home - p.away) / (p.home + p.away)
        target = 0.16 * sqrt(6 * (n + 10) / ((goals + 60) * pace)) * (1 - 0.30 * gap**2)
        weight = 0.25 * 400 / (400 + self.n[season, None])
        shift = max(-0.025, min(0.025, (1 / 3 - p.draw) / 2, weight * (target - p.draw)))
        draw = p.draw + shift
        scale = (1 - draw) / (1 - p.draw)
        return q, a, Chances(scale * p.home, draw, scale * p.away)


class Verified(VerifyTrial, Current):
    trial = Trial


def check_control(rows):
    # v37 changed decisive odds only. Its draw score is still v27's.
    def read(name):
        with Path(__file__).with_name(name).open(newline="") as f:
            return [r for r in csv.DictReader(f) if not r["sample"].endswith("-swing")]

    for row, winner, draw in zip(
        rows[1:], read("hockey_losses.csv"), read("hockey_odds.csv"), strict=True
    ):
        current = dict(zip(rows[0], row, strict=True))
        for source, metrics in (
            (winner, ("half_brier", "log_loss", "correct")),
            (draw, ("draw_brier",)),
        ):
            if any(current[k] != source[k] for k in ("sample", "history", "games")) or any(
                current[f"base_{k}"] != source[f"trial_{k}"] for k in metrics
            ):
                raise ValueError("Unexpected NHL coverage or control scores")


if __name__ == "__main__":
    hockey_split.run(
        (Baseline, Verified), __file__, __doc__, after_tie=True, check_control=check_control
    )
