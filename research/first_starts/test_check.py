"""The new-name experiment only uses earlier, informative results."""

from math import exp, fsum, log

import pytest

from research.first_starts.check import adjusted, compare


def event(day, p=(0.5, 0.5), counts=(0, 3), credit=(0, 1)):
    return dict(date=f"2025-02-{day:02d}", prediction=p, credit=credit, appearances=counts)


def test_entire_date_is_frozen_and_credit_is_not_needed_to_issue_a_forecast():
    first = event(1)
    other = event(1, credit=(1, 0))
    last = event(2)
    expected = [first["prediction"]] * 3
    assert list(adjusted([first, other, last])) == expected
    assert list(adjusted([other, first, last])) == expected
    blank = dict(last)
    del blank["credit"]
    issued = adjusted([first, blank])
    assert next(issued) == first["prediction"]
    assert next(issued) == pytest.approx([1 / (1 + exp(0.5 / 4.25)), 1 / (1 + exp(-0.5 / 4.25))])
    with pytest.raises(ValueError, match="date order"):
        list(adjusted([last, first]))


def test_match_conditions_on_a_decisive_result_and_preserves_the_draw():
    match = event(1, (0.3, 0.6, 0.1), (4, None, 0), (0, 1, 0))
    win = match | {"credit": (0, 0, 1)}
    later = match | {"date": "2025-02-02"}
    assert list(adjusted([match, later]))[-1] == match["prediction"]
    trial = list(adjusted([win, later]))[-1]
    assert trial[1] == 0.6
    assert fsum(trial) == pytest.approx(1)
    assert trial[2] / trial[0] == pytest.approx((1 / 3) * exp(0.75 / (4 + 0.25 * 0.75)))


def test_share_of_win_and_original_probability_both_enter_each_update():
    field = event(1, (0.05, 0.15, 0.3, 0.5), (0, 0, 8, 2), (0.5, 0, 0.5, 0))
    trial = list(adjusted([field | {"date": f"2025-02-0{i}"} for i in range(1, 4)]))[-1]
    assert fsum(trial) == pytest.approx(1)
    assert trial[1] / trial[0] == pytest.approx(3)
    assert trial[2] / trial[3] == pytest.approx(0.6)
    # Two observations, each with q = 0.2 and half a win. Neither uses an adjusted q.
    assert sum(trial[:2]) / sum(trial[2:]) == pytest.approx(0.25 * exp(0.6 / 4.32))


@pytest.mark.parametrize("win,odds", [((0, 1), 0.5), ((1, 0), 2.0)])
def test_limits_do_not_create_probability_for_impossible_outcomes(win, odds):
    later = event(2, (0.4, 0, 0.6), (0, 0, 1), (0, 0, 1))
    first, *_, last = adjusted([event(1, credit=win)] * 60 + [later])
    assert first == (0.5, 0.5)
    assert last[1] == 0
    assert last[0] / last[2] == pytest.approx(odds * 2 / 3)


@pytest.mark.parametrize(
    "counts,probabilities",
    [((0, 0), (0.2, 0.8)), ((1, 1), (0.9, 0.1)), ((0, 3), (0, 1)), ((3, 0), (0, 1))],
)
def test_no_two_sided_evidence_leaves_the_forecast_and_learning_unchanged(counts, probabilities):
    first, last = event(1), event(3)
    ignored = event(2, probabilities, counts)
    a, b, c = adjusted([first, ignored, last])
    assert b == probabilities
    assert [a, c] == list(adjusted([first, last]))


def test_mixed_events_are_counted_once_even_when_the_adjustment_is_zero():
    first = event(1, (0.25,) * 4, (1, 1, 0, 0), (0, 0, 0.5, 0.5))
    second = event(2, counts=(1, 1))
    result = compare([first, second])
    assert result["events"] == 2 and result["changed"] == 0
    assert result["difference"] == result["log_difference"] == 0
    assert result["ordinary"] == (0.125 + 0.25) / 2
    assert result["log_ordinary"] == pytest.approx((log(4) + log(2)) / 2)
    mixed = result["mixed"]
    assert mixed["events"] == 1 and mixed["new_actual"] == 1
    assert mixed["new_adjusted"] == mixed["new_original"] == 0.5
    assert compare([second])["mixed"] is None
    with pytest.raises(ValueError, match="scored"):
        compare([])
