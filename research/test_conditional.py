import numpy as np
import pytest

from research.conditional import adaptive, aggregate, forecast, sports, transfer


def test_last_seen_one_sided_book_and_cutoff():
    bars = np.full((3, 26, 5), np.nan)
    bars[:, :, 4] = 0
    bars[:, 14] = [0.51, 0.50, 0, 1, 1]
    bars[1, 16] = [0.52, np.nan, 0, 1, 1]
    bars[2, 16] = [0.55, 0.51, 0, 1, 1]
    bars[:, 17] = [0.01, 1.0, 0, 1, 1]
    q, var = forecast.snapshot(bars, 14)
    np.testing.assert_allclose(q, [0.505, np.nan, np.nan])
    np.testing.assert_allclose(var, [3.0, 1.0, 1.0])
    bars[:, 17:] = 0
    np.testing.assert_array_equal(forecast.snapshot(bars, 14)[0], q)


def test_leave_one_stat_out_inside_event_and_player():
    tab = dict(
        t30=np.full(5, 10),
        event=np.array(["a", "a", "a", "b", "a"]),
        pid=np.array([1, 1, 1, 1, 2]),
        stat=np.array(["pts", "pts", "ast", "ast", "ast"]),
        known=np.ones(5, bool),
        W24=np.array([0.6, 0.4, 0.5, 0.5, 0.5]),
    )
    d = dict(tab, index=np.arange(5))
    tables = np.ones((1, 5, 5, 6, 6))
    corr = np.eye(5)
    corr[0, 2] = corr[2, 0] = 0.7
    s = np.array([10]), tables, corr[None]
    q = np.array([0.7, 0.5, 0.7, 0.6, 0.8])
    model, counts, audit = forecast.recover(d, tab, q, np.ones(5), s, audit=True)
    assert audit["direct_checks"] == 30
    np.testing.assert_array_equal(counts["cross"], [1, 1, 2, 0, 0])
    altered = forecast.recover(
        d, tab, np.array([np.nan, 0.3, 0.7, 0.1, 0.1]), np.array([3.0, 4.0, 1.0, 2.0, 1.0]), s
    )[0]
    for name in ("normal_cross", "binary_cross"):
        np.testing.assert_array_equal(model[name][:2], altered[name][:2])
        np.testing.assert_array_equal(model[name][3:], tab["W24"][3:])
    assert model["normal_cross"][0] > 0.6


@pytest.mark.parametrize("by_stat", [True, False])
def test_adaptive_weight_release_and_ties(by_stat):
    d = dict(
        cut=np.array([1, 2, 3, 3]),
        ready=np.array([3, 4, 5, 6]),
        paid=np.array([1.0, 0, 0, 1]),
        midpoint=np.full(4, 0.5),
        stat=np.array(["p", "p", "p", "r"]),
    )
    p = dict(normal_all=np.array([0.7, 0.7, 0.7, 0.7]))
    _, w = adaptive.adaptive(d, p, by_stat=by_stat)
    expected = (0.2 + 0.2 * 0.5) / (2 + 0.2**2)
    np.testing.assert_allclose(w, [0.1, 0.1, expected, 0.1 if by_stat else expected])
    np.testing.assert_allclose(adaptive.adaptive(d, p, by_stat=by_stat, lag=1)[1], 0.1)
    changed = dict(d, paid=np.ones(4))
    np.testing.assert_array_equal(adaptive.adaptive(changed, p, by_stat=by_stat)[1], w)


def test_missing_model_reverts_to_midpoint():
    p = np.array([0.3, np.nan])
    d = dict(midpoint=np.array([0.5, 0.45]), W24=p)
    result = transfer.fixed(d, dict.fromkeys(("normal_all", "normal_sibling", "normal_cross"), p))
    for v in result.values():
        np.testing.assert_allclose(v, [0.48, 0.45])


def test_poisson_inverse_and_home_away_symmetry():
    mu = np.array([[1.4, 0.8], [0.8, 1.4], [1.0, 1.0]])
    q = np.column_stack((sports.home_win(mu), 1 - sports.pdtr(2, mu.sum(1))))
    np.testing.assert_allclose(sports.invert(q), mu, atol=1e-9)
    corr = sports.correlation([2.0, 2.0])
    assert corr[0, 2] == -corr[1, 2]
    assert corr[0, 3] == corr[1, 3]
    np.testing.assert_allclose(np.diag(corr), 1)
    for sport in sports.RULES:
        np.testing.assert_allclose(sports.mass(mu, sport).sum(-1), 1)


def test_other_leagues_and_unreleased_scores_do_not_change_prior():
    d = dict(
        cut=np.array([0, 1, 45000, 45000, 45001]),
        league=np.array(["a", "a", "b", "a", "a"]),
        home=np.full(5, "H"),
        away=np.full(5, "A"),
        neutral=np.zeros(5, bool),
        score=np.tile([3, 1], (5, 1)),
    )
    mu, level = sports.replay(d, "soccer")
    np.testing.assert_array_equal(mu[:3], np.tile(mu[0], (3, 1)))
    assert mu[3, 0] > mu[0, 0]
    assert level[4] > level[3]
    later, _ = sports.replay(d, "soccer", delay=2)
    np.testing.assert_array_equal(later, np.tile(mu[0], (5, 1)))


def test_overflow_mass_preserved():
    p = np.array([0.1, 0.4, 0.2, 0.3])
    np.testing.assert_allclose(aggregate.collapse(p, 3), [0.1, 0.4, 0.5])
    np.testing.assert_allclose(p, [0.1, 0.4, 0.2, 0.3])
