"""Two entrants in the same forecast, allowing for a finisher elsewhere."""

from dataclasses import replace
from math import erfc

import pytest

pytest.importorskip("numpy")

import numpy as np

from statseye.race import LUCK, Field, Rival


def forecast(drops, means=None):
    n = len(drops)
    return Field("Final", tuple("ABCDEFG"[:n]), np.zeros(n) if means is None else np.array(means),
                 np.zeros((n, n)), np.array(drops, dtype=float))


def test_the_rest_of_the_field_affects_whether_both_can_drop_out():
    pair = forecast([0.8, 0.6])
    a = pair.rivals("A")["B"]
    assert a.ahead == pytest.approx(pair.win["A"])
    assert a.behind == pytest.approx(pair.win["B"])
    assert a.both_out == 0
    assert a.if_both == 0.5
    field = forecast([0.8, 0.6, 0])
    assert field.rivals("A")["B"][:4] == pytest.approx((0.16, 0.36, 0.48, 0.5))
    assert field.rivals("B")["A"][:4] == pytest.approx((0.36, 0.16, 0.48, 0.5))


@pytest.mark.parametrize("n", range(2, 8))
def test_reverse_comparisons_and_place_totals(n):
    rng = np.random.default_rng(468 + n)
    f = forecast(rng.random(n), rng.normal(size=n))
    factors = rng.normal(size=(n, 3))
    f = replace(f, cov=factors @ factors.T)
    pairs = {name: f.rivals(name) for name in f.names}
    places = f.places
    for a, others in pairs.items():
        assert list(others) == [b for b in f.names if b != a]
        place = 1
        for b, p in others.items():
            reverse = pairs[b][a]
            assert p.ahead == pytest.approx(reverse.behind)
            assert sum(p[:3]) == pytest.approx(1)
            assert p.both_out == pytest.approx(reverse.both_out)
            assert p.if_both + reverse.if_both == pytest.approx(1)
            if n <= 4:
                assert p.independent_if_both is None
                place += p.behind
            else:
                assert p.independent_if_both + reverse.independent_if_both == pytest.approx(1)
                j = f.names.index(a)
                # The larger table uses independent deviations for each finisher.
                place += (1 - f.out[b]) * (f.drops[j] + (1 - f.drops[j]) * reverse.independent_if_both)
                assert p.ahead <= 1 - f.out[a] + 1e-15
                assert p.behind <= 1 - f.out[b] + 1e-15
            place += p.both_out / 2
        assert place == pytest.approx(places[a], abs=1e-9)


def test_shared_team_variation_cancels_even_in_a_large_field():
    field = forecast([0] * 5, [3, 0, -10, -10, -15])
    teams = np.array([0, 0, 1, 1, 1])
    shared = replace(field, cov=4.0 * (teams[:, None] == teams))
    pair = shared.rivals("B")["A"]
    assert pair.if_both == field.rivals("B")["A"].if_both
    assert pair.ahead == pytest.approx(0.5 * erfc(3 / (2 * LUCK)))
    assert pair.independent_if_both > pair.ahead + 0.1
    assert pair.ahead != pytest.approx(shared.ahead("B", "A"))
    # A common offset cannot affect either comparison.
    assert replace(shared, cov=shared.cov + 30).rivals("B")["A"] == pytest.approx(pair)


def test_certain_nonfinishers_do_not_set_the_method_or_shift_the_centre():
    f = forecast([1, 0.5, 1, 0, 0, 0, 0], [100, 1, 70, 4, 3, 2, 0])
    f = replace(f, cov=np.diag([100, 1, 20, 1, 2, 3, 4]))
    assert f.rivals("A")["C"] == Rival(0, 0, 1, None, None)
    assert f.rivals("B")["C"] == Rival(0.5, 0, 0.5, None, None)
    assert f.rivals("B")["D"] == f._possible.rivals("B")["D"]
    assert f.rivals("B")["D"].independent_if_both is not None
    f = replace(f, drops=np.array([1, 0.5, 1, 0, 0, 0, 1]))
    assert f.rivals("B")["D"].independent_if_both is None


def test_small_chances_are_evaluated_directly_in_both_tails():
    rare = 2**-53
    f = forecast([0.1, 0.1, 1 - rare])
    assert f.rivals("A")["B"].both_out == pytest.approx(0.01 * rare / 0.99, abs=1e-33)
    f = forecast([1 - rare] * 3)
    assert f.rivals("B")["C"][:3] == pytest.approx([1 / 3] * 3)
    f = forecast([0, 0], [20, 0])
    small = 0.5 * erfc(20 / (2 * LUCK))
    assert f.rivals("A")["B"].behind == pytest.approx(small, rel=1e-12, abs=0)
    assert f.rivals("B")["A"].ahead == pytest.approx(small, rel=1e-12, abs=0)


def test_no_rival_wrong_name_and_no_possible_finisher():
    assert forecast([0]).rivals("A") == {}
    with pytest.raises(ValueError, match="No entrant"):
        forecast([0, 0]).rivals("C")
    with pytest.raises(ValueError, match="finisher"):
        forecast([1, 1]).rivals("A")
