"""The four forecasts of a field all describe races with at least one finisher."""

from dataclasses import replace
from itertools import product
from math import asin, pi, prod, sqrt
from statistics import NormalDist

import pytest

pytest.importorskip("numpy")

import numpy as np

from statseye.race import LUCK, Field, Race, Races, Settings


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


def correlated(n):
    loadings = np.array([[1.5, 0.0], [-1.2, 0.4], [0.6, 1.4], [0.0, 1.7], [1.1, 0.9]])[:n]
    return Field(
        "Cup",
        tuple("ABCDE"[:n]),
        np.array([1.0, -0.8, 0.4, 2.0, 0.3])[:n],
        loadings @ loadings.T,
        np.array([0.2, 0.6, 0.4, 0.85, 0.01])[:n],
    )


def faster(field, i, j):
    """The difference of two joint normal speeds plus independent race luck."""
    c = field.cov
    sigma = sqrt(c[i, i] + c[j, j] - 2 * c[i, j] + 2 * LUCK**2)
    return NormalDist().cdf((field.mean[i] - field.mean[j]) / sigma)


@pytest.mark.parametrize("a,b", [(0, 0), (0.25, 0.6), (1, 0.9), (1 - 2**-44, 1 - 2**-46)])
def test_two_starters_win_by_their_normal_difference_or_finishing_alone(a, b):
    told = replace(correlated(2), drops=np.array([a, b]))
    only_a, only_b, both = (1 - a) * b, a * (1 - b), (1 - a) * (1 - b)
    some = only_a + only_b + both
    p = (only_a + both * faster(told, 0, 1)) / some
    assert told.win == pytest.approx({"A": p, "B": 1 - p}, abs=1e-12)
    assert told.places == pytest.approx({"A": 2 - p, "B": 1 + p}, abs=1e-12)
    assert told.top(2) == pytest.approx({"A": (1 - a) / some, "B": (1 - b) / some})


def test_pair_stays_symmetric_when_a_finisher_is_very_rare():
    almost = np.nextafter(1.0, 0.0)
    told = forecast([almost, almost], [0, 0])
    assert told.ahead("A", "B") == told.ahead("B", "A") == pytest.approx(0.5)


def test_shared_team_changes_a_third_starters_win_and_top_two_chances():
    own, team = 0.5, 2.0
    model = Races(Settings({"own": own, "team": team}, drift=0, keep=1))
    field = Race("Cup", 0, "s", {"A": ["team:Red"], "B": ["team:Red"], "C": ["team:Blue"]})
    told = model.forecast(field)
    # C wins if C-A and C-B are both positive. For two centred normals
    # that quadrant probability depends only on their correlation.
    individual = own**2 + LUCK**2
    rho = (2 * team**2 + individual) / (2 * (team**2 + individual))
    p = 0.25 + asin(rho) / (2 * pi)
    win = {"A": (1 - p) / 2, "B": (1 - p) / 2, "C": p}
    assert told.win == pytest.approx(win, abs=1e-6)
    # Reversing every speed has the same law, so P(last) equals P(first).
    assert told.top(2) == pytest.approx({name: 1 - q for name, q in win.items()}, abs=1e-6)


def test_expected_places_average_over_all_sets_of_finishers_and_pairwise_gaps():
    told = correlated(3)
    expected = np.zeros(3)
    for finished in product((False, True), repeat=3):
        if not any(finished):
            continue
        p = prod(1 - d if f else d for f, d in zip(finished, told.drops, strict=True))
        p /= 1 - prod(told.drops)
        for i, stays in enumerate(finished):
            if stays:
                ahead = sum(faster(told, j, i) for j in range(3) if finished[j] and j != i)
                expected[i] += p * (1 + ahead)
            else:
                expected[i] += p * (sum(finished) + 1 + 3) / 2
    assert list(told.places.values()) == pytest.approx(expected, abs=1e-12)


def test_three_starters_retain_every_place_even_with_highly_correlated_speeds():
    loadings = np.array([2000.0, -2000.0, -2000.0])
    told = replace(
        forecast([0.0, 0.0, 0.0], [1.0, 0.3, -1.8]),
        cov=np.outer(loadings, loadings),
    )
    assert sum(told.win.values()) == pytest.approx(1, abs=1e-12)
    assert sum(told.top(2).values()) == pytest.approx(2, abs=1e-12)
    assert sum(told.places.values()) == pytest.approx(6, abs=1e-12)


def test_larger_fields_use_the_same_approximation_for_wins_and_mean_places():
    # The two fast entrants share a team. Mixing exact mean places with
    # independent win probabilities can give the favourite an impossible rank.
    team = np.array([[2, 0], [2, 0], [0, 2], [0, 2], [0, 2]], dtype=float)
    told = replace(forecast([0.0] * 5, [3.0, 0.0, -10.0, -10.0, -15.0]), cov=team @ team.T)
    assert told.places["A"] >= 2 - told.win["A"]


