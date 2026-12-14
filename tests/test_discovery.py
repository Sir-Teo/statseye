import numpy as np
import pytest

from statseye.discovery import quote_change, revision
from statseye.execution import PaperCosts


def test_move_can_come_from_one_vanishing_side():
    v = quote_change([[0.51, 0.5]] * 3, [[0.9, 0.5], [np.nan, np.nan], [0.51, 0.5]])
    np.testing.assert_allclose(v.midpoint, [0.195, 0, 0])
    np.testing.assert_array_equal(v.spread, [0] * 3)
    np.testing.assert_array_equal(v.net, [0] * 3)
    np.testing.assert_array_equal(v.observed, [True, False, True])


def test_sign_and_debits_match_individual_units():
    rng = np.random.default_rng(411)
    x, y = rng.uniform(0.1, 0.9, (2, 500))
    a = np.column_stack((x + 0.005, 1.005 - x))
    b = np.column_stack((y + 0.01, 1.01 - y))
    costs = PaperCosts(rate=0.0175, ticks=1000)
    v = quote_change(a, b, costs=costs)
    expected = []
    for one, two in zip(a, b, strict=True):
        positive = max(0, 1 - costs.debit(one[0]) - costs.debit(two[1]))
        negative = max(0, 1 - costs.debit(one[1]) - costs.debit(two[0]))
        expected.append(positive - negative)
    np.testing.assert_allclose(v.net, expected, rtol=0, atol=1e-12)
    np.testing.assert_allclose(
        v.spread, np.sign(y - x) * np.maximum(0, abs(y - x) - 0.015), rtol=0, atol=1e-12
    )
    reverse = quote_change(b, a, costs=costs)
    np.testing.assert_allclose(v.net, -reverse.net, atol=1e-12)


@pytest.mark.parametrize("bad", [[0.3, 0.4], [0, 1], [0.5, np.nan], [1, 0.5], [0.2, np.inf]])
def test_one_sided_or_crossed_is_invalid(bad):
    with pytest.raises(ValueError):
        quote_change([[0.5, 0.51]], [bad])


def test_attribution_telescope_is_independent_of_checkpoint():
    q = np.array([0.5, 0.22, 0.7])
    p = np.array([0.45, 0.26, 0.71])
    y = np.array([1, 0.7, 1])
    for z in (p, q, y):
        r = revision(q, p, z, y)
        np.testing.assert_allclose(r.gain, (q - y) ** 2 - (p - y) ** 2, rtol=0, atol=1e-12)
    np.testing.assert_array_equal(r.remaining, np.zeros_like(y))
