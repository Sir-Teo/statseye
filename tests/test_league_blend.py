"""Behavior and time cutoffs of the optional league blend."""

from dataclasses import replace
from math import erf, exp, isfinite, log, sqrt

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


@pytest.mark.parametrize("sport", SPORTS)
def test_context_preserves_draws_and_is_symmetric_and_independent_of_score_units(sport):
    for factor in (1, 0.01, 100):
        played = [
            result(0, 4 * factor, "A", "C"),
            result(1, -2 * factor, "B", "D"),
            result(2, 0, "A", "D"),
            result(3, factor, "A", "B"),
        ]
        fit = Blend(played, sport=sport, draws="allowed")
        pair = game(8)
        m = fit._match(pair)
        base = fit._mix.forecast(m._replace(margin_logit=None, experience=0, tour=None))
        p = fit.forecast(pair)
        assert p.draw == base.draw > 0
        assert p.home != base.home
        assert sum(p) == pytest.approx(1)
        assert p == pytest.approx(fit.forecast(game(8, "B", "A"))[::-1])
        if factor == 1:
            original = p
        else:
            assert p == pytest.approx(original)


def test_margin_updates_share_one_cutoff_and_carry_only_once_across_seasons():
    # Both opponents enter the date with zero strength. Two appearances add
    # two games of information to soccer's six-game prior.
    first = result(0, 3, "A", "B")
    second = result(0, -1, "A", "C")._replace(contest=replace(game(0, "A", "C"), event="other"))
    fit = Blend([second, first], sport="soccer")
    m = fit._match(game(1, "A", "B"))
    assert m.margin_logit == pytest.approx(2 * (2 / 8 + 3 / 7) / m.scale)
    future = game(90, "A", "B", "next")
    assert fit._match(future).margin_logit == pytest.approx(0.65 * m.margin_logit)
    assert fit._match(game(1, "A", "B")) == m
    assert fit.forecast(future) == Blend([first, second], sport="soccer").forecast(future)
    assert Blend(balanced(10), sport="soccer")._match(game(11, "New", "A")).margin_logit is None


def test_tour_experience_adjusts_only_the_decisive_odds_and_is_bounded():
    fit = Blend(balanced(150), sport="tennis")
    assert fit._match(game(151)).experience == 0
    for h, a, shift in [("A", "New", 0.30), ("New", "B", -0.30)]:
        m = fit._match(game(151, h, a))
        assert m.margin_logit is None and m.experience == shift
        p = fit.forecast(m.game)
        previous = fit._mix.forecast(m._replace(experience=0))
        assert p.home / p.away == pytest.approx(previous.home / previous.away * exp(shift))


def test_tour_uses_opponents_as_of_the_match_and_expires_only_at_the_requested_date():
    # C and D start their next matches at +0.175 and -0.175 respectively.
    fit = Blend(
        [result(0, 1, "C", "D"), result(1, 1, "A", "C"), result(2, 1, "B", "D")],
        sport="tennis",
    )
    before = fit._match(game(11))
    assert before.tour == pytest.approx(0.035)
    assert fit._match(game(11, "B", "A")).tour == pytest.approx(-before.tour)
    assert fit._match(game(13)).tour == 0
    assert fit._match(game(62)).tour == pytest.approx(-0.015)
    assert fit._match(game(63)).tour == 0
    assert fit._match(game(11)) == before
    assert fit._match(game(11, neutral=False)).tour is None
    assert fit._match(game(11, "A", "New")).tour is None
    # Isolate the original activity and opponent effects before confidence.
    fit._mix.profile = fit._mix.profile._replace(
        tour_confidence=False,
        opponent_gaps=False,
        tour_records=False,
        tour_field=False,
        tour_losses=False,
        tour_breaks=False,
        tour_activity=False,
        tour_balance=False,
        tour_frequency=False,
        tour_runs=False,
        tour_follow=False,
        tour_exits=False,
    )
    old = fit._mix.forecast(before._replace(tour=None))
    new = fit.forecast(before.game)
    # The two earlier opponents had Elo +0.175 and -0.175 at match time.
    assert before.opposition == pytest.approx(0.35 / 3)
    previous = fit._mix.forecast(before._replace(opposition=0))
    assert log(previous.home / previous.away) == pytest.approx(
        0.85 * log(old.home / old.away) + 0.035
    )
    assert log(new.home / new.away) == pytest.approx(
        log(previous.home / previous.away) + 0.25 * 0.35 / 3
    )
    capped = fit._mix.forecast(before._replace(tour=99, opposition=0))
    assert capped.home / capped.away == pytest.approx(old.home / old.away * exp(0.30))


def test_tour_year_preserves_match_time_ratings_and_expires_without_side_effects():
    played = [result(0, 1, "C", "D"), result(1, 1, "A", "C"), result(2, 1, "B", "D")]
    model = Blend(played, sport="tennis", draws="allowed")
    model.learn_day([result(3, 1, "D", "C")])
    at_boundary = model._match(game(366, season="second"))
    assert at_boundary.tour == 0
    assert at_boundary.opposition == pytest.approx(0.35 / 3)
    assert model._match(game(367)).opposition == pytest.approx(0.175 / 3)
    assert model._match(game(368)).opposition == 0
    assert model._match(at_boundary.game) == at_boundary
    assert model._match(game(366, "B", "A")).opposition == pytest.approx(-at_boundary.opposition)
    assert model._match(game(4, neutral=False)).opposition == 0
    assert model._match(game(4, "A", "New")).opposition == 0
    model._mix.profile = model._mix.profile._replace(
        tour_confidence=False,
        opponent_gaps=False,
        tour_records=False,
        tour_field=False,
        tour_losses=False,
        tour_breaks=False,
        tour_activity=False,
        tour_balance=False,
        tour_frequency=False,
        tour_runs=False,
        tour_follow=False,
        tour_exits=False,
    )
    no_adjustment = model._mix.forecast(at_boundary._replace(opposition=0))
    for sign in (-1, 1):
        changed = model._mix.forecast(at_boundary._replace(opposition=5 * sign))
        assert changed.draw == no_adjustment.draw > 0
        assert changed.home / changed.away == pytest.approx(
            no_adjustment.home / no_adjustment.away * exp(sign * 0.25)
        )


def test_tour_multiple_matches_on_one_date_share_a_rating_snapshot():
    one = result(0, 1, "A", "C")
    two = result(0, -1)._replace(contest=replace(game(0, "B", "C"), event="second"))
    model = Blend([one, two], sport="tennis")
    assert model._match(game(1)).tour == 0
    assert model._tour.elo["C"] == 0
    model.learn_day([result(1, 1, "C", "A")])
    assert model._match(game(2, "C", "B")).tour == pytest.approx(0.03 + 0.20 * 0.175 / 4)


def test_baseball_retains_half_the_margin_rating_after_a_long_history():
    p = Chances(0.5, 0, 0.5)
    m = _Match(game(20), p, p, (10, 10), 10000, 0, 1, "", margin_logit=1)
    adjusted = _Adjustments("baseball", "never").forecast(m)
    assert log(adjusted.home / adjusted.away) == pytest.approx(0.5 + 120 / 10400)
    assert _Adjustments("baseball", "never").forecast(m._replace(margin_logit=None)) == p


@pytest.mark.parametrize("sport,shift", [("basketball", 0.25), ("ice-hockey", 0.16)])
@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_rest_adjusts_only_decisive_odds_from_complete_earlier_dates(draws, sport, shift):
    history = [result(0, 5, "A", "C"), result(1, 2, "B", "D")]
    model = Blend(history, sport=sport, draws=draws)
    today = game(2)
    match = model._match(today)
    assert match.rest_edge == 1
    before = model._mix.forecast(match._replace(rest_edge=0))
    quick, adaptive, after = model.components(today)
    assert (quick, adaptive) == (match.quick, match.adaptive)
    assert after.draw == before.draw
    assert model.before_rest(today) == before
    assert after.home / after.away == pytest.approx(before.home / before.away * exp(shift))
    assert model.forecast(game(2, "B", "A")) == pytest.approx(after[::-1])
    assert model.forecast(game(3)) == model._mix.forecast(
        model._match(game(3))._replace(rest_edge=0)
    )
    assert model.forecast(today) == after
    model.learn_day([result(2, -6)])
    assert model.rest_edge(game(3)) == 0
    assert model.rest_edge(game(3, "D", "A")) == 1


def test_rest_needs_recent_results_for_both_sides_in_the_same_season():
    history = [result(0, 2, "A", "C"), result(1, -5, "B", "D"), result(9, 1, "E", "F")]
    model = Blend(history, sport="basketball")
    for name in ("A", "F", "New"):
        assert model.rest_edge(game(10, "E", name)) == 0
    assert model.rest_edge(game(10, "E", "B")) == -1
    assert model.rest_edge(game(10, "E", "B", "next")) == 0
    for sport in set(SPORTS) - {"basketball", "ice-hockey"}:
        assert Blend(history, sport=sport).rest_edge(game(10, "E", "B")) == 0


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
    previous = _Adjustments("soccer", "auto")
    previous.profile = previous.profile._replace(draw_balance=False)
    pooled = previous.forecast(after).draw
    assert 0.20 < pooled < 0.202
    assert adjust.forecast(after).draw == pytest.approx(pooled + (0.25 - pooled) / 44)
    later = after._replace(prior=20000, draws=6000)
    assert 0.20 < adjust.forecast(later).draw < 0.202


@pytest.mark.parametrize("draws", [0, 1, 5, 20])
def test_soccer_pools_draws_without_moving_conditional_winner_odds(draws):
    p = Chances(0.45, 0.30, 0.25)
    m = _Match(game(50), p, p, (10, 10), 50, draws, 1, "")
    model = _Adjustments("soccer", "auto")
    old = _Adjustments("soccer", "auto")
    old.profile = old.profile._replace(draw_pool=0)
    before, after = old.forecast(m), model.forecast(m)
    win = before.home / (before.home + before.away)
    target = (draws + 50) / 250 * (1 - 0.65 * (2 * win - 1) ** 2)
    share = 0.75 * min(1, draws / 5) * 0.5**0.05
    pooled = before.draw + share * (target - before.draw)
    factor = 1 - 0.65 * (2 * win - 1) ** 2
    gap = max(-0.10, min(0.10, 0.25 * factor**1.5 - pooled))
    assert after.draw == pytest.approx(pooled + gap * 0.25 * min(1, draws / 5) * 1000 / 1050)
    assert after.home / after.away == pytest.approx(before.home / before.away)
    assert sum(after) == pytest.approx(1)
    assert _Adjustments("soccer", "never").forecast(m).draw == 0
    assert _Adjustments("soccer", "allowed").forecast(m) == after


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_soccer_draw_home_adjustment_only_affects_hosted_matches_after_a_tie(mode):
    p = Chances(0.5, 0.25, 0.25)
    current = _Adjustments("soccer", mode)
    previous = _Adjustments("soccer", mode)
    previous.profile = previous.profile._replace(draw_home=False)
    m = _Match(game(30, neutral=False), p, p, (3, 3), 30, 0, 1, "")
    assert current.forecast(m) == previous.forecast(m)
    tied = m._replace(draws=6)
    neutral = tied._replace(game=game(30))
    assert current.forecast(neutral) == previous.forecast(neutral)
    before, after = previous.forecast(tied), current.forecast(tied)
    if mode == "never":
        assert after == before
    else:
        assert after.draw > before.draw
        assert after.home / after.away == pytest.approx(before.home / before.away)
        assert current.forecast(neutral) == previous.forecast(neutral)
        assert current.balance == 0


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


def test_replay_reuses_only_exact_fixtures_until_the_next_result(monkeypatch):
    model = Blend(balanced(20))
    control = Blend(balanced(20))
    calls = []
    predict = model._adaptive.forecast

    def count(contest):
        calls.append(contest)
        return predict(contest)

    monkeypatch.setattr(model._adaptive, "forecast", count)
    first = result(20, 1)
    second = result(20, -1, "C", "D")._replace(contest=replace(game(20, "C", "D"), event="two"))
    model.components(first.contest)
    # Reuse an ID with a different venue. Learning must use the corrected fixture.
    model.forecast(replace(second.contest, neutral=False))
    model.learn_day([first, second])
    assert calls == [first.contest, replace(second.contest, neutral=False), second.contest]
    control.learn_day([first, second])
    assert model.components(game(21)) == control.components(game(21))
    with pytest.raises(ValueError, match="after"):
        model.forecast(first.contest)


def test_college_schedule_uses_only_prior_venues_and_appearances():
    first = result(0, 3, "A", "B", "first", False)
    second = result(1, 1, "A", "C")
    model = Blend([first, second], sport="college-football")
    match = model._match(game(2))
    # A hosted B, who has one appearance to A’s two. C was a neutral opponent.
    assert match.football.schedule == pytest.approx(0.6 * log(3 / 2) + 1 / 7 + 1 / 6 - 0.075)
    assert match.football.weight == pytest.approx(0.7)
    reverse = model._match(game(2, "B", "A"))
    assert reverse.football.schedule == pytest.approx(-match.football.schedule)
    hosted = model._match(game(2, neutral=False))
    assert hosted.football.schedule - match.football.schedule == pytest.approx(0.7 * exp(-2 / 200))
    assert model._match(game(100, season="next")).football.weight < match.football.weight
    with pytest.raises(ValueError, match="after the last result"):
        model.learn_day([first])
    assert model._match(game(2)) == match
    assert model.forecast(game(2)) == Blend([first, second], sport="college-football").forecast(
        game(2)
    )


