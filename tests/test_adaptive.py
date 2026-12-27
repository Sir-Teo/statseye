"""Leakage, calibration inputs and response to strength changes for the league model."""

from dataclasses import replace

import pytest

pytest.importorskip("numpy")

from statseye import any_sport
from statseye.adapt import Played
from statseye.adaptive import Adaptive, upcoming
from statseye.gui.history import replay
from statseye.skill import Contest


def match(i, a="A", b="B", season="one"):
    return Contest(str(i), i * any_sport.DAY, season, any_sport.side(a), any_sport.side(b), True)


def result(i, margin, a="A", b="B"):
    return Played(match(i, a, b), margin, (i + 1) * any_sport.DAY)


def balanced(n=100):
    return [result(i, (-1) ** i) for i in range(n)]


def test_no_experience_bonus_from_an_even_schedule_and_no_learning_from_fixtures():
    model = Adaptive(balanced())
    before = model.forecast(match(100, "A", "New"))
    assert before.home == pytest.approx(0.5, abs=0.02)
    assert before.draw == 0
    assert model.forecast(match(101, "New", "Other")).home == pytest.approx(0.5)
    assert model.forecast(match(120, "New", "Other", "next")).home == pytest.approx(0.5)
    assert model.forecast(match(100, "A", "New")) == before
    assert model.counts == {"A": 100, "B": 100}


def test_newcomers_share_information_in_both_directions():
    strong, weak = Adaptive(balanced()), Adaptive(balanced())
    for i in range(100, 106):
        strong.learn_day([result(i, 2, "C", "A")])
        weak.learn_day([result(i, -2, "C", "A")])
    # Neither the new team nor its opponent played in these six matches.
    assert strong.forecast(match(106, "D", "B")).home > 0.55
    assert weak.forecast(match(106, "D", "B")).home < 0.45


def test_promotion_is_opt_in_applies_only_at_the_boundary_and_leaves_known_teams_alone():
    ordinary = Adaptive(balanced())
    promotion = Adaptive(balanced(), promotion=True)
    for contest in (match(100, "A", "New"), match(100, season="two")):
        assert ordinary.forecast(contest) == promotion.forecast(contest)
    new = match(100, "New", "A", "two")
    assert promotion.forecast(new).home < ordinary.forecast(new).home - 0.05
    assert promotion.forecast(match(100, "New", "Other", "two")).home == pytest.approx(0.5)


def test_sustained_reversal_matters_more_than_one_upset_and_long_breaks_reduce_certainty():
    model = Adaptive(result(i, 2) for i in range(30))
    assert 0.5 < model.forecast(match(500)).home < model.forecast(match(30)).home
    model.learn_day([result(30, -2)])
    assert model.forecast(match(31)).home > 0.5
    for i in range(31, 39):
        model.learn_day([result(i, -2)])
    assert model.forecast(match(39)).home < 0.5


def test_first_draw_scale_and_neutral_symmetry():
    for scale in (1, 100, 0.01):
        model = Adaptive([result(0, scale), result(1, -scale)])
        assert model.forecast(match(2)).draw == 0
        model.learn_day([result(2, 0)])
        p = model.forecast(match(3))
        assert sum(p) == pytest.approx(1)
        assert all(0 < x < 1 for x in p)
        assert model.forecast(match(3, "B", "A")) == pytest.approx(p[::-1])
        if scale == 1:
            expected = p
        else:
            assert p == pytest.approx(expected)


def test_invalid_and_unreleased_results_cannot_teach_the_filter():
    model = Adaptive([result(0, 1), result(1, -1)._replace(ready=4 * any_sport.DAY)])
    with pytest.raises(ValueError, match="after"):
        model.forecast(match(3))
    with pytest.raises(ValueError, match="increasing"):
        model.learn_day([result(3, 2)])
    before = model.forecast(match(4))
    for bad in (
        result(4, float("nan")),
        result(4, 1, "A", "A"),
        result(4, 1)._replace(ready=0),
        result(5, 1),
    ):
        with pytest.raises(ValueError):
            model.learn_day([result(4, 1), bad])
        assert model.forecast(match(4)) == before
    with pytest.raises(ValueError, match="two results"):
        Adaptive([result(0, 0), result(1, 0)]).forecast(match(2))
    with pytest.raises(ValueError, match="different"):
        model.forecast(replace(match(4), home=any_sport.side("")))


@pytest.mark.parametrize("promotion", [False, True])
def test_upcoming_matches_replay_with_full_day_cutoffs_even_for_multiple_appearances(promotion):
    past = [
        dict(
            date=f"2024-01-{i:02}",
            home="A",
            away="B",
            home_score=i % 3,
            away_score=1,
            neutral="1",
            season="first",
        )
        for i in range(1, 21)
    ]
    today = [
        past[0] | dict(date="2024-02-01T09:00", home="New", season="next"),
        past[1] | dict(date="2024-02-01T12:00", away="New", season="next"),
    ]
    fixtures = [g | dict(home_score="", away_score="") for g in today]
    expected = upcoming(past + fixtures, promotion=promotion)
    assert [g["home_games"] for g in expected] == [0, 20]
    assert [g["away_games"] for g in expected] == [20, 0]
    scores = {(g["home"], g["away"]): (g["win"], g["level"], g["lose"]) for g in expected}
    for margin in (0, 1, 999):
        changed = [g | dict(home_score=margin, line=100, home_shots=250) for g in today]
        rows = past + changed + [past[0] | dict(date="2024-03-01", home_score=margin)]
        checked = list(replay(rows[::-1], adaptive=True, promotion=promotion))
        assert len(checked) == 3
        for g in checked[:2]:
            assert g.prior == 20
            assert g.prediction == scores[g.home, g.away]
    assert upcoming((past + fixtures)[::-1], promotion=promotion)[::-1] == expected


def test_tied_dates_have_a_reproducible_training_order():
    rows = [
        dict(date="2024-01-01", home=h, away=a, home_score=v, away_score=0)
        for h, a, v in [("B", "C", 3), ("A", "B", 1), ("B", "D", 0)]
    ]
    fixture = rows[0] | dict(date="2024-01-02", home_score="", away_score="")
    assert upcoming(rows + [fixture]) == upcoming([fixture] + rows[::-1])
    with pytest.raises(ValueError, match="after"):
        upcoming(rows + [fixture | dict(date="2024-01-01T23:00")])
