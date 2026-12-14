from datetime import UTC, datetime, timedelta
from math import sqrt

import pytest

pytest.importorskip("numpy")

from statseye.uncertainty import ErrorModel

T = datetime(2020, 1, 1, tzinfo=UTC)
DAY = timedelta(days=1)


def test_frozen_inputs_and_resolution_clock():
    model = ErrorModel(10, extra=("pace",))
    info = {"pace": 1.0}
    first = model.issue("first", T, "s", ("a", "b"), 3, info)
    info["pace"] = 5
    second = model.issue("second", T, "s", ("a", "c"), -2, info)
    assert first == second and first.samples == 0
    with pytest.raises(ValueError):
        model.settle("first", T, 42)
    model.settle("second", T + DAY, 18)
    with pytest.raises(ValueError):
        model.issue("next", T, "s", ("a", "b"), 0, info)
    assert model.issue("next", T + DAY, "s", ("b", "c"), 1, info).samples == 1
    model.settle("first", T + 2 * DAY, 3)
    final = model.issue("last", T + 2 * DAY, "s", ("a", "b"), 0, info)
    assert final.samples == 2
    assert final.expanding == pytest.approx(sqrt(10400 / 102))
    with pytest.raises(ValueError):
        model.settle("first", T + 3 * DAY, 0)
    with pytest.raises(ValueError):
        model.issue("first", T + 3 * DAY, "s", ("a", "b"), 3, info)


def test_learns_variance_for_equal_strength_teams_and_explains_clipping():
    m = ErrorModel(1, extra=("pace",), penalty=10)
    # All are issued at the same time. Later changes to the rolling denominator
    # must never rescale a training target.
    features = {}
    for i in range(120):
        features["pace"] = i % 2
        m.issue(str(i), T, "s", ("a", "b"), 0, features)
    for i in range(120):
        m.settle(str(i), T + DAY, 100 if i % 2 else 0)
    low, high = [m.issue(f"test{i}", T + DAY, "new", ("b", "a"), 0, {"pace": i}) for i in (0, 1)]
    assert dict(low.contributions)["intercept"] == 4.5
    assert low.multiplier == 0.6 and high.multiplier == 1.6
    for issued in (low, high):
        raw = sum(value for _, value in issued.contributions)
        assert issued.multiplier == pytest.approx(min(1.6, max(0.6, raw)))
        assert issued.predicted == pytest.approx(issued.recent * sqrt(issued.multiplier))


@pytest.mark.parametrize("extra", [("idle",), ("x", "x"), ("intercept",), ("",)])
def test_reserved_names(extra):
    with pytest.raises(ValueError):
        ErrorModel(1, extra=extra)


def test_bad_input_does_not_advance_clock():
    model = ErrorModel(1, extra=("pace",))
    for sides, info in [
        (("a", "a"), {"pace": 1}),
        (("a", "b"), {}),
        (("a", "b"), {"pace": float("nan")}),
        ("ab", {"pace": 1}),
        (("a", "b"), {"pace": 1, "unexpected": 0}),
    ]:
        with pytest.raises(ValueError):
            model.issue("a", T + DAY, "s", sides, 0, info)
    model.issue("a", T, "s", ("a", "b"), 0, {"pace": 1})
    with pytest.raises(ValueError):
        model.settle("a", T + 2 * DAY, float("inf"))
    model.settle("a", T + DAY, 0)
