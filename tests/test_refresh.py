"""An early price moved by later news."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from statseye.refresh import SOCCER, Shares, edge, refresh

PRICE, MODEL = (0.3, 0.27, 0.43), (0.28, 0.27, 0.45)


def chances(n):
    return st.lists(st.floats(0.02, 1), min_size=n, max_size=n).map(
        lambda v: tuple(x / sum(v) for x in v))


def test_nothing_new_leaves_the_price():
    still = Shares(news=0.5)
    assert refresh(PRICE, MODEL, shares=still) == pytest.approx(PRICE)
    assert refresh(PRICE, MODEL, MODEL, MODEL, shares=still) == pytest.approx(PRICE)


def test_good_news_for_home_helps_home():
    better = (0.22, 0.26, 0.52)
    up = refresh(PRICE, MODEL, MODEL, better, shares=SOCCER)
    same = refresh(PRICE, MODEL, MODEL, MODEL, shares=SOCCER)
    down = refresh(PRICE, MODEL, better, MODEL, shares=SOCCER)
    assert down[2] < same[2] < up[2] and up[0] < same[0] < down[0]


def test_a_whole_share_of_the_gap_is_the_model():
    assert refresh((0.4, 0.6), (0.3, 0.7), shares=Shares(0, gap=1)) == pytest.approx((0.3, 0.7))


@given(st.sampled_from([2, 3]).flatmap(lambda n: st.tuples(*[chances(n)] * 4)))
def test_it_is_fair_to_both_sides(four):
    new = refresh(*four, shares=SOCCER)
    assert sum(new) == pytest.approx(1) and min(new) >= 0
    turned = refresh(*(p[::-1] for p in four), shares=SOCCER)
    assert turned == pytest.approx(new[::-1], abs=1e-9)
    assert edge(four[0]) == pytest.approx(-edge(four[0][::-1]), abs=1e-9)


@pytest.mark.parametrize("bad", [
    lambda: refresh((0.5, 0.6), (0.5, 0.5), shares=SOCCER),
    lambda: refresh((0.5, 0.5), PRICE, shares=SOCCER),
    lambda: refresh(PRICE, MODEL, MODEL, shares=SOCCER),
    lambda: refresh((1.0,), (1.0,), shares=SOCCER),
    lambda: Shares(news=float("nan")),
])
def test_what_makes_no_sense_is_refused(bad):
    with pytest.raises(ValueError):
        bad()
