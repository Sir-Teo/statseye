"""Quarterbacks' records as facts of a game."""

import pytest

from statseye.football import Form
from statseye.presets import preset
from statseye.skill import Contest, Skill

WEEK = 7 * 86400.0


def season():
    form = Form()
    for w in range(16):
        form.add(w * WEEK, [("good", 40, 8.0), ("poor", 35, -6.0), ("idle", 0, 0.0)])
    return form


def test_the_better_quarterback_is_worth_more_and_sides_are_fair():
    form, at = season(), 17 * WEEK
    facts = form.factors(at, ("good", "poor"))
    assert facts["record"] > 0
    assert form.factors(at, ("poor", "good")) == pytest.approx({k: -v for k, v in facts.items()})
    assert form.factors(at, ("idle", "good"))["unknown"] > 0


def test_it_forecasts_with_the_settings_that_ship():
    f = Skill(preset("nfl-passer")).forecast(Contest(
        "g", 17 * WEEK, "1", {"team:A": 1, "qb:good": 1}, {"team:B": 1, "qb:poor": 1},
        factors=season().factors(17 * WEEK, ("good", "poor"))))
    assert 0 < f.home < 1 and f.home + f.draw + f.away == pytest.approx(1)
