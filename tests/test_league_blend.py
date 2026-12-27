"""Behavior and time cutoffs of the optional league blend."""

from dataclasses import replace
from math import isfinite

import pytest

pytest.importorskip("numpy")

from statseye import any_sport
from statseye.adapt import Played
from statseye.adaptive import Chances
from statseye.gui.history import replay
from statseye.league_blend import SPORTS, Blend, _Adjustments, _Calibration, _Match
from statseye.skill import Contest


def game(i, home="A", away="B", season="first", neutral=True):
    return Contest(
        str(i), i * any_sport.DAY, season, any_sport.side(home), any_sport.side(away), neutral
    )


def result(i, margin, *args):
    return Played(game(i, *args), margin, (i + 1) * any_sport.DAY)


def balanced(n):
    return [result(i, (-1) ** i) for i in range(n)]


def test_ranks_and_other_extra_fields_cannot_change_a_scores_only_forecast():
    def extras(contest, rank):
        return replace(
            contest,
            factors={"rank": rank},
            people=(("Player A",), ("Player B",)),
            on=("clay",),
            long=True,
            where="cup",
        )

    history = balanced(30)
    rich = [
        g._replace(contest=extras(g.contest, g.margin), line=g.margin, measures={"shots": 1})
        for g in history
    ]
    model = Blend(rich)
    expected = Blend(history).components(game(30))
    for rank in (-1, 1):
        target = extras(game(30), rank)
        assert model.components(target) == expected
        assert model._match(target).game == game(30)


def test_ambiguous_sides_are_rejected_before_learning():
    model = Blend(balanced(2))
    target = replace(game(2), home={"team:A": 1, "team:C": 1})
    with pytest.raises(ValueError, match="one team"):
        model.forecast(target)
    with pytest.raises(ValueError, match="one team"):
        model.learn_day([result(2, 1)._replace(contest=target)])
    assert model.prior == 2
    pair = game(2, "A / B", "C / D")
    assert model._match(pair).game.people == (("A", "B"), ("C", "D"))


@pytest.mark.parametrize("sport", SPORTS)
def test_every_sport_has_a_finite_prior_and_draw_rules_can_override_it(sport):
    current = Blend(balanced(2), sport=sport)
    p = current.forecast(game(2))
    assert all(isfinite(q) and 0 <= q <= 1 for q in p)
    assert sum(p) == pytest.approx(1)
    assert (p.draw == 0) == (sport in ("basketball", "tennis"))
    assert Blend(balanced(2), sport=sport, draws="allowed").forecast(game(2)).draw > 0
    assert Blend(balanced(2), sport=sport, draws="never").forecast(game(2)).draw == 0
    current.learn_day([result(2, 0)])
    assert current.forecast(game(3)).draw > 0


def test_first_draw_chance_uses_neither_the_result_nor_a_future_game():
    model = Blend(balanced(20), sport="soccer")
    quick, adaptive, mixed = model.components(game(20))
    assert quick.draw == adaptive.draw == 0
    assert 0 < mixed.draw < 0.25
    forecast = model.forecast(game(20))
    assert forecast == mixed
    model.learn_day([result(20, 0)])
    assert model.forecast(game(21)).draw > mixed.draw
    with pytest.raises(ValueError, match="after"):
        model.forecast(game(20))


def test_neutral_symmetry_probabilities_and_scale():
    for scale in [1, 10, 0.01]:
        model = Blend(
            (result(i, scale * ((i % 5) - 1)) for i in range(60)), sport="soccer", promotion=True
        )
        for a, b in [("A", "B"), ("New", "A"), ("New", "Other")]:
            p = model.forecast(game(60, a, b, "next"))
            assert p == pytest.approx(model.forecast(game(60, b, a, "next"))[::-1])
            assert sum(p) == pytest.approx(1)
        q = model.forecast(game(60))
        if scale == 1:
            original = q
        else:
            assert q == pytest.approx(original)


def test_earlier_entrants_in_the_same_cohort_move_a_debut_in_both_directions():
    results = []
    for sign in (-1, 1):
        model = Blend(balanced(60), promotion=True)
        for i in range(60, 65):
            model.learn_day([result(i, 2 * sign, "C", "A", "next")])
        debut = model._match(game(65, "D", "B", "third"))
        assert model._mix._entry(debut) == ("promoted", 1)
        results.append((model._mix._newcomer(debut), model.forecast(debut.game).home))
        # No prior is added for two strangers or two veterans.
        for a, b in [("D", "E"), ("A", "B")]:
            assert model._mix._newcomer(model._match(game(65, a, b, "third"))) == 0
        # The cohort label survives the opening, then tapers to zero.
        model.learn_day([result(65, 1, "D", "A", "third")])
        assert model._mix._entry(model._match(game(66, "D", "B", "third"))) == ("promoted", 0.75)
        for i in range(66, 70):
            model.learn_day([result(i, 1, "D", "A", "third")])
        assert model._mix._newcomer(model._match(game(70, "D", "B", "third"))) == 0
    assert results[0][0] < 0 < results[1][0]
    assert results[0][1] < results[1][1]


def test_one_upset_cannot_trigger_the_shift_correction_but_a_run_can():
    model = Blend(balanced(50), sport="basketball")
    model._mix.recent.clear()
    model.learn_day([result(50, -100)])
    assert model._mix._change(model._match(game(51))) == 0
    for i in range(51, 55):
        model.learn_day([result(i, -4)])
    change = model._mix._change(model._match(game(55)))
    assert change < 0
    assert model._mix._change(model._match(game(55, "B", "A"))) == pytest.approx(-change)
    assert model._mix._change(model._match(game(55, season="next"))) == 0
    assert model._mix._change(model._match(game(355))) == 0


