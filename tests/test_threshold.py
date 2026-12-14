import pytest

from statseye.threshold import ThresholdHistory


def test_numeric_prior_and_recency():
    h = ThresholdHistory(half_life=1, prior_weight=2)
    assert h.probability(0, 0, 0.45) == 0.45
    h.update(1, 12)
    h.update(2, 9)
    assert h.probability(2, 10, 0.5) == pytest.approx(1.5 / 3.5)
    assert h.probability(3, 9, 0.6) == pytest.approx(2.7 / 3.5)
    assert h.probability(10, 9, 0.6) == h.probability(3, 9, 0.6)


def test_history_cannot_travel_back_in_time():
    h = ThresholdHistory()
    h.update(10, 3)
    for t in (0, 10, float("nan")):
        with pytest.raises(ValueError):
            h.update(t, 4)
    with pytest.raises(ValueError):
        h.probability(9, 2, 0.1)
    assert h.probability(10, 3, 0) == 0.2


@pytest.mark.parametrize("bad", [float("inf"), float("nan"), -1])
def test_history_rejects_invalid_parameters(bad):
    with pytest.raises(ValueError):
        ThresholdHistory(half_life=bad)
    with pytest.raises(ValueError):
        ThresholdHistory(prior_weight=bad)
    with pytest.raises(ValueError):
        ThresholdHistory().probability(0, 3, bad)
