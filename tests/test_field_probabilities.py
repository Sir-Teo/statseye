"""The four forecasts of a field all describe races with at least one finisher."""

from itertools import product
from math import prod

import pytest

pytest.importorskip("numpy")

import numpy as np

from statseye.race import Field


def forecast(drops, speed):
    n = len(drops)
    return Field("Cup", tuple("ABCDE"[:n]), np.array(speed), np.zeros((n, n)), np.array(drops))


def test_two_equal_starters_with_different_chances_of_dropping_out():
    # A alone finishes 3/8 of the time, B alone 1/8 and both 3/8.
    # The remaining 1/8 with no winner is outside all the forecasts.
    told = forecast([0.25, 0.5], [0, 0])
    assert told.win == pytest.approx({"A": 4.5 / 7, "B": 2.5 / 7})
    assert told.out == pytest.approx({"A": 1 / 7, "B": 3 / 7})
    assert told.top(2) == told.top(3) == pytest.approx({"A": 6 / 7, "B": 4 / 7})
    assert told.drops.tolist() == [0.25, 0.5]  # Inputs for independent draws.


@pytest.mark.parametrize("drops", [[0, 0], [0.85, 0.15], [0.98, 0.97], [1, 0.9]])
def test_two_starters_only_have_a_first_and_a_second_place(drops):
    told = forecast(drops, [1, -1])
    assert sum(told.win.values()) == pytest.approx(1)
    for name in told.names:
        assert told.win[name] <= told.top(2)[name]
        assert told.top(3)[name] + told.out[name] == pytest.approx(1)
        assert told.places[name] == pytest.approx(2 - told.win[name])


def test_all_finish_orders_when_the_fastest_remaining_starter_always_wins():
    drops = [0.8, 0.6, 0.9, 0.75]
    told = forecast(drops, [60, 40, 20, 0])  # Gaps large enough for no overlap.
    # Enumerate the 15 possible sets of finishers, independently of the integration.
    n = len(drops)
    top = np.zeros((n, n))
    place = np.zeros(n)
    for stayed in product((False, True), repeat=n):
        if not any(stayed):
            continue
        chance = prod(1 - d if s else d for s, d in zip(stayed, drops, strict=True))
        chance /= 1 - prod(drops)
        for i, finished in enumerate(stayed):
            if finished:
                before = sum(stayed[:i])
                top[before:, i] += chance
                place[i] += (1 + before) * chance
            else:
                place[i] += (sum(stayed) + 1 + n) / 2 * chance
    for k, probabilities in enumerate(top, 1):
        assert list(told.top(k).values()) == pytest.approx(probabilities)
    assert list(told.out.values()) == pytest.approx(1 - top[-1])
    assert list(told.places.values()) == pytest.approx(place)


def test_a_clear_favourite_cannot_win_more_often_than_they_finish():
    # Three evenly matched runners-up can expose small errors in grid integration.
    told = forecast([0.1, 0.2, 0.3, 0.4], [30, 0, 0, 0])
    assert sum(told.win.values()) == pytest.approx(1)
    assert sum(told.places.values()) == pytest.approx(10)
    for name in told.names:
        chances = [told.top(k)[name] for k in range(1, 5)]
        assert chances == sorted(chances)
        assert chances[-1] + told.out[name] == pytest.approx(1)


def test_almost_no_chance_of_a_finisher_and_none_at_all():
    rare = forecast([1, np.nextafter(1.0, 0.0), 1], [1, 0, 1])
    assert rare.win == {"A": 0, "B": 1, "C": 0}
    assert rare.out == {"A": 1, "B": 0, "C": 1}
    assert rare.places == pytest.approx({"A": 2.5, "B": 1, "C": 2.5})
    with pytest.raises(ValueError, match="possible finisher"):
        forecast([1, 1], [0, 0]).top(1)