def test_college_revisits_idle_opponents_and_resets_only_when_results_arrive():
    first = result(0, 3, "A", "B")
    other = result(0, -3, "C", "D")._replace(contest=replace(game(0, "C", "D"), event="other"))
    model = Blend([first, other], sport="college-football")
    snapshot = model._match(game(1, "A", "D"))
    assert snapshot.football.rating == pytest.approx(0)
    assert model._match(game(1, "A", "B")).football.rating == pytest.approx(
        2.5 * 2 * (1 - 1 / 3 + 1 / 9 - 1 / 27) / 3
    )
    model.learn_day([result(1, 6, "B", "C")])
    current = model._match(game(2, "A", "D"))
    assert current.football.rating > 0
    future = model._match(game(99, "A", "D", season="next"))
    assert future.football.rating == pytest.approx(0.85 * current.football.rating)
    assert model._match(current.game) == current
    model.learn_day([result(99, 1, "X", "Y", "next")])
    assert model._football.current == 1
    assert set(model._football.opponents) == {"X", "Y"}
    assert model._football.strength["A"] == model._football.prior["A"]
    assert Blend([first, other], sport="american-football")._match(game(1)).football is None


def test_basketball_record_uses_only_returning_teams_before_rest():
    model = Blend(
        [result(0, 4, "A", "C"), result(1, -8, "B", "D")], sport="basketball", draws="allowed"
    )
    m = model._match(game(2))
    assert m.win_record == pytest.approx(2 / 3)
    assert m.rest_edge == 1
    p = model._mix.forecast(m._replace(rest_edge=0, win_record=None, workload=0))
    z = log(p.home / p.away)
    actual = model.forecast(game(2))
    assert actual.draw == p.draw
    assert log(actual.home / actual.away) == pytest.approx(
        z + 0.15 * (2 / 3 - 0.3 * z) + 0.25 + m.workload
    )
    assert model._match(game(3, "A", "New")).win_record is None
    assert model._match(game(4, "B", "A", "second")).win_record == pytest.approx(-2 / 3)
    for sign in (-1, 1):
        capped = model._mix.forecast(m._replace(rest_edge=0, win_record=2 * sign, workload=0))
        assert log(capped.home / capped.away) == pytest.approx(z + sign * 0.2)


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_basketball_week_uses_current_scale_and_expires_without_mutating_inputs(draws):
    history = [result(0, -7, "B", "D"), result(1, 1, "A", "C")]
    model = Blend(history, sport="basketball", draws=draws)
    fixture = game(7)
    match = model._match(fixture)
    # Scale is five. A's game has full weight, B's has weight 0.4.
    assert match.scale == 5
    assert match.workload == pytest.approx(-0.018)
    assert model._match(game(7, "B", "A")).workload == pytest.approx(0.018)
    before = model._mix.forecast(match._replace(workload=0))
    after = model.forecast(fixture)
    assert before.draw == after.draw
    assert log(after.home / after.away) == pytest.approx(log(before.home / before.away) - 0.018)
    for other in [game(8), game(7, season="second"), game(7, "E", "B"), game(99)]:
        assert model._match(other).workload == 0
    assert model.forecast(fixture) == after
    assert Blend(history, sport="ice-hockey")._match(fixture).workload == 0


def test_basketball_week_counts_each_game_including_zero_weight_and_caps_the_shift():
    from statseye.league_blend import _Workload

    week = _Workload()
    week.learn_day([result(0, 20, "A", "C"), result(0, -1, "B", "D"), result(0, 1, "B", "E")])
    assert week.adjustment(game(1), 10) == pytest.approx(0.06)
    assert week.adjustment(game(1), 0) == 0
    for day in range(1, 6):
        week.learn_day([result(day, 1, "B", "C")])
    assert week.adjustment(game(7), 10) == 0.15
    assert week.adjustment(game(7, "B", "A"), 10) == -0.15
    assert week.adjustment(game(8), 10) == 0


def test_basketball_record_keeps_60_games_and_splits_doubleheaders_evenly():
    one = result(0, -9, "A", "C")
    two = result(0, 3, "A", "D")._replace(contest=replace(game(0, "A", "D"), event="two"))
    games = [one, two, *(result(i, 1) for i in range(1, 60))]
    model = Blend(games, sport="basketball")
    # One slot is the average of the split doubleheader. B has 59 losses.
    assert model._match(game(60)).win_record == pytest.approx(59 / 62 + 59 / 61)
    model.learn_day([result(60, 0)])
    assert model._match(game(61)).win_record == pytest.approx(118 / 62)
    assert Blend(games, sport="baseball")._match(game(60)).win_record is None


@pytest.mark.parametrize("few", [1, 5, 10, 20, 100])
@pytest.mark.parametrize("z", [0, 0.6, 1.2, 2, 4])
def test_tennis_confidence_scales_with_the_shorter_record_and_preserves_direction(few, z):
    p = Chances(0.5, 0, 0.5)
    model = _Adjustments("tennis", "allowed")
    model.profile = model.profile._replace(tour_records=False)
    # Offset the activity model's existing 15% overlap correction so z
    # is the exact input to the new adjustment, even at the cap.
    m = _Match(game(200), p, p, (few, 100), 200, 0, 1, "", experience=z, tour=0.15 * z)
    new = model.forecast(m)
    other = model.forecast(
        m._replace(game=game(200, "B", "A"), seen=(100, few), experience=-z, tour=-0.15 * z)
    )
    assert new == pytest.approx(other[::-1])
    before = model.forecast(m._replace(tour=None))
    assert new.draw == before.draw > 0
    assert (new.home > new.away) == (before.home > before.away)
    shift = 0.12 * z * (few - 10) / (few + 10) - 0.2 * max(0, z - 1.2)
    assert log(new.home / new.away) == pytest.approx(z + max(-0.30, min(0.30, shift)))
    assert sum(new) == pytest.approx(1)


def test_tour_confidence_skips_debuts_and_non_neutral_matches():
    model = Blend([result(0, 1, "A", "C"), result(1, -1, "B", "D")], sport="tennis")
    matches = [game(2, "A", "New"), game(2, neutral=False), game(2)]
    now = [model.components(c) for c in matches]
    model._mix.profile = model._mix.profile._replace(tour_confidence=False)
    old = [model.components(c) for c in matches]
    assert old[:2] == now[:2]
    assert old[2][:2] == now[2][:2]
    assert old[2][2].home > now[2][2].home > 0.5


@pytest.mark.parametrize("seen", [(0, 0), (1, 0), (1, 10), (19, 7), (3, 20), (25, 10)])
@pytest.mark.parametrize("neutral", [False, True])
def test_american_football_margin_weight_fades_with_the_longer_record(seen, neutral):
    p = Chances(0.45, 0.1, 0.45)
    m = _Match(game(200, neutral=neutral), p, p, seen, 200, 0, 1, "", margin_logit=1)
    model = _Adjustments("american-football", "auto")
    base = model.forecast(m._replace(margin_logit=None))
    adjusted = model.forecast(m)
    assert adjusted.draw == base.draw
    z = log(base.home / base.away)
    regular = z + 0.4 * (1 - z)
    extra = 0.60 * max(0, 1 - max(seen) / 20)
    assert log(adjusted.home / adjusted.away) == pytest.approx(regular + extra * (1 - regular))
    college = _Adjustments("college-football", "auto").forecast(m)
    assert log(college.home / college.away) == pytest.approx(regular)


def test_american_football_does_not_restart_the_appearance_count_or_adjust_a_late_debut():
    fit = Blend(balanced(20), sport="american-football")
    later = fit._match(game(120, "A", "B", "second"))
    assert later.seen == (20, 20)
    assert later.margin_logit is not None
    entrant = Blend(balanced(5), sport="american-football")
    assert entrant._match(game(6, "A", "New")).margin_logit is None


@pytest.mark.parametrize("n,d", [(2, 0), (2, 1), (12, 0), (12, 5), (70, 3), (70, 32)])
def test_unknown_draw_rate_agrees_with_sequential_bayesian_updates(n, d):
    from statseye.league_blend import _unknown_draw_rate

    # Direct sequential prediction is independent of the log-gamma calculation.
    weights = [1.0] * 3
    counts = [0.4, 8.0, 20.0]
    for i in range(n):
        for k, count in enumerate(counts):
            p = count / (80 + i)
            weights[k] *= p if i < d else 1 - p
            counts[k] += int(i < d)
    rate = sum(w * a for w, a in zip(weights, counts, strict=True)) / sum(weights) / (80 + n)
    assert _unknown_draw_rate(n, d) == pytest.approx(rate, abs=1e-13)


def test_unknown_draw_rate_survives_long_runs_and_keeps_the_first_draw_possible():
    from statseye.league_blend import _unknown_draw_rate

    assert 0 < _unknown_draw_rate(100000, 0) < _unknown_draw_rate(100000, 1)
    assert _unknown_draw_rate(100000, 25000) == pytest.approx(0.25, abs=1e-4)
    assert _unknown_draw_rate(100000, 99999) < 1
    model = Blend(balanced(50))
    before = model.forecast(game(50))
    assert 0 < before.draw < Blend(balanced(50), draws="allowed").forecast(game(50)).draw
    model.learn_day([result(50, 0)])
    assert model.forecast(game(51)).draw > before.draw


@pytest.mark.parametrize("slope,share", [(-100, 0), (0, 0.5), (100, 1)])
def test_other_mixture_uses_only_previous_decisive_games_and_bounds_the_weight(slope, share):
    quick = Chances(0.2, 0.2, 0.6)
    adaptive = Chances(0.45, 0.4, 0.15)
    m = _Match(game(100), quick, adaptive, (10, 12), 100, 10, 1, "")
    fit = _Adjustments("other", "auto")
    # Place the smoothed evidence halfway between the two thresholds.
    mass = sum(0.5 ** (i / 2000) for i in range(90))
    fit.calibration.ss = 0.075 * (mass + 60) - 4
    fit.calibration.slope = slope
    target = (2 * share - 1) * log(3)
    assert fit._recalibrate(m, 0) == pytest.approx(0.2 * target, abs=1e-12)
    assert fit._recalibrate(m, 4) == pytest.approx(3.75)
    assert fit._recalibrate(m, -4) == pytest.approx(-3.75)


@pytest.mark.parametrize("games,draws", [(3, 1), (10, 0), (20, 3)])
@pytest.mark.parametrize(
    "ratio,medium,common,uniform",
    [
        (0.1, 0.2, 0.2, 0),
        (0.3, 1.7, 1.2, 0),
        (0.5, 0.2, 4.2, 0),
        (0.925, 1.7, 1.2, 0.5),
        (1, 0.2, 0.2, 1),
    ],
)
def test_other_weights_use_winning_margins_and_stop_discounts_at_first_draw(
    games, draws, ratio, medium, common, uniform
):
    from statseye.league_blend import _unknown_draw_rate

    strength = min(1, (games - draws) / 10)
    weights = [1, 1 + strength * (medium - 1), 1 + strength * (common - 1)]
    counts = [0.4, 8.0, 20.0]
    for i in range(games):
        for k, count in enumerate(counts):
            p = count / (80 + i)
            weights[k] *= p if i < draws else 1 - p
            counts[k] += int(i < draws)
    mean = sum(w * a for w, a in zip(weights, counts, strict=True)) / sum(weights) / (games + 80)
    expected = mean if draws else mean * (1 - 0.75 * strength * uniform)
    assert _unknown_draw_rate(games, draws, ratio) == pytest.approx(expected, abs=1e-13)


def test_other_draw_spacing_scales_with_decisive_margins_and_waits_for_the_next_date():
    from statseye.league_blend import _unknown_draw_rate

    forecasts = []
    for factor in (1, 0.01, 100):
        model = Blend(result(i, x * factor) for i, x in enumerate([1, 0, -2, 0]))
        match = model._match(game(4))
        assert match.step == factor
        assert match.scale == pytest.approx(factor * (5 / 4) ** 0.5)
        # Equal matchup, with prior balance normalized out.
        model._mix.balance = model._mix.games
        rate = _unknown_draw_rate(4, 2, (2 / 5) ** 0.5)
        prior = Chances(0.5, 0, 0.5)
        m = match._replace(quick=prior, adaptive=prior)
        base = 32 * rate / 34
        expected = base + 8 / 34 * (erf(1 / sqrt(10)) - base)
        assert model._mix._draw(m, 0.5) == pytest.approx(expected)
        before = model.forecast(game(4))
        model.forecast(game(20, season="later"))
        assert model.forecast(game(4)) == before
        forecasts.append(before)
        model.learn_day([result(4, 0.1 * factor)])
        assert match.step == factor
        assert model._match(game(5)).step == 0.1 * factor
    for p in forecasts[1:]:
        assert p == pytest.approx(forecasts[0])


@pytest.mark.parametrize("draws,step,gap", [(1, 1, 0.20), (35, 0.01, -0.20)])
def test_other_draw_width_caps_the_gap_and_discounts_rare_draws(draws, step, gap):
    from statseye.league_blend import _Recent

    p = Chances(0.3, 0.4, 0.3)
    m = _Match(game(50), p, p, (20, 20), 50, draws, 1, "", step=step)
    previous = _Adjustments("other", "auto")
    previous.profile = previous.profile._replace(draw_width=False)
    base = previous._draw(m, 0.5)
    share = min(1, 10 * draws / m.prior)
    expected = base + share * 8 / (32 + draws) * gap
    mix = _Adjustments("other", "auto")
    assert mix._draw(m, 0.5) == pytest.approx(expected)
    for signal in (-5, 5):
        mix.recent["A"] = _Recent(game(49).at, "first", signal)
        reduced = mix._draw(m, 0.5)
        assert 0 < reduced < expected
        assert reduced == pytest.approx(expected - share * 0.05 * base)
        assert mix._draw(m._replace(game=game(50, "B", "A")), 0.5) == reduced
        assert mix._draw(m._replace(game=game(100)), 0.5) == pytest.approx(expected)
        assert mix._draw(m._replace(game=game(50, season="next")), 0.5) == pytest.approx(expected)


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_college_confidence_uses_only_earlier_seasons_for_the_quick_weight(draws):
    model = Blend(balanced(12), sport="college-football", draws=draws)

    def check(c, earlier):
        from copy import copy

        match = model._match(c)
        # Share exactly the same calibration and ratings.
        previous = copy(model._mix)
        previous.profile = previous.profile._replace(college_mix=False)
        old = previous.forecast(match)
        new = model.forecast(c)
        s = 400 / (400 + earlier)
        assert match.football.short == s
        n = min(match.seen)
        z = log(old.home / old.away)
        q = log(match.quick.home / match.quick.away)
        shift = 0.15 * s * z + 0.4 * (1 - s) * n / (n + 6) * (q - z)
        assert new.draw == old.draw
        assert log(new.home / new.away) == pytest.approx(z + max(-0.4, min(0.4, shift)))

    check(game(12), 0)
    check(game(35, season="next"), 12)
    check(game(13), 0)
    model.learn_day([result(14, 2, "A", "C", "next")])
    check(game(15, season="next"), 12)
    check(game(15, "A", "New", "next"), 12)


