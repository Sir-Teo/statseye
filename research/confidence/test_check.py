"""Confidence experiments preserve the replay cutoff and event weights."""

from math import fsum, log

import pytest

from research.confidence.check import adjusted, compare, loss


def event(day, p, y):
    brier = 0.5 * fsum((a - b) ** 2 for a, b in zip(p, y, strict=True))
    return dict(
        date=f"2025-02-{day:02d}",
        prediction=p,
        credit=y,
        brier=brier,
        baseline_error=0.25,
        rating_error=0.2,
    )


def test_only_earlier_dates_choose_weights_and_order_within_a_day_does_not_matter():
    win = event(1, [0.8, 0.2], [1, 0])
    upset = win | {"credit": [0, 1]}
    later = win | {"date": "2025-02-02"}
    a, b, c = adjusted([win, upset, later])
    assert a == b
    assert list(adjusted([upset, win, later])) == [a, b, c]
    assert list(adjusted([win, win, later]))[2][0] > c[0]
    assert list(adjusted([win])) == [a]
    with pytest.raises(ValueError, match="date order"):
        list(adjusted([later, win]))


def test_zero_probability_stays_zero_and_does_not_choose_between_methods():
    first = event(1, [0.75, 0, 0.25], [0, 1, 0])
    p, q = adjusted([first, first | {"date": "2025-02-02"}])
    assert p[1] == q[1] == 0
    assert q == pytest.approx(p)
    assert loss(q, first["credit"]) == pytest.approx(-log(1e-15))


def test_no_size_weighting_and_shared_win():
    tied = event(1, [0.25] * 4, [0, 0.5, 0.5, 0])
    other = event(2, [0.5, 0.5], [1, 0])
    result = compare([tied, other])
    assert result["ordinary"] == result["candidate"] == (0.125 + 0.25) / 2
    assert result["log_candidate"] == pytest.approx((log(4) + log(2)) / 2)
    assert result["difference"] == result["log_difference"] == 0
    with pytest.raises(ValueError, match="scored"):
        compare([])