def test_reversal_reaches_the_other_side_without_a_season_boundary():
    model = Blend([result(i, 1) for i in range(30)])
    assert model.forecast(game(30)).home > 0.5
    model.learn_day([result(30, -2)])
    assert model.forecast(game(31)).home > 0.5
    for i in range(31, 37):
        model.learn_day([result(i, -2)])
    assert model.forecast(game(37)).away > 0.5


def test_released_errors_choose_the_better_model_and_ties_do_not_pick_a_winner():
    q, a = Chances(0.2, 0, 0.8), Chances(0.8, 0, 0.2)
    m = _Match(game(100), q, a, (10, 10), 100, 0, 1, "")
    for margin in (-1, 0, 1):
        fit = _Adjustments("other", "auto")
        before = fit._weight(m)
        for i in range(30):
            fit.learn_day([(m._replace(game=game(100 + i)), margin)])
        w = fit._weight(m)
        assert 0 <= w <= 1
        if margin == 0:
            assert w == before
        else:
            assert (w - before) * margin > 0


def test_persistent_overconfidence_flattens_the_slope_and_neutral_games_have_no_intercept():
    fit = _Calibration()
    for i in range(200):
        fit.learn(2, 0, i % 2)
    assert 0 < fit.adjust(2, 0) < 2
    assert fit.adjust(0, 1) == 0
    for _ in range(100):
        fit.learn(0, 1, 1)
    assert fit.adjust(0, 1) > 0 == fit.adjust(0, 0)


def test_rejected_batch_cannot_change_the_next_forecast_or_the_learning_schedule():
    model = Blend(balanced(19), draws="never")
    expected = model.forecast(game(19))
    for bad in [
        result(19, 0),
        result(19, float("inf")),
        result(19, 1, "A", "A"),
        result(19, 1)._replace(ready=0),
        result(20, 1),
    ]:
        with pytest.raises(ValueError):
            model.learn_day([result(19, 1), bad])
        assert model.prior == 19 and model.draws == 0
        assert model.forecast(game(19)) == expected
    model.learn_day([result(19, -1)])
    assert model.components(game(20)) == Blend(balanced(20), draws="never").components(game(20))


def test_release_delay_and_no_lookahead_even_for_earlier_refits():
    last = result(2, 1)._replace(ready=5 * any_sport.DAY)
    model = Blend([*balanced(2), last])
    for day in (2, 3, 4):
        with pytest.raises(ValueError):
            model.forecast(game(day))
        with pytest.raises(ValueError):
            model.learn_day([result(day, 1)])
    assert model.prior == 3
    assert sum(model.forecast(game(5))) == pytest.approx(1)
    for past in [[], [result(0, 1)], [result(0, 0), result(1, 0)]]:
        with pytest.raises(ValueError, match="two results"):
            Blend(past).forecast(game(2))


def test_components_match_independent_controls_at_every_date_and_refit():
    from datetime import date, timedelta

    rows = [
        dict(
            date=(date(2024, 1, 1) + timedelta(days=i)).isoformat(),
            season=str(i // 50),
            home="New" if i >= 50 and i % 3 == 0 else "A",
            away="B",
            home_score=str(1 if i == 41 else 2 * (i % 2)),
            away_score="1",
        )
        for i in range(110)
    ]
    control = iter(
        zip(
            replay(rows),
            replay(rows, adaptive=True, promotion=True),
            replay(rows, adaptive=True, promotion=True, sport="soccer"),
            strict=True,
        )
    )
    model = Blend(sport="soccer", promotion=True)
    for i, row in enumerate(rows):
        item = any_sport.day_game(row["date"], row, 0)
        if i >= 20:
            triple = model.components(item.contest)
            for p, check in zip(triple, next(control), strict=True):
                assert p == check.prediction
        if i >= 2:
            model.forecast(game(30000, "C", "D"))
        model.learn_day([item])
    assert next(control, None) is None
    assert "C" not in model.counts and "D" not in model.counts


def test_forecast_order_cannot_apply_extra_season_changes_or_clock_drift():
    model = Blend(balanced(45), sport="soccer")
    near = game(46, "A", "New", "second")
    far = game(550, "B", "Newer", "third")
    first = model.components(near)
    much_later = model.components(far)
    assert model.components(near) == first
    assert model.components(far) == much_later
    model.learn_day([result(45, 3)])
    control = Blend([*balanced(45), result(45, 3)], sport="soccer")
    assert model.components(near) == control.components(near)
    assert model.components(far) == control.components(far)


def test_learning_does_not_depend_on_requesting_extra_blank_games():
    a, b = Blend(), Blend()
    for i in range(35):
        if i >= 2:
            a.forecast(game(i + 300, season="another"))
        today = [result(i, i % 3 - 1)]
        a.learn_day(today)
        b.learn_day(today)
    assert a.components(game(35)) == b.components(game(35))


def test_existing_draw_estimates_take_over_when_there_are_many_draws():
    one = Chances(0.4, 0.20, 0.4)
    m = _Match(game(150), one, one, (10, 15), 150, 0, 1, "")
    adjust = _Adjustments("soccer", "auto")
    assert adjust.forecast(m).draw > 0
    after = m._replace(prior=10000, draws=3000)
    assert 0.20 < adjust.forecast(after).draw < 0.202


def test_a_competition_can_learn_that_extra_reaction_is_unhelpful():
    model = Blend(balanced(30), sport="soccer")
    for i in range(30, 33):
        model.learn_day([result(i, 3)])
    m = model._match(game(33))
    change = model._mix._change(m)
    assert change > 0
    for _ in range(20):
        model._mix.response.learn(model._mix._trend(m), 0.6, 0)
    assert model._mix._change(m) == 0