@pytest.mark.parametrize("sign", [-1, 1])
def test_college_mix_caps_confidence_and_limits_the_effect_of_an_extreme_quick(sign):
    from statseye.football_ratings import FootballOdds

    model = _Adjustments("college-football", "allowed")
    quick = Chances(1, 0, 0) if sign > 0 else Chances(0, 0, 1)
    a = Chances(0.5, 0, 0.5)
    # Give the rating all the weight to make the pre-adjustment log odds exact.
    football = FootballOdds(4 * sign, 1, 0, short=1)
    m = _Match(game(1), quick, a, (1, 20), 400, 0, 1, "", football=football)
    p = model.forecast(m)
    assert log(p.home / p.away) == pytest.approx(4.4 * sign)
    mixed = model.forecast(m._replace(football=FootballOdds(0, 1, 0, short=0.5)))
    assert log(mixed.home / mixed.away) == pytest.approx(sign * 0.2 * log(199) / 7)
    assert mixed.draw == p.draw


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_basketball_totals_learn_from_the_uncorrected_pregame_probabilities(draws):
    prior = [result(0, 4, "A", "C"), result(1, -8, "B", "D")]
    model = Blend(prior, sport="basketball", draws=draws)
    total = 0
    for i, margin in enumerate([1, 30, -2, -10], 2):
        fixture = game(i)
        match = model._match(fixture)
        assert match.surprise == pytest.approx(0.02 * total)
        expected = model._mix.forecast(match._replace(surprise=0))
        current = model.forecast(fixture)
        assert current.draw == expected.draw
        assert log(current.home / current.away) == pytest.approx(
            log(expected.home / expected.away) + match.surprise
        )
        scaled = max(-1, min(1, 2 * margin / match.scale))
        total = 0.975 * total + scaled - (expected.home - expected.away)
        model.learn_day([result(i, margin)])
    assert model._match(game(7, "B", "A")).surprise == pytest.approx(-0.02 * total)
    assert model._match(game(80, season="second")).surprise == 0
    assert model._match(game(7, "A", "New")).surprise == 0
    assert model._match(game(7)).surprise == pytest.approx(0.02 * total)
    assert Blend(prior, sport="ice-hockey")._form is None


def test_basketball_form_uses_one_cutoff_per_day_and_keeps_the_rest_comparison():
    prior = [result(0, 3, "A", "D"), result(1, 3, "B", "C"), result(2, 1, "A", "B")]
    model = Blend(prior, sport="basketball")
    day = [result(3, 1, "A", "C"), result(3, -4, "A", "D")]
    old = model._form.totals["A"][1]
    errors = []
    for g in day:
        match = model._match(g.contest)
        p = model._mix.forecast(match._replace(surprise=0))
        errors.append(max(-1, min(1, 2 * g.margin / match.scale)) - (p.home - p.away))
    model.learn_day(day)
    assert model._form.totals["A"][1] == pytest.approx(0.975**2 * old + sum(errors))
    fixture = game(4)
    assert model._match(fixture).surprise
    assert model.forecast(fixture) == Blend(prior + day[::-1], sport="basketball").forecast(fixture)
    before = model.before_rest(fixture)
    after = model.forecast(fixture)
    assert log(after.home / after.away) == pytest.approx(log(before.home / before.away) - 0.25)
    model._form.totals["A"] = ("first", 35)
    assert model._match(game(5)).surprise == 0.20
    assert model._match(game(5, "B", "A")).surprise == -0.20


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_tennis_gaps_are_fixed_when_the_opponent_is_faced_and_expire_after_a_year(draws):
    games = [
        result(0, 1, "C", "E"),
        result(1, 1, "A", "C"),
        result(2, -1, "B", "D"),
        result(3, 1, "D", "C"),
    ]
    model = Blend(games, sport="tennis", draws=draws)
    model._mix.profile = model._mix.profile._replace(
        tour_records=False,
        tour_field=False,
        tour_losses=False,
        tour_breaks=False,
        tour_activity=False,
        tour_balance=False,
        tour_frequency=False,
        tour_runs=False,
        tour_follow=False,
        tour_exits=False,
    )
    m = model._match(game(4))
    # C had played one day earlier. D had no recorded matches then.
    assert m.opponent_gap == pytest.approx((1 - 1 / 60) / 3)
    assert model._match(game(4, "B", "A")).opponent_gap == -m.opponent_gap
    assert model._match(game(4, "A", "New")).opponent_gap == 0
    assert model._match(game(4, neutral=False)).opponent_gap == 0
    assert model._match(game(366, season="next")).opponent_gap == m.opponent_gap
    assert model._match(game(367)).opponent_gap == pytest.approx(1 / 3)
    assert model._match(game(368)).opponent_gap == 0
    assert model._match(game(4)) == m
    p = model.forecast(m.game)
    base = model._mix.forecast(m._replace(opponent_gap=0))
    z = log(base.home / base.away)
    assert log(p.home / p.away) == pytest.approx(z + 0.15 * m.opponent_gap * min(1, abs(z) / 0.30))
    assert p.home > base.home and p.draw == base.draw
    assert p == pytest.approx(model.forecast(game(4, "B", "A"))[::-1])


def test_tennis_field_distinguishes_first_appearances_from_long_breaks():
    today = [result(400, 1, "A", "C"), result(400, -1, "B", "D"), result(400, 1, "D", "E")]
    for games in (today, today[::-1]):
        model = Blend([result(0, 1, "C", "X"), *games], sport="tennis")
        m = model._match(game(401))
        # C has been away for over a year. Both of D's matches count as firsts.
        assert m.opponent_gap == 0
        assert m.opponent_debut == pytest.approx(1 / 3)
        assert model._match(game(401, "B", "A")).opponent_debut == -m.opponent_debut
        assert model._match(game(401, neutral=False)).opponent_debut == 0
        assert model._match(game(401, "New", "B")).opponent_debut == 0
        assert model._match(game(766)).opponent_debut == 0
        assert model._match(game(765, season="next")).opponent_debut == m.opponent_debut
        model.learn_day([result(401, -1, "B", "D")])
        assert model._match(game(402)).opponent_debut == 1 / 4


def test_tennis_opponent_gaps_use_a_shared_date_snapshot_and_cap_at_sixty_days():
    same_day = [result(63, 1, "B", "C"), result(63, -1, "A", "C")]
    for today in (same_day, same_day[::-1]):
        model = Blend([result(0, 1, "C", "D"), *today], sport="tennis")
        assert model._match(game(64)).opponent_gap == 0
        model.learn_day([result(64, 1, "A", "D")])
        # C and D each had gaps of at least sixty days at the earlier meetings.
        assert model._match(game(65)).opponent_gap == pytest.approx(1 / 3 - 2 / 4)


@pytest.mark.parametrize("draw", [0.0, 0.35])
@pytest.mark.parametrize("home", [0.49, 0.5, 0.51, 0.9])
@pytest.mark.parametrize("feature", ["opponent_gap", "opponent_debut", "tour_breaks"])
def test_tennis_opponent_shifts_preserve_favorites_near_even_odds_and_with_draws(
    monkeypatch, draw, home, feature
):
    model = _Adjustments("tennis", "auto")
    monkeypatch.setattr(model, "_draw", lambda *args: draw)
    p = Chances(home, 0, 1 - home)
    m = _Match(game(3), p, p, (10, 10), 100, 0, 1, "", tour=0.0)
    base = model.forecast(m)
    for gap in (-1, 1):
        after = model.forecast(m._replace(**{feature: gap}))
        assert [v == max(base) for v in base] == [v == max(after) for v in after]
        assert base.draw == after.draw
        if draw >= 1 / 3 or home == 0.5:
            assert base == after
        else:
            z = log(base.home / base.away)
            assert log(after.home / after.away) - z == pytest.approx(gap * min(0.15, abs(z) / 2))


@pytest.mark.parametrize("draw", [0, 0.12, 1 / 3])
@pytest.mark.parametrize("seen", [(1, 3), (20, 4), (5, 30)])
@pytest.mark.parametrize("home", [0.49, 0.5, 0.56, 0.95])
def test_tennis_short_records_use_both_counts_and_preserve_favorites(monkeypatch, draw, seen, home):
    model = _Adjustments("tennis", "auto")
    monkeypatch.setattr(model, "_draw", lambda *args: draw)
    p = Chances(home, 0, 1 - home)
    m = _Match(game(100), p, p, seen, 100, 0, 1, "", tour=0.0)
    after = model.forecast(m)
    reverse = Chances(p.away, 0, p.home)
    swapped = m._replace(game=game(100, "B", "A"), seen=seen[::-1], quick=reverse, adaptive=reverse)
    assert after == pytest.approx(model.forecast(swapped)[::-1])
    model.profile = model.profile._replace(tour_records=False)
    base = model.forecast(m)
    assert base.draw == after.draw
    assert [v == max(base) for v in base] == [v == max(after) for v in after]
    if min(seen) >= 5 or draw >= 1 / 3 or base.home == base.away:
        assert base == after
    else:
        z = log(base.home / base.away)
        h, a = seen
        target = (h - a) / (1 + h + a)
        weight = 0.15 * min(1, max(seen) / 10) * min(1, abs(z) / 0.30)
        assert log(after.home / after.away) == pytest.approx(
            z + weight * max(-1, min(1, target - z))
        )


@pytest.mark.parametrize("draw_mode", ["auto", "allowed", "never"])
@pytest.mark.parametrize("margin", [-4, -0.15, 0, 0.15, 1, 4])
def test_soccer_final_odds_use_the_margin_rating_and_preserve_favorites(draw_mode, margin):
    current = _Adjustments("soccer", draw_mode)
    # Isolate v22 draw calibration before the v23 winner adjustment.
    current.profile = current.profile._replace(soccer_history=False)
    previous = _Adjustments("soccer", draw_mode)
    previous.profile = current.profile._replace(draw_odds=False)
    p = Chances(0.375, 0.25, 0.375)
    m = _Match(game(30, neutral=False), p, p, (3, 5), 30, 6, 1, "", margin_logit=margin)
    base, adjusted = previous.forecast(m), current.forecast(m)
    assert adjusted.home * base.away == pytest.approx(base.home * adjusted.away)
    assert [v == max(base) for v in base] == [v == max(adjusted) for v in adjusted]
    if draw_mode == "never" or base.home == base.away:
        assert adjusted == base
    else:
        home = base.home / (1 - base.draw)
        target = 1.2 * home * (1 - home)
        weight = 0.15 * min(1, 10 * abs(home - 0.5))
        delta = max(-0.025, min(0.025, weight * (target - base.draw)))
        assert adjusted.draw == pytest.approx(base.draw + delta)
        assert adjusted != base
    for skip in (m._replace(seen=(0, 5)), m._replace(game=game(30)), m._replace(draws=0)):
        assert current.forecast(skip) == previous.forecast(skip)


@pytest.mark.parametrize("draw", [0.01, 0.32, 1 / 3, 0.45])
def test_soccer_draw_shift_is_bounded_and_protects_draw_favorites(monkeypatch, draw):
    model = _Adjustments("soccer", "auto")
    monkeypatch.setattr(model, "_draw", lambda *_: draw)
    p = Chances(0.6 if draw < 0.1 else 0.99, 0, 0.4 if draw < 0.1 else 0.01)
    m = _Match(game(100, neutral=False), p, p, (8, 8), 100, 20, 1, "")
    after = model.forecast(m)
    if draw >= 1 / 3:
        assert after.draw == draw
    else:
        assert after.draw == pytest.approx(draw + (0.025 if draw < 0.1 else -0.025))


