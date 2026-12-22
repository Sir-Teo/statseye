"""Players' records as facts of a baseball game."""

import pytest

from statseye.baseball import Form, batting, pitching
from statseye.presets import preset
from statseye.skill import Contest, Skill

DAY = 86400.0
GOOD, POOR = [f"g{i}" for i in range(9)], [f"p{i}" for i in range(9)]


def season(days=60):
    form = Form()
    for d in range(days):
        form.add(d * DAY, "A", "B", [
            ("ace", True, True, 24, pitching(9, 1, 0, 0)), ("x", True, False, 12, pitching(4, 1, 0, 0)),
            ("bad", False, True, 24, pitching(3, 4, 1, 2)), ("y", False, False, 12, pitching(1, 3, 0, 1))],
            [(b, 4, batting(1, 1, 0, 0.3, 0.5)) for b in GOOD]
            + [(b, 4, batting(0.5, 0, 0, 0, 0.2)) for b in POOR])
    return form


def test_better_players_are_worth_more_and_sides_are_fair():
    form, at = season(), 61 * DAY
    facts = form.factors(at, "A", "B", ("ace", "bad"), (GOOD, POOR))
    assert facts["record"] > 0 and facts["relief"] > 0 and facts["lineup"] > 0
    turned = form.factors(at, "B", "A", ("bad", "ace"), (POOR, GOOD))
    assert turned == pytest.approx({k: -v for k, v in facts.items()})


def test_a_forecast_can_be_made_before_the_nines_are_known():
    form, at = season(), 61 * DAY
    early = form.factors(at, "A", "B", ("ace", "bad"))
    assert set(early) == {"record", "unknown", "relief"}
    f = Skill(preset("mlb")).forecast(Contest("g", at, "1", {"team:A": 1}, {"team:B": 1},
                                             factors=early))
    assert 0 < f.home < 1 and f.home + f.away == pytest.approx(1)


def test_one_side_alone_is_refused():
    with pytest.raises(ValueError):
        season(2).factors(3 * DAY, "A", "B", ("ace", "bad"), (GOOD, []))
