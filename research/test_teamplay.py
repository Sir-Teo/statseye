"""Offline checks for the W199–204 experiment, without NBA archives."""

import numpy as np
import pytest

from research.teamplay.data import reserve
from research.teamplay.games import bridge, weights
from research.teamplay.players import scale, update
from research.teamplay.scenario import simulate
from statseye.joint import ScoreGrid
from statseye_lab.team import TeamAllocation


def test_updates_wait_for_release_including_simultaneous_decisions():
    cut = np.array([30, 10, 20, 20, 40])
    ready = np.array([31, 20, 35, 35, 45])
    gap = np.array([9, 4, 3, 3, 10])
    p = reserve(cut, ready, gap)
    np.testing.assert_array_equal(p[0], p[2])
    np.testing.assert_array_equal(p[2], p[3])
    assert p[1, 4] == pytest.approx(1 / (128 * 11))
    assert p[2, 4] == pytest.approx((1 + 1 / 128) / 12)
    w = weights(cut, ready, np.log(gap))
    np.testing.assert_allclose(w[:4], [0.8, 0.5, 0.8, 0.8])
    assert w[4] > 0.8
    for fn in (weights, reserve):
        np.testing.assert_array_equal(
            fn(cut, ready, gap)[:4], fn(cut, ready, np.where(ready > 30, 0, gap))[:4]
        )


def test_scaling_preserves_mass_and_treats_last_cell_as_overflow():
    p = np.eye(32)[[6, 6, 6, 31, 0]]
    shifted = scale(p, np.array([1, 0.5, 1.5, 1.5, 1.5]))
    np.testing.assert_allclose(shifted @ np.arange(32), [6, 3, 9, 31, 0], atol=1e-10)
    np.testing.assert_allclose(shifted.sum(1), 1)
    assert shifted[1, 0] == pytest.approx(1 / 64)
    assert shifted[2, 6] == pytest.approx(np.exp(-3))


def test_backtest_agrees_with_team_interface():
    q = np.array([0.4, 0.8, 1.0])
    p = np.array([[0.3, 0.4, 0.3], [0.6, 0.4, 0], [0, 0.7, 0.3]])
    other = [0.8, 0.2]
    target = [0, 0.2, 0.25, 0.25, 0.25, 0.05]
    expected, laws, residual = TeamAllocation(q, p, other).revise(target)
    *parts, extra = bridge(p, q, other).marginals(target)
    rows, estimated = update(p, q, parts)
    np.testing.assert_allclose(estimated, expected)
    np.testing.assert_allclose(rows, laws)
    np.testing.assert_allclose(extra, residual)


def fixture():
    grid = ScoreGrid(8, 16)
    ref = grid.product(np.full(13, 1 / 13), np.full(13, 1 / 13))
    sides = {}
    for name in ("home", "away"):
        raw = {k: np.full((6, 7), 1 / 7) for k in ("pts", "reb", "ast", "fg3m")}
        sides[name] = dict(
            team=name,
            pid=np.array([name + str(i) for i in range(6)]),
            minutes=np.full(6, 30.0),
            chance=np.full(6, 0.8),
            raw=raw,
            reserve=np.array([0.9, 0.1]),
        )
    return dict(
        event="sample",
        cut=1,
        reference=ref,
        risk=np.full_like(ref.mass, 0.2),
        sides=sides,
        cube=np.full((3, 3, 3), 1 / 27),
    )


def test_scenario_is_repeatable_and_honors_status_on_both_sides():
    config = fixture()
    overrides = {"away1": 0.0, "home2": 1.0}
    result, a = simulate(config, overrides, 1000, 52)
    again, b = simulate(config, overrides, 1000, 52)
    assert result == again
    for k in a:
        np.testing.assert_array_equal(a[k], b[k])
    assert set(a["duration"]) == {48, 53}
    assert not a["away_active"][:, 1].any()
    assert a["home_active"][:, 2].all()
    assert not a["away_pra"][:, 1].any()
    assert (a["home_score"] != a["away_score"]).all()
    for side in ("home_", "away_"):
        np.testing.assert_array_equal(
            a[side + "score"], a[side + "pts"].sum(1) + a[side + "unlisted_points"]
        )
        np.testing.assert_allclose(
            5 * a["duration"], a[side + "minutes"].sum(1) + a[side + "unlisted_minutes"]
        )
    assert config["sides"]["away"]["chance"][1] == 0.8


@pytest.mark.parametrize("changes", [{"bad": 0}, {"home1": 1.01}, {"away1": np.nan}])
def test_bad_scenario_rejected(changes):
    with pytest.raises(ValueError):
        simulate(fixture(), changes, 100, 1)


def test_halves_share_exactly_one_total_and_match_poisson_splitting():
    from research.teamplay.transfer import grade

    x, err = grade(np.array([1.0, 2.0, 1.5, 1 / 3, 2 / 3]), np.array([1, 2]))
    assert err < 1e-10
    np.testing.assert_allclose(x[1], x[2])
    assert np.exp(x[1][2] - x[1][0]) == pytest.approx(4 / 9)


def test_soccer_fixtures_wait_for_release_and_isolate_leagues():
    from research.teamplay.transfer import forecast

    data = dict(
        day=np.array([1, 2, 3, 4]),
        teams=np.array([["x", "y"]] * 4),
        league=np.array(["east", "east", "east", "west"]),
        goals=np.zeros((4, 2, 2)),
    )
    p = forecast(data)
    data["goals"][0, 0, 0] = 3
    revised = forecast(data)
    assert revised[2, 0, 0] > p[2, 0, 0]
    np.testing.assert_array_equal(p[[0, 1, 3]], revised[[0, 1, 3]])
    np.testing.assert_array_equal(forecast(data, delay=4)[2], p[0])


@pytest.mark.parametrize("probability", [0.0, 0.4, 1.0])
def test_fixed_mixture_holds_probability_and_keeps_active_zeros(probability):
    from research.teamplay.status import fixed

    p = np.array([[0.25, 0.75], [0.5, 0.5]])
    q = np.array([probability, 1.0])
    target = np.array([0.6, 0.4])
    v, w = fixed(p, q, np.array([1.0]), target, 0)
    assert w[0] == pytest.approx(probability)
    assert w[1] == pytest.approx(1.0)
    assert w @ v[:, 1] == pytest.approx(0.4)
    if probability:
        assert v[0, 0] == pytest.approx(0.7)