@pytest.mark.parametrize("prior,seen", [(12, (1, 3)), (400, (3, 12)), (4000, (90, 30))])
def test_soccer_conditional_win_odds_follow_team_and_league_history(prior, seen):
    model = _Adjustments("soccer", "auto")
    previous = _Adjustments("soccer", "auto")
    previous.profile = previous.profile._replace(soccer_history=False)
    q = Chances(0.3, 0.1, 0.6)
    a = Chances(0.6, 0.2, 0.2)
    m = _Match(game(prior, neutral=False), q, a, seen, prior, prior // 4, 1, "", margin_logit=0.2)
    p = previous.forecast(m)
    adjusted = model.forecast(m)
    assert adjusted.draw == p.draw
    early = (3 * log(3) + min(seen) * 0.2) / (3 + min(seen))
    target = (400 * early + prior * log(1.5) / 2) / (400 + prior)
    assert log(adjusted.home / adjusted.away) == pytest.approx(
        0.85 * log(p.home / p.away) + 0.15 * target
    )
    for skipped in [m._replace(seen=(1, 0)), m._replace(margin_logit=None)]:
        assert model.forecast(skipped) == previous.forecast(skipped)


@pytest.mark.parametrize("direction", [-1, 1])
def test_soccer_history_caps_the_log_odds_shift_even_at_extreme_input_probabilities(direction):
    current = _Adjustments("soccer", "never")
    previous = _Adjustments("soccer", "never")
    previous.profile = previous.profile._replace(soccer_history=False)
    q = Chances(0.5, 0, 0.5)
    a = Chances(1, 0, 0) if direction == 1 else Chances(0, 0, 1)
    m = _Match(game(10), q, a, (1, 2), 10, 0, 1, "", margin_logit=0.0)
    before, after = previous.forecast(m), current.forecast(m)
    assert after.draw == before.draw == 0
    assert log(after.home / after.away) - log(before.home / before.away) == pytest.approx(
        direction * 0.25
    )


@pytest.mark.parametrize("prior", [60, 61, 70, 2000])
@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_hockey_split_uses_only_long_histories_without_a_draw(prior, mode):
    current = _Adjustments("ice-hockey", mode)
    previous = _Adjustments("ice-hockey", mode)
    previous.profile = previous.profile._replace(hockey_split=False)
    p = Chances(0.7, 0, 0.3)
    m = _Match(game(prior, neutral=False), p, p, (10, 8), prior, 0, 1, "", rest_edge=1)
    before, after = previous.forecast(m), current.forecast(m)
    for skip in [m._replace(draws=1), m._replace(seen=(0, 8)), m._replace(seen=(10, 0))]:
        assert current.forecast(skip) == previous.forecast(skip)
    if mode != "auto" or prior <= 60:
        assert after == before
        return
    fraction = 0.1 + 0.9 * 0.5 ** ((prior - 60) / 10)
    assert 0 < after.draw < before.draw
    assert after.draw == pytest.approx(before.draw * fraction)
    assert sum(after) == pytest.approx(1)
    assert after.home - after.away == pytest.approx(before.home - before.away)
    assert after.home > before.home and after.away > before.away
    tied = Chances(0.5, 0, 0.5)
    even = current.forecast(m._replace(game=game(prior), quick=tied, adaptive=tied, rest_edge=0))
    assert even.home == even.away > even.draw


def test_hockey_first_draw_ends_the_adjustment_even_across_season_boundaries():
    model = Blend(balanced(70), sport="ice-hockey")
    previous = Blend(balanced(70), sport="ice-hockey")
    previous._mix.profile = previous._mix.profile._replace(hockey_split=False)
    today = game(70, season="second")
    assert model.forecast(today).draw == pytest.approx(0.55 * previous.forecast(today).draw)
    for fit in (model, previous):
        fit.learn_day([result(70, 0, "A", "B", "second")])
    for day, season in [(71, "second"), (100, "third")]:
        upcoming = game(day, season=season)
        assert model.components(upcoming) == previous.components(upcoming)


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_baseball_records_roll_only_on_learning_a_season_and_preserve_draws(mode):
    model = Blend([result(0, 3), result(1, 1)], sport="baseball", draws=mode)
    today = game(2)
    before = model._match(today)
    assert before.baseball_target == pytest.approx(8 / 62)
    assert model._match(game(2, "A", "new")).baseball_target is None
    opening = model._match(game(3, "B", "A", "second", False))
    assert opening.baseball_target == pytest.approx(0.16 - 8 / 182)
    assert model._match(today) == before
    old = model._mix.forecast(before._replace(baseball_target=None))
    new = model.forecast(today)
    assert new.draw == old.draw
    assert new.home != old.home
    assert abs(log(new.home / new.away) - log(old.home / old.away)) <= 0.20 + 1e-12
    model.learn_day([result(3, -1, "A", "B", "second", False)])
    assert model._match(game(4, "A", "B", "second")).baseball_target == pytest.approx(
        4 * (2 / 3 - 1.08) / (61 + 2 / 3)
    )
    assert model._match(game(5, "A", "B", "third")).baseball_target == pytest.approx(
        -4 * 1.08 / 181
    )


def test_baseball_records_keep_tied_favorites_and_limit_even_extreme_corrections():
    from statseye.league_blend import _BaseballRecords

    for p in (Chances(0.4, 0.2, 0.4), Chances(0.4, 0.4, 0.2), Chances(0.2, 0.4, 0.4)):
        for target in (5, -5):
            assert _BaseballRecords.adjust(p, target) == p
    for p in (Chances(0.51, 0, 0.49), Chances(0.90, 0, 0.10)):
        new = _BaseballRecords.adjust(p, -5)
        z = log(p.home / p.away)
        assert log(new.home / new.away) == pytest.approx(z - min(0.20, z / 2))


@pytest.mark.parametrize("margin", [-3.0, 0.0, 3.0])
@pytest.mark.parametrize("draws", [0, 1, 12])
def test_afl_automatic_draw_uses_the_final_odds_and_a_four_draw_prior(margin, draws):
    p = Chances(0.48, 0.04, 0.48)
    m = _Match(game(100), p, p, (12, 10), 100, draws, 3, "", margin_logit=margin)
    model = _Adjustments("australian-football", "auto")
    old = _Adjustments("australian-football", "allowed")
    before, after = old.forecast(m), model.forecast(m)
    # Initial odds are even. The margin adjustment only affects the second estimate.
    win = before.home / (before.home + before.away)
    pooled = (32 * (draws + 4) / 500 + draws * 0.04) / (32 + draws)
    assert after.draw == pytest.approx(0.75 * pooled + 0.25 * 0.012 * 4 * win * (1 - win))
    assert after.home * before.away == pytest.approx(after.away * before.home)
    assert [x == max(before) for x in before] == [x == max(after) for x in after]
    assert sum(after) == pytest.approx(1.0)
    assert old.forecast(m).draw == pytest.approx(
        (32 * (draws + 0.32) / 132 + draws * 0.04) / (32 + draws)
    )


def test_afl_draw_odds_leave_debuts_draw_favorites_and_explicit_modes_unchanged():
    p = Chances(0.1, 0.8, 0.1)
    model = _Adjustments("australian-football", "auto")
    allowed = _Adjustments("australian-football", "allowed")
    m = _Match(game(100), p, p, (5, 5), 100, 70, 1, "")
    assert allowed.forecast(m).draw > 1 / 3
    assert model.forecast(m) == allowed.forecast(m)
    for seen in ((0, 4), (4, 0), (0, 0)):
        debut = m._replace(seen=seen, draws=0)
        assert model.forecast(debut) == allowed.forecast(debut)
        assert model.forecast(debut).draw == pytest.approx(0.32 / 132)
    assert _Adjustments("australian-football", "never").forecast(m._replace(draws=0)).draw == 0


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
@pytest.mark.parametrize("ties", [0, 1, 30])
def test_hockey_draw_target_uses_final_odds_without_changing_winner_or_favorite(mode, ties):
    current = _Adjustments("ice-hockey", mode)
    previous = _Adjustments("ice-hockey", mode)
    previous.profile = previous.profile._replace(hockey_odds=False)
    p = Chances(0.6, 0.1, 0.3)
    m = _Match(game(200), p, p, (10, 8), 200, ties, 1, "", rest_edge=1, margin_logit=-1)
    before, after = previous.forecast(m), current.forecast(m)
    for seen in [(0, 8), (10, 0)]:
        debut = m._replace(seen=seen)
        assert current.forecast(debut) == previous.forecast(debut)
    if mode != "auto" or not ties:
        assert before == after
        return
    win = before.home / (1 - before.draw)
    target = 0.16 * (1 - 0.65 * (2 * win - 1) ** 2)
    weight = 0.4 * min(1, ties / 20) * 400 / 600
    assert after.draw == pytest.approx(before.draw + weight * (target - before.draw))
    assert after.draw != before.draw
    assert sum(after) == pytest.approx(1)
    assert after.home / after.away == pytest.approx(before.home / before.away)
    assert after.index(max(after)) == before.index(max(before))
    assert current.forecast(m._replace(rest_edge=0)).draw != after.draw


@pytest.mark.parametrize("draw", [1 / 3, 0.5])
def test_hockey_draw_adjustment_protects_draw_favorites_and_ties(monkeypatch, draw):
    current = _Adjustments("ice-hockey", "auto")
    p = Chances(0.5, 0, 0.5)
    m = _Match(game(40), p, p, (10, 8), 40, 14, 1, "")
    monkeypatch.setattr(current, "_draw", lambda *_: draw)
    after = current.forecast(m)
    assert after.draw == draw
    assert after.home == after.away


@pytest.mark.parametrize("age,weight", [(28, 1), (29, 0.75), (30, 0.5), (31, 0.25), (32, 0)])
def test_afl_month_reduces_decisive_odds_after_a_busier_schedule(age, weight):
    season = [result(0, 1, "A", "C"), result(21, 0, "A", "B")]
    model = Blend(season, sport="australian-football")
    # Issue a distant fixture first. Only learning can expire A's older game.
    assert model._match(game(90)).afl_load == 0
    m = model._match(game(age))
    assert m.afl_load == pytest.approx(-0.15 * weight)
    old = model._mix.forecast(m._replace(afl_load=0))
    after = model.forecast(m.game)
    assert after.draw == old.draw > 0
    assert after.home / after.away == pytest.approx(old.home / old.away * exp(-0.15 * weight))
    assert model.forecast(game(age, "B", "A")) == pytest.approx(after[::-1])


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_afl_month_requires_recent_games_this_season_and_automatic_draws(mode):
    games = [result(0, 1, "A", "C"), result(1, 2, "A", "D"), result(10, -1)]
    model = Blend(games, sport="australian-football", draws=mode)
    assert model._match(game(21)).afl_load == (-0.15 if mode == "auto" else 0)
    assert model._match(game(21, "A", "New")).afl_load == 0
    assert model._match(game(22)).afl_load == 0
    model.learn_day([result(11, 1, "A", "C")])
    assert model._match(game(22)).afl_load == 0  # Only A played in the last 11 days.
    model.learn_day([result(12, -1, "A", "B", "next")])
    assert model._match(game(13, "A", "B", "next")).afl_load == 0


def test_afl_month_counts_every_game_on_a_date_and_expires_only_old_games():
    same_day = [result(1, 1, "A", "B"), result(1, -1, "A", "C")]
    for today in (same_day, same_day[::-1]):
        model = Blend([*today, result(22, 1)], sport="australian-football")
        assert model._match(game(32)).afl_load == -0.15 / 4
        model.learn_day([result(33, 1, "A", "B")])
        assert model._match(game(34)).afl_load == 0


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_basketball_gaps_use_pregame_odds_without_altering_form_or_draws(draws):
    model = Blend(
        [result(0, 5, "A", "C"), result(1, -3, "B", "D")], sport="basketball", draws=draws
    )
    expected = {}
    for g in [
        result(2, 8, "A", "B"),
        result(3, 6, "A", "C"),
        result(4, -7, "A", "B"),
        result(5, 2, "A", "D"),
    ]:
        m = model._match(g.contest)
        old = model._mix.forecast(m._replace(basketball_gap=0))
        issued = model.forecast(g.contest)
        assert issued.draw == old.draw
        home, away = any_sport.names(g.contest)
        gap = expected[away] - expected[home] if away in expected else 0
        assert m.basketball_gap == pytest.approx(0.01 * gap)
        assert log(issued.home / issued.away) == pytest.approx(
            log(old.home / old.away) + 0.01 * gap
        )
        for name in (home, away):
            expected[name] = expected.get(name, 0) + abs(old.home - old.away)
        model.learn_day([g])
    shift = model._match(game(6)).basketball_gap
    assert shift < 0
    assert model._match(game(6, "New", "B")).basketball_gap == 0
    assert model._match(game(9, season="next")).basketball_gap == 0
    assert model._match(game(6, "B", "A")).basketball_gap == -shift
    model._gaps.totals["A"] = ("first", 50)
    assert model._match(game(7)).basketball_gap == -0.15
    assert model._match(game(7, "B", "A")).basketball_gap == 0.15


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_tennis_return_after_loss_expires_and_preserves_draws_and_neutral_symmetry(draws):
    model = Blend(
        [result(0, 1, "A", "C"), result(1, 1, "B", "D"), result(4, -1, "A", "E")],
        sport="tennis",
        draws=draws,
    )
    model._mix.profile = model._mix.profile._replace(
        tour_frequency=False, tour_runs=False, tour_follow=False, tour_exits=False
    )
    # A won exactly seven days ago and lost three days ago.
    assert model._match(game(7)).tour_loss_edge == 0
    m = model._match(game(8, season="second"))
    assert m.tour_loss_edge == -1
    assert model._match(game(9)).tour_loss_edge == 0
    assert model._match(game(8, neutral=False)).tour_loss_edge == 0
    assert model._match(game(8, "A", "New")).tour_loss_edge == 0
    assert model._match(game(8, "B", "A")).tour_loss_edge == 1
    assert model._match(m.game) == m
    base = model._mix.forecast(m._replace(tour_loss_edge=0, tour_balance=0))
    penalty = model._mix.forecast(m._replace(tour_balance=0))
    z = log(base.home / base.away) - 0.40
    assert log(penalty.home / penalty.away) == pytest.approx(z)
    after = model.forecast(m.game)
    assert after.draw == penalty.draw == base.draw
    # B's one win adds confidence in the favorite after the penalty.
    assert z < -0.30
    assert log(after.home / after.away) == pytest.approx(z - 0.10 / 5)
    assert after == pytest.approx(model.forecast(game(8, "B", "A", "second"))[::-1])


@pytest.mark.parametrize("margin", [0, 1])
def test_tennis_loss_check_uses_all_results_on_a_busy_date(margin):
    day = [result(5, margin, "A", "C"), result(5, -1, "A", "D"), result(5, -1, "B", "E")]
    for order in (day, day[::-1]):
        model = Blend(order, sport="tennis", draws="allowed")
        assert model._match(game(6)).tour_loss_edge == 1
        model.learn_day([result(9, -1, "A", "C"), result(9, -1, "B", "D")])
        assert model._match(game(12)).tour_loss_edge == 1
        # At day 13 the non-loss expires and both players qualify.
        assert model._match(game(13)).tour_loss_edge == 0
        assert all(model._tour.recent_loss(t, 13 * any_sport.DAY) for t in ("A", "B"))


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_college_home_reduction_uses_the_current_season_and_final_decisive_odds(draws):
    games = [
        result(0, 4, "C", "A", "old", False),
        result(1, -2, "D", "B", "old", False),
        result(2, 7, "A", "C", "first", False),
        result(3, -1, "B", "D", "first", False),
        result(4, 1, "E", "F", "first", True),
    ]
    model = Blend(games, sport="college-football", draws=draws)

    def check(fixture, amount):
        m = model._match(fixture)
        assert m.football.home_reduction == amount
        before = model._mix.forecast(m._replace(football=m.football._replace(home_reduction=0.0)))
        after = model.forecast(fixture)
        assert before.draw == after.draw
        assert log(after.home / after.away) == pytest.approx(
            log(before.home / before.away) - amount
        )
        assert model.forecast(fixture) == after

    check(game(5, "A", "B", neutral=False), 0.40)
    check(game(5, "A", "E", neutral=False), 0.25)
    check(game(5, "D", "A", neutral=False), 0.25)
    check(game(5, "A", "New", neutral=False), 0)
    check(game(5, "B", "A"), 0)
    check(game(6, "A", "B", "next", False), 0)
    check(game(5, "A", "B", neutral=False), 0.40)
    model.learn_day([result(5, 3, "B", "A", "first", False)])
    check(game(6, "A", "B", neutral=False), 0.25)
    model.learn_day([result(6, 2, "B", "D", "first", True)])
    check(game(7, "A", "B", neutral=False), 0)
    model.learn_day([result(7, -2, "A", "B", "next", False)])
    check(game(8, "B", "A", "next", False), 0.25)


@pytest.mark.parametrize("draws", ["never", "auto", "allowed"])
def test_nfl_confidence_uses_only_prior_seasons_for_quick_and_current_margins_for_strength(draws):
    played = [
        result(1, 7, "A", "B"),
        result(2, -5, "A", "C"),
        result(3, 9, "A", "D", "second"),
        result(3, -6, "B", "C", "second"),
        result(4, 1, "D", "A", "second"),
    ]
    model = Blend(played, sport="american-football", draws=draws)
    for neutral in (True, False):
        c = game(5, "A", "B", "second", neutral)
        m = model._match(c)
        assert m.seen == (4, 2)
        season = 2 * (8 / 6 + 6 / 5) / m.scale + (0 if neutral else 0.30)
        q = log(m.quick.home / m.quick.away)
        assert m.nfl_target == pytest.approx((1, (16 * season + q) / 17))
        p = model._mix.forecast(m._replace(nfl_target=None))
        z = log(p.home / p.away)
        assert z > 0
        shift = 0.15 / 5 * (m.nfl_target[1] - z) * min(1, z / 0.40)
        after = model.forecast(c)
        assert after.draw == p.draw
        assert log(after.home / after.away) == pytest.approx(z + shift)
        assert model._mix.forecast(m._replace(nfl_target=(1, -1))) == p
        assert model._mix.forecast(m._replace(nfl_target=(1, 0))) == p
    assert model._match(game(6, "A", "B", "third")).nfl_target is None
    assert model._match(game(5, "A", "New", "second")).nfl_target is None
    assert model._match(game(5, "A", "B", "second")).nfl_target is not None


def test_nfl_confidence_cannot_reverse_a_close_favorite_or_move_log_odds_over_its_cap():
    model = Blend(balanced(12), sport="american-football")
    m = model._match(game(14, neutral=False))
    for home in (0.49, 0.51, 0.1, 0.9):
        q = Chances(home, 0, 1 - home)
        fixture = m._replace(quick=q, adaptive=q, margin_logit=None, nfl_target=None, monday_wins=0)
        before = model._mix.forecast(fixture)
        z = log(before.home / before.away)
        after = model._mix.forecast(fixture._replace(nfl_target=(12, 100 if z > 0 else -100)))
        shifted = log(after.home / after.away)
        assert z * shifted > 0
        assert abs(shifted - z) == pytest.approx(min(0.30, 0.75 * abs(z)))
        assert after.draw == before.draw


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_monday_wins_share_a_split_date_and_expire_by_game_and_season(draws):
    # Day 4 is Monday. A wins one of two games, including an away win.
    first = [result(4, -3, "C", "A"), result(4, -1, "A", "B")]
    for batch in (first, first[::-1]):
        model = Blend(batch, sport="american-football", draws=draws)
        model.learn_day([result(5, 4, "A", "D")])
        model.learn_day([result(6, 1, "A", "D")])
        match = game(7)
        diff = -0.5 if draws == "auto" else 0.0
        assert model._match(match).monday_wins == diff
        assert model._match(game(7, "B", "A")).monday_wins == -diff
        assert model._match(game(7, "B", "New")).monday_wins == 0
        assert model._match(game(7, "B", "A", "next")).monday_wins == 0
        assert model.forecast(match) == pytest.approx(model.forecast(game(7, "B", "A"))[::-1])
        model.learn_day([result(7, 3, "A", "D")])
        assert model._match(game(8)).monday_wins == 2 * diff


def test_monday_wins_adjust_final_nfl_odds_and_preserve_close_favorites():
    model = Blend([result(i, 2) for i in (4, 11, 18)], sport="american-football")
    m = model._match(game(19))
    assert m.monday_wins == 3
    for home in (0.1, 0.49, 0.5, 0.51, 0.9):
        q = Chances(home, 0, 1 - home)
        fixture = m._replace(quick=q, adaptive=q, margin_logit=None, nfl_target=None)
        before = model._mix.forecast(fixture._replace(monday_wins=0))
        after = model._mix.forecast(fixture)
        z = log(before.home / before.away)
        assert log(after.home / after.away) == pytest.approx(z + 0.15 * min(1, abs(z) / 0.4))
        assert after.draw == before.draw
        assert (after.home > after.away) == (before.home > before.away)
        assert (after.home == after.away) == (before.home == before.away)
    model.learn_day([result(25, 0)])
    assert model._match(game(26)).monday_wins == 2


@pytest.mark.parametrize("n,shift", [(30, 0), (40, 0.05), (70, 0.20), (80, 0.20)])
def test_basketball_standings_adjust_only_the_decisive_odds_after_thirty_games(n, shift):
    games = balanced(n)
    games += [result(n + i, 1 if i % 10 < 3 else -1, "C", "D") for i in range(n)]
    model = Blend(games, sport="basketball", draws="allowed")
    fixture = game(2 * n + 1, "A", "C")
    match = model._match(fixture)
    assert match.basketball_standings == pytest.approx(shift)
    old = model._mix.forecast(match._replace(basketball_standings=0))
    new = model.forecast(fixture)
    assert new.draw == old.draw > 0
    assert log(new.home / new.away) == pytest.approx(log(old.home / old.away) + shift)
    assert model._match(game(2 * n + 1, "C", "A")).basketball_standings == pytest.approx(-shift)
    assert model._match(game(2 * n + 1, "New", "C")).basketball_standings == 0
    model.learn_day([result(2 * n + 2, 1, "A", "B", "next")])
    assert model._match(game(2 * n + 3, "A", "C", "next")).basketball_standings == 0


@pytest.mark.parametrize("scale", [1, 100])
def test_basketball_venue_splits_oldest_date_and_preserves_the_rest_comparison(scale):
    model = Blend(sport="basketball", draws="allowed")
    model.learn_day([result(0, 10 * scale, "A", "X")])
    model.learn_day([result(1, 50 * scale, "A", "X"), result(1, -10 * scale, "A", "Y")])
    for i in range(2, 21):
        model.learn_day([result(i, 5 * scale, "B", "A")])
    # The last 19 losses leave one place for the two games on day one.
    assert model._venue._average("first", "A", 10 * scale) == pytest.approx((-19 * 0.5 + 0.5) / 24)
    assert model._venue._average("first", "B", 10 * scale) == pytest.approx(19 * 0.5 / 23)
    model.learn_day([result(21, -5 * scale, "C", "D")])
    fixture = game(22, "A", "C", neutral=False)
    m = model._match(fixture)
    assert m.rest_edge == 1
    assert m.basketball_venue < 0
    before = model.before_rest(fixture)
    after = model.forecast(fixture)
    assert before.draw == after.draw
    assert log(after.home / after.away) == pytest.approx(log(before.home / before.away) + 0.25)
    assert model._match(replace(fixture, neutral=True)).basketball_venue == 0
    assert model._match(replace(fixture, season="next")).basketball_venue == 0
    assert Blend(sport="other")._venue is None


@pytest.mark.parametrize("factor", [0.1, 1, 100])
def test_baseball_schedule_counts_each_opponent_game_once_and_uses_todays_scale(factor):
    model = Blend(sport="baseball")
    model.learn_day([result(0, 2 * factor, "A", "X", "first", False), result(0, factor, "B", "Y")])
    model.learn_day([result(1, -factor, "A", "X"), result(1, 3 * factor, "X", "Z")])
    m = model._match(game(2))
    # A faced X twice. The second opponent pass uses X's own scores
    # against A and Z, with no further adjustment to those opponents.
    unit = factor / m.scale
    x = (1 + 0.16 + 2 * unit) / 63
    y = (-1 - unit) / 61
    a = (-0.16 + unit + 2 * x) / 62
    b = (1 + unit + y) / 61
    assert m.baseball_schedule == pytest.approx(a - b)
    assert model._match(game(2, "B", "A")).baseball_schedule == pytest.approx(b - a)
    assert model._match(game(2, "A", "B", "first", False)).baseball_schedule == pytest.approx(
        a - b + 0.16
    )
    assert model._match(game(2, "A", "new")).baseball_schedule is None
    assert model._baseball.schedule_target(game(2), 0) is None


def test_baseball_schedule_projects_the_previous_season_without_expiring_the_current_one():
    model = Blend([result(0, 2), result(1, 2)], sport="baseball")
    today = model._match(game(2))
    opening = model._match(game(3, "A", "B", "second"))
    # Two neutral wins by one league scale each. Discount both the
    # opponent's rating and each meeting across the season boundary.
    assert opening.baseball_schedule == pytest.approx(2 * (4 - 2 * 4 / 182) / 182)
    assert model._match(game(2)) == today
    model.learn_day([result(3, 2, "C", "D", "second")])
    assert model._match(game(4, "A", "B", "second")).baseball_schedule == pytest.approx(
        opening.baseball_schedule
    )
    assert model._match(game(5, "A", "B", "third")).baseball_schedule is None


@pytest.mark.parametrize("draws", ["never", "allowed", "auto"])
def test_baseball_schedule_moves_the_previous_forecast_by_at_most_half_its_log_odds(draws):
    model = Blend([result(0, 3), result(1, -1)], sport="baseball", draws=draws)
    m = model._match(game(2, "A", "B", "first", False))
    old = model._mix.forecast(m._replace(baseball_schedule=None))
    z = log(old.home / old.away)
    for target in (m.baseball_schedule, -10, 10):
        p = model._mix.forecast(m._replace(baseball_schedule=target))
        cap = min(abs(z) / 2, 0.20)
        assert log(p.home / p.away) == pytest.approx(z + max(-cap, min(cap, (target - z) / 8)))
        assert p.draw == old.draw
        assert [x == max(p) for x in p] == [x == max(old) for x in old]


def test_hockey_losses_count_only_defeats_strictly_over_the_current_threshold():
    from statseye.league_blend import _HockeyLosses

    results = [
        result(0, -5, "A", "X"),
        result(0, 3, "Y", "A"),
        result(0, -4, "A", "Z"),
        result(1, 4, "A", "X"),
        result(1, 0, "A", "Y"),
        result(1, 1, "B", "X"),
    ]
    history = _HockeyLosses()
    history.learn_day(results[:3][::-1])
    history.learn_day(results[3:])
    assert history.adjustment(game(2), 2) == pytest.approx(-0.2 * 2 / 15)
    assert history.adjustment(game(2, "B", "A"), 2) == pytest.approx(0.2 * 2 / 15)
    assert history.adjustment(game(2), 3) == pytest.approx(-0.2 / 15)
    assert history.adjustment(game(2), 4) == 0
    assert history.adjustment(game(2), 0) == 0
    assert history.adjustment(game(2, "A", "new"), 2) == 0
    assert history.adjustment(game(3, season="second"), 2) == 0
    assert history.adjustment(game(2), 1) == pytest.approx(-0.2 * 3 / 15)


@pytest.mark.parametrize(
    "draws,tie", [("auto", False), ("auto", True), ("allowed", True), ("never", False)]
)
def test_hockey_losses_preserve_draw_corrections_and_stay_in_both_rest_forecasts(draws, tie):
    history = [result(i, 1 if i or not tie else 0, "X", "Y") for i in range(70)]
    history.extend([result(70, -5, "A", "X"), result(71, 1, "B", "Y")])
    model = Blend(history, sport="ice-hockey", draws=draws)
    fixture = game(72, neutral=False)
    m = model._match(fixture)
    assert m.rest_edge == 1
    assert m.hockey_losses == pytest.approx(-0.20 / 11)
    for edge, p in [(1, model.forecast(fixture)), (0, model.before_rest(fixture))]:
        previous = model._mix.forecast(m._replace(rest_edge=edge, hockey_losses=0))
        assert p.draw == previous.draw
        assert sum(p) == pytest.approx(1)
        assert log(p.home / p.away) - log(previous.home / previous.away) == pytest.approx(
            m.hockey_losses
        )
    assert model._match(game(74, season="second")).hockey_losses == 0
    assert model._match(fixture) == m


def test_tennis_break_rates_use_previous_dates_and_expire_without_mutating_history():
    initial = [result(0, 1, "C", "D"), result(1, 1, "B", "Z")]
    matches = [result(3, 1, "A", "C"), result(3, -1, "E", "A")]
    for day in (matches, matches[::-1]):
        model = Blend(initial, sport="tennis")
        model.learn_day(day)
        # On A's first date, only C had played in the previous three days.
        m = model._match(game(4))
        assert m.tour_breaks == 1 / 4
        assert model._match(game(4, "B", "A")).tour_breaks == -1 / 4
        assert model._match(game(4, neutral=False)).tour_breaks == 0
        assert model._match(game(4, "A", "New")).tour_breaks == 0
        model.learn_day([result(6, 1, "A", "D")])
        # A played three days before day six. This match is outside the denominator.
        assert model._match(game(7)).tour_breaks == 1 / 4
        model.learn_day([result(10, 1, "A", "D")])
        assert model._match(game(11)).tour_breaks == 1 / 5
        assert model._match(game(369, season="second")).tour_breaks == 0
        assert model._match(game(368, season="second")).tour_breaks == 1 / 5
        assert model._match(game(11)).tour_breaks == 1 / 5


def test_tennis_confidence_uses_the_winner_odds_after_the_recent_loss_penalty():
    model = Blend(
        [result(1, 1, "C", "D"), result(2, 1, "B", "E"), result(3, -1, "A", "C")],
        sport="tennis",
    )
    model._mix.profile = model._mix.profile._replace(
        tour_activity=False,
        tour_balance=False,
        tour_frequency=False,
        tour_runs=False,
        tour_follow=False,
        tour_exits=False,
    )
    m = model._match(game(4))
    assert m.tour_loss_edge == -1 and m.tour_breaks == pytest.approx(1 / 3)
    before = model._mix.forecast(m._replace(tour_breaks=0))
    after = model.forecast(m.game)
    z = log(before.home / before.away)
    assert log(after.home / after.away) == pytest.approx(z + 0.10 * min(1, abs(z) / 0.30))
    assert model.forecast(game(4, "B", "A")) == pytest.approx(after[::-1])


def test_tennis_breaks_cannot_round_a_narrow_favorite_into_a_tie(monkeypatch):
    from math import nextafter

    model = _Adjustments("tennis", "auto")
    win = nextafter(0.5, 0.0)
    monkeypatch.setattr(model, "_project", lambda m: (0, 0, win))
    monkeypatch.setattr(model, "_draw", lambda *args: 0.10)
    p = Chances(win, 0, 1 - win)
    m = _Match(game(5), p, p, (9, 8), 50, 0, 1, "")
    base = model.forecast(m)
    assert base.away > base.home
    assert model.forecast(m._replace(tour_breaks=1)) == base
    assert model.forecast(m._replace(tour_active=0)) == base
    assert model.forecast(m._replace(tour_balance=-1.9)) == base
    assert model.forecast(m._replace(tour_frequency=1)) == base
    assert model.forecast(m._replace(tour_follow=-1)) == base
    assert model.forecast(m._replace(tour_exits=1)) == base


@pytest.mark.parametrize("mode", ["auto", "never", "allowed"])
def test_tennis_activity_uses_the_final_odds_and_the_four_previous_days(mode):
    model = Blend(
        [result(1, 1, "C", "D"), result(2, 1, "B", "E"), result(3, -1, "A", "C")],
        sport="tennis",
        draws=mode,
    )
    assert model._match(game(4, neutral=False)).tour_active is None
    assert model._match(game(4, "A", "New")).tour_active is None
    for day, active, shift in [(8, 0, -0.15), (6, 2, 0.10), (7, 1, 0), (4, 2, 0.10), (8, 0, -0.15)]:
        m = model._match(game(day, season="second"))
        assert m.tour_active == active
        before = model._mix.forecast(m._replace(tour_active=None, tour_exits=0))
        after = model.forecast(m.game)
        z = log(before.home / before.away)
        assert after.draw == before.draw
        z += shift * max(-1, min(z / 0.30, 1))
        # A lost to C after C had already played once. Apply the confidence
        # limit to the odds after accounting for current activity.
        assert m.tour_exits == 1 / 3
        assert log(after.home / after.away) == pytest.approx(
            z + min(abs(z) / 2, 0.25 / 3 * 40 / 41)
        )
        assert after == pytest.approx(model.forecast(game(day, "B", "A", season="second"))[::-1])


@pytest.mark.parametrize("win", [0.49, 0.5, 0.51])
def test_tennis_activity_keeps_close_favorites_and_skips_high_draw_chances(monkeypatch, win):
    model = _Adjustments("tennis", "auto")
    monkeypatch.setattr(model, "_project", lambda m: (0, 0, win))
    p = Chances(win, 0, 1 - win)
    m = _Match(game(5), p, p, (9, 8), 50, 0, 1, "")
    for draw in [0.10, 1 / 3, 0.40]:
        monkeypatch.setattr(model, "_draw", lambda *args, d=draw: d)
        base = model.forecast(m)
        for changed, ratio in [
            (m._replace(tour_active=0), 0.5),
            (m._replace(tour_active=1), 1),
            (m._replace(tour_active=2), 4 / 3),
            (m._replace(tour_balance=-1.9), 0.5),
            (m._replace(tour_balance=1.9), 1.5),
            (m._replace(tour_follow=-1), 0.5),
            (m._replace(tour_follow=1), 1.5),
            (m._replace(tour_frequency=1 if win < 0.5 else -1), 0.5),
            (m._replace(tour_exits=1 if win < 0.5 else -1), 0.5),
        ]:
            after = model.forecast(changed)
            if draw >= 1 / 3 or win == 0.5:
                assert after == base
            else:
                assert log(after.home / after.away) == pytest.approx(
                    ratio * log(base.home / base.away)
                )
                assert (after.home > after.away) == (win > 0.5)


@pytest.mark.parametrize("mode", ["auto", "allowed"])
def test_soccer_pace_uses_goal_totals_only_after_a_draw_and_keeps_winner_odds(mode):
    results = [
        result(0, 1, "A", "C"),
        result(1, -1, "B", "D"),
        result(2, 0, "A", "B"),
    ]
    fixture = game(3, neutral=False)
    base = Blend(results, sport="soccer", draws=mode)
    quick, adaptive, p = base.components(fixture)
    assert base._match(fixture).soccer_pace is None
    revised = []
    for tie in (0, 6):
        scored = [g._replace(total=t) for g, t in zip(results, (1, 1, tie), strict=True)]
        model = Blend(scored[:2], sport="soccer", draws=mode)
        assert model._match(fixture).soccer_pace is None
        model.learn_day(scored[2:])
        league = (2 + tie) / 3
        pace = (1 + tie + 20 * league) / (22 * league)
        assert model._match(fixture).soccer_pace == pytest.approx(pace)
        q, a, forecast = model.components(fixture)
        assert (q, a) == (quick, adaptive)
        assert forecast.home * p.away == pytest.approx(forecast.away * p.home)
        assert abs(forecast.draw - p.draw) <= 0.025 + 1e-15
        assert 0 < forecast.draw < 1 / 3
        assert sum(forecast) == pytest.approx(1.0)
        revised.append(forecast.draw)
        for skip in [game(3), game(3, "New", "B", neutral=False)]:
            assert model.forecast(skip) == base.forecast(skip)
    assert revised[0] > revised[1]


def test_soccer_pace_carries_only_one_season_and_never_learns_a_rejected_batch():
    model = Blend(sport="soccer")
    first = result(0, 1, "A", "B")._replace(total=5)
    second = result(1, 0, "B", "C", "second")._replace(total=0)
    third = result(2, -1, "A", "C", "third")._replace(total=1)
    model.learn_day([first])
    model.learn_day([second])
    target = game(4, "A", "C", "second", False)
    league = 2.5 / 1.5
    expected = sqrt((2.5 / league + 20) / 20.5 * 20 / 21)
    assert model._match(target).soccer_pace == pytest.approx(expected)
    with pytest.raises(ValueError, match="finite winning margins"):
        model.learn_day([third, third._replace(margin=float("nan"))])
    assert model._match(target).soccer_pace == pytest.approx(expected)
    # The first season falls out of the window even before the first third-season result.
    assert model._match(game(4, "A", "C", "third", False)).soccer_pace is None
    model.learn_day([third])
    assert model._match(game(4, "A", "C", "third", False)).soccer_pace == pytest.approx(
        sqrt(21.5 / 21)
    )


def test_completed_daily_scores_carry_the_total_but_blank_fixtures_do_not():
    def played(h, a):
        row = dict(home="A", away="B", home_score=h, away_score=a)
        return any_sport.day_game("2021-01-01", row, 0)

    assert played("0", "0").total == 0
    assert played("3", "3").total == 6
    assert played("3", "3").contest == played("", "").contest
    assert played("", "").total is None
    assert played("2", "").total is None
    assert played("-2", "-1").total is None


@pytest.mark.parametrize("draw", [0.005, 0.2, 0.32, 1 / 3, 0.38])
@pytest.mark.parametrize("pace", [0.1, 10])
def test_soccer_pace_keeps_draws_bounded_and_leaves_draw_favorites_alone(monkeypatch, draw, pace):
    model = _Adjustments("soccer", "auto")
    model.profile = model.profile._replace(draw_odds=False)
    monkeypatch.setattr(model, "_draw", lambda *_: draw)
    p = Chances(0.5, 0, 0.5)
    m = _Match(game(100, neutral=False), p, p, (8, 8), 100, 20, 1, "")
    before = model.forecast(m)
    after = model.forecast(m._replace(soccer_pace=pace))
    if draw >= 1 / 3:
        assert after == before
    else:
        assert 0 < after.draw < 1 / 3
        assert abs(after.draw - before.draw) <= 0.025 + 1e-15
        assert after.home * before.away == pytest.approx(after.away * before.home)


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_soccer_schedule_adjustment_changes_only_decisive_odds_and_uses_earlier_dates(mode):
    fit = Blend(sport="soccer", draws=mode)
    for day in range(4):
        fit.learn_day([result(day, 1, "A", "D", "old", False)])
    fit.learn_day([result(4, -1, "D", "A", "first", False), result(4, 2, "B", "C", "first", False)])
    c = game(5, "A", "B", "first", False)
    quick, adaptive, forecast = fit.components(c)
    match = fit._match(c)
    base = fit._mix.forecast(match._replace(soccer_venue=0))
    assert (quick, adaptive, forecast.draw) == (match.quick, match.adaptive, base.draw)
    assert log(forecast.home / forecast.away) - log(base.home / base.away) == pytest.approx(
        -0.35 / 9 - 0.35 / 7
    )
    assert fit._match(game(5, "A", "New", neutral=False)).soccer_venue == 0
    assert fit._match(game(5)).soccer_venue == 0
    assert fit._match(game(5, "A", "B", "next", False)).soccer_venue == 0
    assert fit.forecast(c) == forecast
    # A and B now each have a match in both roles.
    fit.learn_day([Played(c, 1, 6 * any_sport.DAY)])
    assert fit._match(game(6, neutral=False)).soccer_venue == 0


def test_soccer_schedule_counts_both_roles_on_a_single_date_and_respects_neutral_games():
    batch = [
        result(0, 2, "A", "C", "first", False),
        result(0, 1, "C", "A", "first", False),
        result(0, 0, "D", "B", "first", False),
    ]
    for order in (batch, batch[::-1]):
        fit = Blend(sport="soccer")
        fit.learn_day(order)
        assert fit._match(game(1, neutral=False)).soccer_venue == pytest.approx(0.05)
        fit.learn_day([result(1, 1, "D", "B")])
        assert fit._match(game(2, neutral=False)).soccer_venue == 0


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_hockey_scoring_changes_automatic_confidence_first_and_draws_after_a_tie(mode):
    games = [result(0, 1, "A", "C"), result(1, 2, "B", "C")]
    scored = [g._replace(total=t) for g, t in zip(games, (3, 4), strict=True)]
    model = Blend(scored, sport="ice-hockey", draws=mode)
    control = Blend(games, sport="ice-hockey", draws=mode)
    fixture = game(3, neutral=False)
    q, a, p = model.components(fixture)
    quick, adaptive, before = control.components(fixture)
    assert (q, a, p.draw) == (quick, adaptive, before.draw)
    if mode == "auto":
        shift = 0.20 * log((4 + 5 * 3.5) / (3 + 5 * 3.5))
        assert log(p.home / p.away) == pytest.approx(log(before.home / before.away) + shift)
    else:
        assert p == before
    if mode == "never":
        return
    tie = result(2, 0, "B", "C")
    model.learn_day([tie._replace(total=4)])
    control.learn_day([tie])
    for c in (game(3, "A", "New"), game(3, "New", "B")):
        assert model.components(c) == control.components(c)
    q, a, p = model.components(fixture)
    quick, adaptive, before = control.components(fixture)
    assert (q, a) == (quick, adaptive)
    if mode == "allowed":
        assert p == before
        return
    assert 0 < abs(p.draw - before.draw) <= 0.025
    m = model._match(fixture)
    previous = model._mix.forecast(m._replace(hockey_shift=0))
    assert previous.home / previous.away == pytest.approx(before.home / before.away)
    assert p.draw == previous.draw
    mean = 11 / 3
    shift = 0.20 * log(((8 + 5 * mean) / 7) / ((3 + 5 * mean) / 6))
    assert log(p.home / p.away) == pytest.approx(log(before.home / before.away) + shift)
    assert sum(p) == pytest.approx(1)
    assert p.index(max(p)) == before.index(max(before))
    assert model._match(fixture).hockey_scoring.this_season == 3
    with pytest.raises(ValueError, match="finite winning margins"):
        model.learn_day([result(3, 1)._replace(total=11), result(3, float("nan"))])
    assert model._match(game(4)).hockey_scoring == model._match(fixture).hockey_scoring


def test_hockey_scoring_limits_draw_changes_and_retains_joint_favorites():
    from statseye.league_blend import _Scoring

    low = _Scoring(0.001, 100, 1, 100)
    high = _Scoring(10, 100, 5000, 100)
    for p in (Chances(0.45, 0.1, 0.45), Chances(0.4, 0.4, 0.2), Chances(1 / 3, 1 / 3, 1 / 3)):
        assert low.hockey_draw(p) == high.hockey_draw(p) == p
    p = Chances(0.5, 0.2, 0.3)
    assert low.hockey_draw(p).draw == pytest.approx(0.225)
    assert high.hockey_draw(p).draw == pytest.approx(0.175)
    close = Chances(0.34, 0.33, 0.33)
    revised = low.hockey_draw(close)
    assert close.draw < revised.draw < 1 / 3 < revised.home


def test_tennis_combined_record_counts_draws_and_both_sides_by_date_played():
    initial = [result(1, -1, "C", "A"), result(2, -1, "B", "D")]
    busy = [result(3, 0, "A", "C"), result(3, 1, "A", "D")]
    for games in (busy, busy[::-1]):
        model = Blend(initial, sport="tennis", draws="allowed")
        model._mix.profile = model._mix.profile._replace(
            tour_frequency=False, tour_runs=False, tour_follow=False, tour_exits=False
        )
        model.learn_day(games)
        m = model._match(game(4))
        assert m.tour_balance == pytest.approx(2 / 7 - 1 / 5)
        assert model._match(game(4, "B", "A")).tour_balance == m.tour_balance
        assert model._match(game(4, neutral=False)).tour_balance == 0
        assert model._match(game(4, "New", "A")).tour_balance == 0
        for day, value in [(366, 2 / 7 - 1 / 5), (367, 1 / 6 - 1 / 5), (368, 1 / 6), (369, 0)]:
            assert model._match(game(day, season="second")).tour_balance == pytest.approx(value)
        assert model._match(game(4)) == m
        before = model._mix.forecast(m._replace(tour_balance=0))
        after = model.forecast(m.game)
        z = log(before.home / before.away)
        assert after.draw == before.draw
        assert log(after.home / after.away) == pytest.approx(
            z + 0.10 * m.tour_balance * max(-1, min(1, z / 0.30))
        )
        assert after == pytest.approx(model.forecast(game(4, "B", "A"))[::-1])


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
@pytest.mark.parametrize("factor", [0.01, 1, 100])
def test_soccer_spread_uses_earlier_margins_without_goal_totals(draws, factor):
    fit = Blend(sport="soccer", draws=draws)
    fit.learn_day([result(0, 4 * factor, "A", "C"), result(0, -factor, "B", "D")])
    fixture = game(2, "A", "B", neutral=False)
    assert fit._match(fixture).soccer_spread == 0
    if draws == "never":
        assert fit._soccer_margins is None
        return
    fit.learn_day([result(1, 0, "C", "D")])
    m = fit._match(fixture)
    assert m.soccer_spread == pytest.approx((1 - 16) / (17 / 3) / 21)
    q, a, p = fit.components(fixture)
    before = fit._mix.forecast(m._replace(soccer_spread=0))
    assert (q, a) == (m.quick, m.adaptive)
    assert m.soccer_pace is None
    gap = (before.home - before.away) / (before.home + before.away)
    assert gap > 0 and p.draw < before.draw
    assert p.draw == pytest.approx(before.draw * (1 + 0.1 * gap * m.soccer_spread))
    assert p.home / p.away == pytest.approx(before.home / before.away)
    assert fit.forecast(fixture) == p
    assert fit._match(game(2, "A", "B")).soccer_spread == 0
    assert fit._match(game(2, "A", "New", neutral=False)).soccer_spread == 0
    with pytest.raises(ValueError, match="finite winning margins"):
        fit.learn_day([result(2, 10 * factor, "A", "X"), result(2, float("inf"), "B", "Y")])
    assert fit._match(fixture).soccer_spread == m.soccer_spread


def test_soccer_spread_updates_after_the_whole_date_and_discounts_old_seasons():
    batch = [result(0, 2, "A", "C"), result(0, 0, "A", "D"), result(0, 1, "B", "E")]
    for games in [batch, batch[::-1]]:
        model = Blend(sport="soccer")
        model.learn_day(games)
        target = game(1, "A", "B", "second", False)
        old = model._match(target)
        mean = 5 / 3
        assert old.soccer_spread == pytest.approx((0.5 / mean + 20) / 20.5 - (2 / mean + 20) / 21)
        model.learn_day([result(1, 0, "A", "B", "second")])
        second = model._match(game(2, "A", "B", "second", False))
        assert second.soccer_spread == pytest.approx(20.5 / 21.5 - 22 / 22)
        assert model._match(game(2, "A", "B", "third", False)).soccer_spread == 0


def test_other_automatic_draws_use_only_earlier_team_scores_in_relative_units():
    def history(factor):
        return [
            result(day, margin * factor, home, away)._replace(total=total * factor)
            for day, (home, away, margin, total) in enumerate(
                [("A", "C", 2, 4), ("B", "D", -1, 1), ("C", "D", 0, 0), ("A", "D", 1, 3)]
            )
        ]

    for factor in (1, 0.01, 100):
        games = history(factor)
        fit = Blend(games)
        future = game(4)
        m = fit._match(future)
        assert m.other_scoring is not None
        pace, spread, mean_total = m.other_scoring
        assert mean_total == pytest.approx(2 * factor)
        assert pace == pytest.approx(sqrt((7 / 2 + 20) / 22 * (1 / 2 + 20) / 21))
        assert spread == pytest.approx((1 / 1.5 + 20) / 21 - (5 / 1.5 + 20) / 22)
        before = fit._mix.forecast(m._replace(other_scoring=None))
        q, a, p = fit.components(future)
        assert (q, a) == (m.quick, m.adaptive)
        assert p.draw != before.draw
        assert p.home / p.away == pytest.approx(before.home / before.away)
        assert p == pytest.approx(fit.forecast(game(4, "B", "A"))[::-1])
        assert fit._match(game(4, "A", "New")).other_scoring is None
        assert Blend(games[:2])._match(future).other_scoring is None
        assert Blend([g._replace(total=None) for g in games]).forecast(future) == before
        if factor == 1:
            reference = p
        else:
            assert p == pytest.approx(reference)
    for sport, mode in [("other", "allowed"), ("other", "never"), ("soccer", "auto")]:
        assert Blend(sport=sport, draws=mode)._other_scoring is None


def test_other_draw_refinement_skips_small_steps_rare_ties_and_joint_favorites():
    from statseye.league_blend import _DrawScoring

    model = Blend(balanced(4))
    m = model._match(game(5))._replace(
        other_scoring=_DrawScoring(1.0, 100, 2), prior=100, draws=25, step=1, scale=2
    )
    refine = model._mix._other_draw
    p = Chances(0.5, 0.2, 0.3)
    assert refine(m, p).draw == pytest.approx(0.225)
    assert refine(m._replace(draws=15), p) == p
    assert refine(m._replace(step=0.5), p) == p
    for joint in (Chances(0.4, 0.2, 0.4), Chances(0.35, 0.35, 0.30)):
        assert refine(m, joint) == joint
    near = Chances(0.4, 0.33, 0.27)
    assert near.draw < refine(m, near).draw < 1 / 3
    extreme = m._replace(other_scoring=_DrawScoring(100, 0, 2))
    assert refine(extreme, Chances(0.65, 0.01, 0.34)).draw == pytest.approx(0.005)


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_tennis_return_rate_uses_pre_date_gaps_and_preserves_decisive_favorites(draws):
    busy = [result(9, 1, "A", "D"), result(9, 1, "A", "E")]
    for games in (busy, busy[::-1]):
        model = Blend([result(0, 1), result(4, 1, "A", "C")], sport="tennis", draws=draws)
        model._mix.profile = model._mix.profile._replace(
            tour_runs=False, tour_follow=False, tour_exits=False
        )
        model.learn_day(games)
        m = model._match(game(10))
        assert m.tour_frequency == pytest.approx(3 / 6 - 1 / 3)
        assert model._match(game(10, "B", "A")).tour_frequency == -m.tour_frequency
        assert model._match(game(10, neutral=False)).tour_frequency == 0
        assert model._match(game(10, "New", "B")).tour_frequency == 0
        # Both matches on day nine followed a five-day gap. Day four did
        # not, even once day zero is outside the window.
        for day, gap in [(90, 3 / 6 - 1 / 3), (94, 2 / 5), (99, 2 / 4), (100, 0)]:
            assert model._match(game(day, season="second")).tour_frequency == pytest.approx(gap)
        assert model._match(game(10)) == m
        before = model._mix.forecast(m._replace(tour_frequency=0))
        after = model.forecast(m.game)
        z = log(before.home / before.away)
        assert after.draw == before.draw
        assert log(after.home / after.away) == pytest.approx(z + 0.30 * (3 / 6 - 1 / 3) * 40 / 41)
        assert after == pytest.approx(model.forecast(game(10, "B", "A"))[::-1])
        capped = model._mix.forecast(m._replace(tour_frequency=0.9))
        assert log(capped.home / capped.away) == pytest.approx(z + 0.15)


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_tennis_wins_against_longer_runs_use_all_games_before_each_date(draws):
    first = [result(1, 1, "B", "E"), result(1, -1, "C", "D")]
    busy = [result(5, 1, "A", "B"), result(5, -1, "C", "A")]
    for order in (busy, busy[::-1]):
        model = Blend(first, sport="tennis", draws=draws)
        model.learn_day(order)
        m = model._match(game(6))
        # A entered both matches with zero earlier games. B and C each had one.
        assert m.tour_runs == 2 / 4
        assert model._match(game(6, "B", "A")).tour_runs == -m.tour_runs
        assert model._match(game(6, neutral=False)).tour_runs == 0
        assert model._match(game(6, "A", "New")).tour_runs == 0
        assert model._match(game(370, season="second")).tour_runs == 2 / 4
        assert model._match(game(371, season="second")).tour_runs == 0
        assert model._match(game(6)) == m
        before = model._mix.forecast(m._replace(tour_runs=0))
        p = model.forecast(m.game)
        z = log(before.home / before.away)
        assert p.draw == before.draw
        assert log(p.home / p.away) == pytest.approx(z + 0.125)
        assert p == pytest.approx(model.forecast(game(6, "B", "A"))[::-1])
        for sign in (-1, 1):
            capped = model._mix.forecast(m._replace(tour_runs=sign * 1.5))
            assert log(capped.home / capped.away) == pytest.approx(z + sign * 0.15)
        # A's next win came against a debutant. A had two earlier matches.
        model.learn_day([result(9, 1, "A", "F")])
        assert model._match(game(10)).tour_runs == pytest.approx(1 / 5)
        # A's own run resets at five days. A and G are now level.
        model.learn_day([result(14, 1, "A", "G")])
        assert model._match(game(15)).tour_runs == pytest.approx(1 / 6)


@pytest.mark.parametrize("reverse", [False, True])
def test_tennis_opponent_followup_counts_complete_dates_and_expires_after_90_days(reverse):
    model = Blend(sport="tennis", draws="allowed")
    opening = [result(1, 1, "A", "C"), result(1, 1, "D", "C"), result(1, -1, "B", "E")]
    model.learn_day(opening[::-1] if reverse else opening)
    assert model._match(game(2)).tour_follow == 0
    # C has one win and a draw after facing A. E loses after facing B.
    model.learn_day([result(2, 1, "C", "X"), result(2, 0, "C", "Y"), result(2, -1, "E", "Z")])
    expected = (1 / 10 - 1 / 9) / 3
    assert model._match(game(91, season="next")).tour_follow == pytest.approx(expected)
    assert model._match(game(92, season="next")).tour_follow == 0
    assert model._match(game(3, "New", "B")).tour_follow == 0
    assert model._match(game(3, neutral=False)).tour_follow == 0
    assert model._match(game(3)).tour_follow == pytest.approx(expected)
    assert model._match(game(3, "B", "A")).tour_follow == pytest.approx(expected)
    model.learn_day([result(3, 1, "A", "C")])
    assert model._match(game(4)).tour_follow == pytest.approx(-1 / 27)


@pytest.mark.parametrize("mode", ["auto", "never", "allowed"])
def test_tennis_opponent_followup_preserves_picks_draws_and_training(mode):
    history = [result(1, 1, "A", "C"), result(2, -1, "B", "D"), result(3, 1, "C", "E")]
    new, old = (Blend(history, sport="tennis", draws=mode) for _ in range(2))
    old._mix.profile = old._mix.profile._replace(tour_follow=False)
    c = game(4)
    q, a, p = old.components(c)
    quick, adaptive, after = new.components(c)
    assert (q, a, p.draw) == (quick, adaptive, after.draw)
    assert new._match(c).tour_follow == pytest.approx(1 / 27)
    z = log(p.home / p.away)
    assert log(after.home / after.away) == pytest.approx(z + 0.4 / 27 * max(-1, min(1, z / 0.30)))
    assert after.home > p.home
    assert new.forecast(game(4, "B", "A")) == pytest.approx(after[::-1])
    for m in (new, old):
        m.learn_day([result(4, -1)])
    assert new._tour.records == old._tour.records
    assert new._mix.calibration == old._mix.calibration
    new._mix.profile = old._mix.profile
    assert new.components(game(5)) == old.components(game(5))


@pytest.mark.parametrize("factor", [0.01, 1, 100])
def test_other_schedule_counts_meetings_across_seasons_and_applies_after_draws(factor):
    games = [
        result(0, factor, "A", "C", "first", False),
        result(1, -factor, "B", "D", "first", False),
        result(2, factor, "A", "C", "next", False),
        result(2, 0, "B", "D", "next", True),
    ]
    model = Blend(games)
    future = game(16, season="next", neutral=False)
    m = model._match(future)
    terms = m.other_schedule
    assert terms is not None and not terms.busy
    # A has twice hosted C. The neutral draw counts for B and D without a venue term.
    a = 2.25 * 2 * factor / m.scale - 0.50
    b = -2.25 * factor / m.scale - 0.25
    assert terms.target == pytest.approx(0.25 + (a - b) * (1 - 2 / 6) / 6)
    assert terms.weight == pytest.approx(100 / 404 * 2 / 5)
    before = model._mix.forecast(m._replace(other_schedule=None))
    q, adaptive, p = model.components(future)
    assert (q, adaptive, p.draw) == (m.quick, m.adaptive, before.draw)
    z = log(before.home / before.away)
    assert log(p.home / p.away) == pytest.approx(z + terms.weight * (terms.target - z))
    assert model._match(game(16)).other_schedule is None
    assert model._match(game(16, "A", "new", neutral=False)).other_schedule is None
    assert model._match(game(16, season="later", neutral=False)).other_schedule == terms
    with pytest.raises(ValueError, match="after the last result"):
        model.forecast(game(2, neutral=False))
    for sport, mode in (("other", "allowed"), ("other", "never"), ("baseball", "auto")):
        assert Blend(sport=sport, draws=mode)._other_schedule is None


def test_other_schedule_caps_busy_games_including_equal_teams_and_uses_shorter_break():
    from statseye.league_blend import _ScheduleOdds

    model = Blend([result(0, 1, "A", "C"), result(3, -1, "B", "D")])
    before = model._match(game(9, neutral=False)).other_schedule
    after = model._match(game(10, neutral=False)).other_schedule
    assert before.busy and not after.busy
    assert before.weight == pytest.approx(after.weight * 6 / 7)
    tied = Chances(0.45, 0.1, 0.45)
    for sign in (-1, 1):
        p = Chances(0.45 - 0.01 * sign, 0.1, 0.45 + 0.01 * sign)
        schedule = _ScheduleOdds(10 * sign, 0.25, True)
        assert schedule.adjust(tied) == tied
        busy = schedule.adjust(p)
        assert log(busy.home / busy.away) == pytest.approx(log(p.home / p.away) / 2)
        rested = schedule._replace(busy=False).adjust(p)
        assert log(rested.home / rested.away) == pytest.approx(log(p.home / p.away) + 0.25 * sign)
        assert busy.draw == rested.draw == p.draw


@pytest.mark.parametrize("level", [2.0, 4.5, 9.0])
def test_other_draw_from_totals_changes_only_the_draw_mass_after_winner_adjustments(level):
    from statseye.league_blend import _DrawScoring, _Recent

    model = Blend(balanced(4))
    m = model._match(game(5))._replace(
        other_scoring=_DrawScoring(1.0, 0.0, level), prior=400, draws=80, step=1, scale=2
    )
    model._mix.recent["A"] = _Recent(m.game.at - 86400, m.game.season, 3)
    revise = model._mix._draw_from_totals
    p = Chances(0.48, 0.20, 0.32)
    low = 0.275 * (1 - 0.85 * 0.2**2)
    high = min(0.2, 0.4 / sqrt(level)) * (1 - 0.25 * 0.2**2)
    x = max(0, min(1, (6 - level) / 3))
    expected = 0.2 + 0.5 * (0.25 * (x * low + (1 - x) * high - 0.2) - x * 0.15 * 0.2 / 4)
    revised = revise(m, p)
    assert revised.draw == pytest.approx(expected)
    assert revised.home / revised.away == pytest.approx(1.5)
    assert sum(revised) == pytest.approx(1)
    for skipped in (m._replace(draws=16), m._replace(step=0.4), m._replace(other_scoring=None)):
        assert revise(skipped, p) == p
    for tied in (Chances(0.4, 0.2, 0.4), Chances(0.35, 0.35, 0.30)):
        assert revise(m, tied) == tied


@pytest.mark.parametrize("mode", ["auto", "never", "allowed"])
def test_tennis_run_lengths_on_losses_only_change_confidence_and_leave_learning_intact(mode):
    first = [result(1, 1, "B", "E"), result(1, int(mode == "never"), "C", "D")]
    busy = [result(5, -1, "A", "B"), result(5, 1, "C", "A")]
    for order in (busy, busy[::-1]):
        old, new = (Blend(first, sport="tennis", draws=mode) for _ in range(2))
        old._mix.profile = old._mix.profile._replace(tour_exits=False)
        for model in (old, new):
            model.learn_day(order)
        c = game(6)
        m = new._match(c)
        assert m.tour_exits == 2 / 4
        assert new._match(game(6, "B", "A")).tour_exits == -m.tour_exits
        assert new._match(game(6, neutral=False)).tour_exits == 0
        assert new._match(game(6, "A", "New")).tour_exits == 0
        assert new._match(game(370, season="second")).tour_exits == 2 / 4
        assert new._match(game(371, season="second")).tour_exits == 0
        q, a, p = old.components(c)
        quick, adaptive, after = new.components(c)
        assert (q, a, p.draw) == (quick, adaptive, after.draw)
        z = log(p.home / p.away)
        shift = min(abs(z) / 2, 0.25 * 0.5 * 40 / 42)
        assert log(after.home / after.away) == pytest.approx(z + shift)
        assert shift > 0
        assert (after.home > after.away) == (p.home > p.away)
        assert after == pytest.approx(new.forecast(game(6, "B", "A"))[::-1])
        for model in (old, new):
            model.learn_day([result(9, -1, "A", "F")])
        # A had two matches on the earlier date. F entered with zero.
        assert new._match(game(10)).tour_exits == pytest.approx(1 / 5)
        assert new._tour.records == old._tour.records
        assert new._mix.calibration == old._mix.calibration
        new._mix.profile = old._mix.profile
        assert old.components(game(10)) == new.components(game(10))


@pytest.mark.parametrize("factor", [0.1, 1, 100])
def test_hockey_confidence_uses_current_season_totals_and_skips_missing_scores(factor):
    def match(day, home, away, margin, total, season="S"):
        g = result(day, margin * factor, home, away, season)
        return g._replace(total=None if total is None else total * factor)

    prior = [
        match(0, "B", "X", 2, 20, "past"),
        match(1, "A", "C", 1, 3),
        match(1, "D", "B", -2, 8),
        match(2, "D", "A", -1, None),
        match(2, "B", "E", 5, 4),
    ]
    model = Blend(prior, sport="ice-hockey")
    fixture = game(3, "A", "B", "S", False)
    m = model._match(fixture)
    expected = 0.20 * log((8 + 5 * 5.5) / (3 + 5 * 5.5))
    assert m.hockey_shift == pytest.approx(expected)
    assert model._match(game(3, "B", "A", "S", False)).hockey_shift == pytest.approx(-expected)
    for other in (
        game(3, "A", "B", "S"),
        game(3, "A", "E", "S", False),
        game(3, "A", "B", "T", False),
    ):
        assert model._match(other).hockey_shift == 0
    assert model._match(fixture) == m
    model.learn_day([match(3, "X", "Y", 2, 16)])
    assert model._match(game(4, "A", "B", "S", False)).hockey_shift == pytest.approx(
        0.20 * log((8 + 5 * 9) / (3 + 5 * 9))
    )


def test_hockey_confidence_caps_rate_difference_and_preserves_even_odds(monkeypatch):
    games = [result(i, 0, "A", "C")._replace(total=0) for i in range(10)]
    games.append(result(10, 1, "B", "D")._replace(total=11))
    model = Blend(games, sport="ice-hockey")
    m = model._match(game(12, neutral=False))
    assert m.hockey_shift == 0.10
    for home in (0.49, 0.5, 0.51, 0.8):
        q = Chances(home, 0, 1 - home)
        fixture = m._replace(
            quick=q, adaptive=q, margin_logit=None, hockey_losses=0, hockey_scoring=None
        )
        for draw in (0.08, 1 / 3, 0.50):
            monkeypatch.setattr(model._mix, "_draw", lambda *_, d=draw: d)
            before = model._mix.forecast(fixture._replace(hockey_shift=0))
            after = model._mix.forecast(fixture)
            z = log(before.home / before.away)
            delta = min(0.10, abs(z) / 2) if before.draw < 1 / 3 else 0.0
            assert after.draw == before.draw
            assert log(after.home / after.away) == pytest.approx(z + delta)
            assert [x == max(after) for x in after] == [x == max(before) for x in before]


@pytest.mark.parametrize("unit", [0.1, 1, 10])
def test_college_gaps_use_pre_date_scale_and_reset_with_the_opponents(unit):
    games = [
        result(0, 3 * unit, "A", "C"),
        result(1, -4 * unit, "A", "D"),
        result(2, 5 * unit, "B", "E"),
    ]
    model = Blend(games, sport="college-football")
    m = model._match(game(3, neutral=False))
    scale = sqrt(50 / 3)
    assert m.football.gap_shift == pytest.approx(-0.05 * (2 + 7 / scale) / 4)
    assert model._match(game(3, season="next", neutral=False)).football.gap_shift == 0
    model.learn_day([result(3, unit, "C", "D")])
    assert model._match(game(4, neutral=False)).football.gap_shift == 0
    model.learn_day([result(4, unit, "A", "C", "next")])
    model.learn_day([result(5, unit, "B", "D", "next")])
    assert model._match(game(6, season="next", neutral=False)).football.gap_shift == 0
    assert set(model._football.sizes) == {"A", "B", "C", "D"}


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_afl_balance_counts_earlier_non_neutral_roles_in_the_same_season(draws):
    def match(day, h, a, season="first"):
        return result(day, day, h, a, season, False)

    model = Blend(sport="australian-football", draws=draws)
    model.learn_day([match(1, "A", "C"), match(1, "A", "D"), result(1, 2, "B", "A")])
    assert model._match(game(2, neutral=False)).afl_balance == 0
    model.learn_day([match(2, "D", "B")])
    expected = 2 / 6 - 1 / 5 if draws == "auto" else 0
    for when in (90, 10):
        for home, away in (("A", "B"), ("B", "A")):
            fixture = game(when, home, away, neutral=False)
            m = model._match(fixture)
            assert m.afl_balance == pytest.approx(expected)
            before = model._mix.forecast(m._replace(afl_balance=0))
            after = model.forecast(fixture)
            assert after.draw == before.draw
            z = log(before.home / before.away)
            assert abs(log(after.home / after.away)) == pytest.approx(
                abs(z) + min(0.2 * expected, abs(z) / 2)
            )
    assert model._match(game(10)).afl_balance == 0
    assert model._match(game(10, season="next", neutral=False)).afl_balance == 0


@pytest.mark.parametrize("balance", [-1.5, 1.5])
@pytest.mark.parametrize("home", [0.1, 0.49, 0.5, 0.51, 0.9])
def test_afl_balance_limits_changes_and_preserves_joint_favorites(balance, home):
    p = Chances(home, 0, 1 - home)
    m = _Match(game(20), p, p, (6, 6), 20, 1, 1, "")
    mix = _Adjustments("australian-football", "auto")
    before = mix.forecast(m)
    after = mix.forecast(m._replace(afl_balance=balance))
    assert before.draw == after.draw
    z = log(before.home / before.away)
    change = min(0.15, abs(z) / 2)
    assert abs(log(after.home / after.away)) == pytest.approx(
        abs(z) + (change if balance > 0 else -change)
    )
    assert (before.home > before.away) == (after.home > after.away)
    if home == 0.5:
        assert before == after


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_baseball_runs_allowed_use_three_intervals_only_with_automatic_draws(draws):
    games = [result(i, {1: 10, 6: 6, 11: -8}.get(i, 2))._replace(total=10) for i in range(1, 16)]
    model = Blend(games, sport="baseball", draws=draws)
    for day, signal in ((16, 1 + 0.6 - 0.8), (19, 1 + 0.6), (22, 1), (23, 0)):
        c = game(day, neutral=False)
        m = model._match(c)
        expected = 0.08 * signal / 3 if draws == "auto" else 0
        assert m.runs_allowed == pytest.approx(expected)
        before = model._mix.forecast(m._replace(runs_allowed=0))
        after = model.forecast(c)
        z = log(before.home / before.away)
        assert after.draw == before.draw
        assert log(after.home / after.away) == pytest.approx(z + min(abs(z) / 2, expected))
    for skip in (
        game(16),
        game(16, season="next", neutral=False),
        game(16, "A", "C", neutral=False),
    ):
        assert model._match(skip).runs_allowed == 0
    model.learn_day([result(16, 5, "A", "B", "next")._replace(total=5)])
    assert model._match(game(17, season="next", neutral=False)).runs_allowed == 0


def test_baseball_runs_allowed_count_both_doubleheader_legs_but_use_neither_score():
    pair = [result(2, n)._replace(total=10) for n in (10, -6)]
    for ordered in (pair, pair[::-1]):
        model = Blend([result(1, 8)._replace(total=10)], sport="baseball")
        model.learn_day(ordered)
        for i in range(3, 7):
            model.learn_day([result(i, 2)])
            if i == 4:
                assert model._match(game(6, neutral=False)).runs_allowed == pytest.approx(
                    0.08 * 0.8 / 3
                )
            if i >= 5:
                assert model._match(game(i + 2, neutral=False)).runs_allowed == 0
        model.learn_day([result(7, 2)._replace(total=1)])
        assert model._match(game(8, neutral=False)).runs_allowed == 0


@pytest.mark.parametrize("home", [0.1, 0.49, 0.50, 0.51, 0.9])
@pytest.mark.parametrize("change", [-0.16, 0.16])
def test_baseball_runs_allowed_limit_even_large_changes(home, change):
    p = Chances(home, 0, 1 - home)
    m = _Match(game(20), p, p, (6, 6), 20, 1, 1, "")
    mix = _Adjustments("baseball", "auto")
    before = mix.forecast(m)
    after = mix.forecast(m._replace(runs_allowed=change))
    z = log(before.home / before.away)
    cap = min(0.10, abs(z) / 2)
    assert after.draw == before.draw
    assert log(after.home / after.away) == pytest.approx(z + max(-cap, min(cap, change)))
    assert [x == max(before) for x in before] == [x == max(after) for x in after]
