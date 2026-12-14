"""Offline controls for teammate, game and cross-sport evidence experiments."""

import numpy as np
import pytest

from research.teammates.blend import cdf, fit, mix
from research.teammates.control import controls, stability
from research.teammates.gamebook import revise as book
from research.teammates.locked import weights
from research.teammates.peers import revise
from research.teammates.roles import fixed
from research.teammates.stress import first
from research.teammates.transfer import MASK, SIGN, simple
from research.teamplay.games import bridge
from research.teamplay.players import update
from statseye.joint import ScoreGrid
from statseye.roster import roster


def test_batched_projection_is_equal_to_roster():
    club = np.arange(19) % 2
    p = np.linspace(0.25, 0.99, 19)
    q = np.linspace(0.81, 0.05, 19)
    updated = fixed(club, p, q)
    for k in [0, 1]:
        ix = np.flatnonzero(club == k)
        roles, _ = roster({str(i): (p[i], q[i]) for i in ix}, 5, preserve_play=True, unlisted=0.02)
        np.testing.assert_allclose(
            p[ix] * updated[ix], [r.start for r in roles.values()], atol=1e-12
        )


def test_mixture_preserves_joint_probabilities_with_unequal_appearances():
    a = (np.eye(3), np.array([0.2, 0.4, 0.9]))
    b = (np.eye(3)[::-1], np.array([0.7, 0.5, 0.1]))
    w = np.array([0, 0.4, 0.75])
    law = mix(a, b, w)
    np.testing.assert_allclose(cdf(law), cdf(a) * (1 - w[:, None]) + cdf(b) * w[:, None])
    np.testing.assert_allclose(law[1], (1 - w) * a[1] + w * b[1])


def test_online_fit_waits_for_release_and_shares_tied_deadline():
    cut = np.array([30, 10, 20, 20, 40])
    release = np.array([38, 20, 33, 33, 50])
    first = (np.tile([1.0, 0], (5, 1)), np.ones(5))
    second = (np.tile([0.0, 1], (5, 1)), np.ones(5))
    w = fit(cut, release, first, second, np.array([0, 1, 0, 0, 1]))
    np.testing.assert_allclose(w, [0.75, 0.5, 0.75, 0.75, 0.3])
    new = fit(cut, release, first, second, np.ones(5))
    np.testing.assert_array_equal(w[:4], new[:4])
    assert w[4] < new[4]


def test_remove_all_own_prices_matches_rebuilding_without_target():
    p = np.array([[0.25, 0.55, 0.2], [0.15, 0.22, 0.63]])
    play = np.array([0.85, 0.7])
    reserve = np.array([0.8, 0.2])
    target = np.array([0.15, 0.25, 0.45, 0.15])
    market = np.array([[0.6, 0.2, 0.2], [0.7, 0.2, 0.1]])
    laws, prob = revise(p, market, play, reserve, target)
    for i in range(len(p)):
        revised = market.copy()
        revised[i] = p[i]
        direct = bridge(revised, play, reserve, limit=3)
        m, q = update(revised, play, direct.marginals(target)[:-1])
        np.testing.assert_allclose(m[i], laws[i])
        assert q[i] == pytest.approx(prob[i])
        altered, _ = revise(p, revised, play, reserve, target)
        np.testing.assert_array_equal(altered[i], laws[i])
        assert not np.allclose(altered[1 - i], laws[1 - i])


def test_away_side_and_repeated_quotes():
    grid = ScoreGrid(4, 8)
    p = np.full(5, 0.2)
    base = grid.product(p, p)
    q = [("margin", 0.5, -1, 0.8, 0.02)]
    assert book(base, q, "total")[0] is base
    one = book(base, q, "all")[0]
    balanced = book(base, q * 4, "balanced")[0]
    np.testing.assert_allclose(one.mass, balanced.mass, atol=1e-10)
    assert 0.4 < one.probability(lambda h, a: a > h) < 0.8
    assert book(base, q * 4, "all")[0].probability(lambda h, a: a > h) > one.probability(
        lambda h, a: a > h
    )


def test_game_controls_respect_sign_and_missing_support():
    grid = ScoreGrid(40, 120)
    p = np.ones(81)
    p[40] = 0
    base = grid.normal(p / 80, 60, 18)
    for law in controls(base, [("margin", 9.5, -1, 0.5, 0.01), ("total", 60.5, 1, 0.5, 0.01)]):
        assert law.probability(lambda h, a: h == a) == 0
        assert law.probability(lambda h, a: a > h) > 0.5
    s = stability(np.array([1, 1, 2, 3]), np.array([-0.2, -0.3, 0.1, -0.05]))
    assert s["wins"] == 2 and s["worst_omission"] == pytest.approx(0.025)


def test_soccer_inversion_with_draws():
    q = np.array([0.5, 0.28, 0.22, 0.53])
    p = simple(q)
    assert (p * SIGN).sum() == pytest.approx(0.28)
    assert p[MASK[3]].sum() == pytest.approx(0.53)
    assert p[MASK[1]].sum() > 0
    np.testing.assert_allclose(p.T, simple(q[[2, 1, 0, 3]]), atol=1e-9)


def test_chosen_powers_have_no_access_to_pending_results():
    cut = np.array([30, 10, 20, 20, 40])
    ready = np.array([34, 20, 36, 36, 44])
    scores = np.log(np.tile([0.1, 0.2, 0.3, 0.4, 0.5], (5, 1)))
    w = weights(cut, ready, scores)
    np.testing.assert_allclose(w[1], 0.2)
    np.testing.assert_allclose(w[2], np.arange(1, 6) / 15)
    np.testing.assert_array_equal(w[3], w[2])
    np.testing.assert_array_equal(w[0], w[2])
    assert w[4, 4] > w[0, 4]
    scores[ready > 30] *= -1
    np.testing.assert_array_equal(weights(cut, ready, scores)[:4], w[:4])


def test_stress_policy_never_retries_after_missing_first_order():
    d = dict(
        event=np.array(["a", "a", "a", "b", "b", "c"]),
        cut=np.array([3, 1, 1, 2, 2, 1]),
        take=np.array([True, True, True, True, True, False]),
        edge=np.array([0.2, 0.07, 0.03, 0.06, 0.06, 0.07]),
        ticker=np.array(["x", "y", "z", "d", "a", "a"]),
        volume=np.array([8, 0, 5, 1, 1, 1]),
    )
    np.testing.assert_array_equal(np.flatnonzero(first(d)), [1, 4])
    np.testing.assert_array_equal(first(d), first(dict(d, volume=d["volume"][::-1])))
    d["take"][:] = False
    assert not first(d).any()