@pytest.mark.parametrize("n", [2, 3, 4, 5])
def test_common_speed_and_common_random_noise_leave_every_rank_unchanged(n):
    told = correlated(n)
    # Adding the same random variable to everyone adds its variance to
    # every covariance entry. It cancels out of every speed difference.
    shifted = replace(told, mean=told.mean + 10, cov=told.cov + 25)
    for k in range(1, n + 1):
        assert shifted.top(k) == pytest.approx(told.top(k), abs=1e-9)
    assert shifted.places == pytest.approx(told.places, abs=1e-9)


@pytest.mark.parametrize("team", [0.0, 2.0, 50.0, 1e8])
def test_three_teammates_and_an_outsider_have_known_first_and_last_chances(team):
    # The three differences between D and the others have equal correlation.
    # The probability they are all positive is the Gaussian orthant formula.
    own = 0.5
    model = Races(Settings({"own": own, "team": team}, drift=0, keep=1))
    entries = {n: ["team:Red" if n != "D" else "team:Blue"] for n in "ABCD"}
    told = model.forecast(Race("Heat", 0, "s", entries))
    v = own**2 + LUCK**2
    rho = (2 * team**2 + v) / (2 * team**2 + 2 * v)
    p = 1 / 8 + 3 * asin(rho) / (4 * pi)
    tol = 1e-8 if team > 1e6 else 1e-12
    assert told.win["D"] == pytest.approx(p, abs=tol)
    assert told.top(2)["D"] == pytest.approx(0.5, abs=tol)
    assert told.top(3)["D"] == pytest.approx(1 - p, abs=tol)
    assert sum(told.win.values()) == pytest.approx(1, abs=tol)
    assert list(told.places.values()) == pytest.approx([2.5] * 4, abs=tol)


def test_reassigning_teammates_matters_even_with_the_same_marginal_variances():
    def pairs(labels):
        shared = np.equal.outer(list(labels), list(labels))
        return replace(forecast([0.0] * 4, [2, 0, -4, -6]), cov=4.0 * shared)

    together, apart = pairs("XXYY"), pairs("XYXY")
    # B must beat A to win. A shared team effect cancels from that comparison.
    assert together.win["B"] <= faster(together, 1, 0)
    assert together.win["A"] > apart.win["A"] + 0.1
    for field in (together, apart):
        for name in field.names:
            missed = sum(1 - field.top(k)[name] for k in range(1, 4))
            assert field.places[name] == pytest.approx(1 + missed, abs=1e-12)


def test_four_starters_with_dropouts_match_pairwise_means_and_rank_totals():
    field = correlated(4)
    stay = 1 - field.drops
    some = 1 - prod(field.drops)
    for i, name in enumerate(field.names):
        ahead = sum(stay[j] * faster(field, j, i) for j in range(4) if j != i)
        out = field.drops[i] * (stay.sum() - stay[i]) / some
        expected = stay[i] / some * (1 + ahead) + (5 * field.out[name] + out) / 2
        assert field.places[name] == pytest.approx(expected, abs=1e-12)
    for k in range(1, 4):
        total = 0.0
        for subset in product((False, True), repeat=4):
            chance = prod(p if s else 1 - p for p, s in zip(stay, subset, strict=True))
            total += chance * min(k, sum(subset)) / some
        assert sum(field.top(k).values()) == pytest.approx(total, abs=1e-12)


@pytest.mark.parametrize("n", [1, 2, 3, 4, 5])
def test_certain_non_finisher_cannot_affect_the_order_of_the_finishers(n):
    names = tuple("ABCDEF"[:n])
    mean = np.arange(n, dtype=float)
    drop = np.linspace(0.1, 0.8, n)
    cov = np.diag(1 + mean)
    base = Field("Heat", names, mean, cov, drop)
    extra = Field(
        "Heat", (*names, "X"), np.append(mean, 500), np.diag(np.r_[1 + mean, 1e6]),
        np.append(drop, 1.0),
    )
    for k in range(1, n + 1):
        assert extra.top(k) == pytest.approx(base.top(k) | {"X": 0.0}, abs=1e-12)
    for name in names:
        # An additional dropout moves the mean of the shared trailing places by half.
        assert extra.places[name] == pytest.approx(base.places[name] + base.out[name] / 2)
    assert sum(extra.places.values()) == pytest.approx((n + 1) * (n + 2) / 2)


def test_a_remote_outsider_cannot_collapse_a_close_race_into_a_tie():
    base = forecast([0.0] * 4, [2, 0, 0, 0])
    told = forecast([0.0] * 5, [2, 0, 0, 0, -1500])
    for k in range(1, 5):
        assert told.top(k) == pytest.approx(base.top(k) | {"E": 0.0}, abs=1e-12)
    assert told.places == pytest.approx(base.places | {"E": 5.0}, abs=1e-12)
