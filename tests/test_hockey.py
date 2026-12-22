"""Skaters' records as facts of a hockey game."""

import pytest

from statseye.hockey import Form, Skated
from statseye.presets import preset
from statseye.skill import Contest, Skill

DAY = 86400.0
GOOD, POOR = [f"g{i}" for i in range(18)], [f"p{i}" for i in range(18)]


def season(days=40):
    form = Form()
    for d in range(days):
        form.add(d * DAY, [Skated(s, 3, 0.4, 0.6, 1, 0) for s in GOOD]
                 + [Skated(s, 1, 0.1, 0.1, 1, 1) for s in POOR])
    return form


def test_better_skaters_are_worth_more_and_sides_are_fair():
    form, at = season(), 41 * DAY
    facts = form.factors(at, (GOOD, POOR), tired=(False, True))
    assert facts["skaters"] > 0 and facts["tired"] == -1
    turned = form.factors(at, (POOR, GOOD), tired=(True, False))
    assert turned == pytest.approx({k: -v for k, v in facts.items()})


def test_a_missing_star_costs_his_side():
    form, at = season(), 41 * DAY
    without = [*GOOD[1:], "called up"]
    assert form.factors(at, (without, POOR))["skaters"] < form.factors(at, (GOOD, POOR))["skaters"]


def test_it_forecasts_from_nothing():
    f = Skill(preset("nhl")).forecast(Contest(
        "g", 0, "1", {"team:A": 1}, {"team:B": 1}, factors=Form().factors(0, (GOOD, POOR))))
    assert 0.5 < f.home < 0.6 and f.home + f.away == pytest.approx(1)


def test_one_side_alone_is_refused():
    with pytest.raises(ValueError):
        Form().factors(0, (GOOD, []))
