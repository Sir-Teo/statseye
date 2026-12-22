"""Past meetings and late form as factors."""

import pytest

from statseye.recall import DAY, Recall


def test_a_result_counts_only_once_it_is_ready():
    r = Recall()
    r.add("a", "b", 0.4, 1, at=0, ready=2 * DAY)
    assert r.factors("a", "b", DAY, DAY)["met"] == 0
    f = r.factors("a", "b", 3 * DAY, 2 * DAY)
    assert f["met"] == pytest.approx(0.6 / 2)
    assert f["lately"] == pytest.approx(2 * 0.6 / 4)


def test_changing_the_sides_changes_only_the_sign():
    r = Recall()
    for day, (h, a, came) in enumerate([("a", "b", 1), ("b", "a", 1), ("c", "a", 0), ("b", "c", 1)]):
        r.add(h, a, 0.3, came, day * DAY, day * DAY + 1, 0.4)
    one, two = (r.factors(*s, 5 * DAY, 5 * DAY) for s in (("a", "b"), ("b", "a")))
    assert any(one.values())
    assert one == pytest.approx({k: -v for k, v in two.items()})


def test_old_form_is_forgotten_and_old_meetings_are_not():
    r = Recall()
    r.add("a", "b", 0.5, 1, 0, 1)
    f = r.factors("a", "b", 100 * DAY, 100 * DAY)
    assert f["lately"] == f["longer"] == f["played"] == f["layoff"] == 0
    assert f["met"] == 0.25


def test_a_past_price_is_kept_beside_the_result():
    r = Recall()
    r.add("a", "b", 0.5, 0, 0, 1, price=0.7)
    f = r.factors("b", "a", DAY, DAY)
    assert f["met"] == pytest.approx(0.25)
    assert f["priced_met"] == pytest.approx(-0.1)
    assert f["priced_lately"] == pytest.approx(-2 * 0.2 / 4)
    with pytest.raises(ValueError):
        r.add("a", "b", 0.5, 0, 0, 1, price=70)


def test_an_expected_win_adds_little_and_bad_input_is_refused():
    r = Recall()
    r.add("a", "b", 0.99, 1, 0, 1)
    assert 0 < r.factors("a", "b", DAY, DAY)["met"] < 0.01
    for bad in (dict(chance=1.2, came=1, at=0, ready=1), dict(chance=0.5, came=1, at=2, ready=1)):
        with pytest.raises(ValueError):
            r.add("a", "b", **bad)


def test_the_example_in_the_guide():
    past = Recall()
    past.add("ana", "bea", chance=0.40, came=1, at=0, ready=DAY, price=0.45)
    assert past.factors("ana", "bea", at=7 * DAY, cut=7 * DAY)["met"] == pytest.approx(0.3)
