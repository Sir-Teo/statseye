"""A sport that finds its own settings (W616): no result is read early, and the search is steady."""

import random

import pytest

from research.climb.selftune import Played, fit, replay, surprise
from statseye.presets import untuned
from statseye.skill import Contest

DAY = 86400.0


def league(games=240, seed=3):
    rng, out = random.Random(seed), []
    skill = {f"team:{i}": rng.gauss(0, 6) for i in range(8)}
    for i in range(games):
        a, b = rng.sample(sorted(skill), 2)
        at = i * DAY / 4
        margin = float(round(skill[a] - skill[b] + 2 + rng.gauss(0, 10))) or 1.0
        out.append(Played(Contest(f"g{i}", at, str(i // 120), {a: 1.0}, {b: 1.0}), margin, at + DAY / 8))
    return out


START = untuned(12, odds=False)


def test_a_forecast_does_not_change_with_what_came_after():
    games = league()
    whole = replay(games, START)[0]
    part = replay(games[:100], START)[0]
    assert [f.chances for _, f in whole[:100]] == [f.chances for _, f in part]
    turned = [g._replace(margin=-g.margin) if i >= 100 else g for i, g in enumerate(games)]
    assert [f.chances for _, f in replay(turned, START)[0][:101]] == [f.chances for _, f in whole[:101]]


def test_a_result_out_before_its_contest_is_refused():
    g = league(2)
    with pytest.raises(ValueError, match="after its contest"):
        replay([g[0]._replace(ready=g[0].contest.at), g[1]], START)


def test_the_search_is_steady_and_does_not_mind_the_order():
    games = league()
    a, b = fit(games, START, rounds=2), fit(games[::-1], START, rounds=2)
    assert a.settings == b.settings and a.after == b.after
    assert a.after <= a.before


def test_leaving_the_start_costs():
    games = league()
    assert fit(games, START, rounds=0).settings == START
    near, far = fit(games, START, give=1e-3, rounds=3), fit(games, START, give=1.0, rounds=3)
    assert near.settings.noise == pytest.approx(START.noise, rel=0.02)
    assert far.after <= near.after


def test_the_check_keeps_the_start_unless_games_held_back_do_better():
    found = fit(league(), START, check=1 / 3, rounds=2)
    was, now = found.check
    assert found.kept == (now < was)
    assert found.kept or found.settings == START


def test_the_loss_counts_a_level_score_half_each_way_where_there_is_no_draw():
    game = league(1)[0]
    told = replay([game], START)[0][0][1]
    level = surprise(game._replace(margin=0.0), told)
    assert level == pytest.approx((surprise(game._replace(margin=1.0), told)
                                   + surprise(game._replace(margin=-1.0), told)) / 2)
