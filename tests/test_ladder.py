from datetime import UTC, datetime, timedelta

import pytest

from statseye.ladder import COLUMNS, Ladder, PriceChange, Quote
from statseye_lab.blend import Blend, Candidates

T = datetime(2026, 1, 1, tzinfo=UTC)
M = timedelta(minutes=1)


def test_clock_validity_and_null_observation():
    ladder = Ladder()
    ladder.observe(Quote(5, T, 0.49, 0.51))
    with pytest.raises(ValueError, match="duplicate"):
        ladder.observe(Quote(5, T, 0.5, 0.51))
    assert ladder.features(T + 2 * M)[5][2] == 2
    assert not ladder.features(T + 2 * M + timedelta(seconds=1))
    ladder.observe(Quote(5, T + M, None, None))
    assert not ladder.features(T + M)
    with pytest.raises(ValueError, match="future"):
        ladder.features(T)
    with pytest.raises(ValueError, match="regressing"):
        ladder.observe(Quote(4, T, 0.40, 0.41))
    for pair in ((None, 0.5), (0.4, None), (0.51, 0.49), (0, 1), (0.4, float("nan")), (True, 0.99)):
        with pytest.raises(ValueError):
            Quote(5, T, *pair)
    ladder.observe(Quote(5, T + 5 * M, 0.49, 0.51))
    assert ladder.features(T + 5 * M)[5][4] == 1


def test_component_changes_and_frozen_prediction():
    ladder = Ladder()
    for j in [0, 1]:
        for level, mid in [(1, 0.8 - j * 0.1), (3, 0.5), (5, 0.6)]:
            ladder.observe(Quote(level, T + j * M, mid - 0.005, mid + 0.005))
    f = dict(zip(COLUMNS, ladder.features(T + M)[3], strict=True))
    assert f["interpolation_gap"] == pytest.approx(0.15)
    assert f["higher_conflict"] == pytest.approx(0.1)
    assert f["other_change"] == pytest.approx(-0.05)
    assert f["wide_interpolation_gap"] == 0
    assert len(ladder.features(T + M)[3]) == len(COLUMNS)
    w = tuple(float(k == "interpolation_gap") for k in COLUMNS)
    model = PriceChange(T + M, 0, w)
    assert model.predict(ladder, T + M)[3] == pytest.approx(0.55)
    with pytest.raises(ValueError, match="trained"):
        model.predict(ladder, T)
    with pytest.raises(ValueError, match="coefficient"):
        PriceChange(T, 0, (0.0,))


def test_blend_only_uses_released_feedback_and_partial_pooling():
    model = Blend(penalty=0.01, group_penalty=0.01)
    first = Candidates(T, "points", 0.5, 0.7, 0.3)
    assert model.predict(first) == 0.5
    with pytest.raises(ValueError):
        model.learn(first, 0.6, available_at=T)
    model.learn(first, 0.6, available_at=T + M)
    assert model.weights(T + M) == pytest.approx((0.4, 0))
    assert model.weights(T + M, "points") == pytest.approx((0.48, 0))
    assert model.weights(T + M, "new") == model.weights(T + M)
    assert model.predict(Candidates(T + M, "points", 0.5, 0.7, 0.3)) == pytest.approx(0.596)
    with pytest.raises(ValueError, match="cutoff"):
        model.predict(first)
    with pytest.raises(ValueError, match="feedback"):
        model.learn(first, 0.3, available_at=T + M / 2)
    with pytest.raises(ValueError, match="probability"):
        model.learn(first, float("nan"), available_at=T + M)
    with pytest.raises(ValueError):
        Candidates(T, "g", 1.1, 0.7, 0.2)
    with pytest.raises(ValueError):
        Blend(penalty=0)


def test_blend_projects_to_correct_boundary_including_collinear_cases():
    model = Blend()
    row = Candidates(T, "g", 0.2, 0.4, 0.4)
    model.learn(row, 1.0, available_at=T + M)
    assert model.weights(T + M) == pytest.approx((0.5, 0.5))
    assert model.predict(Candidates(T + M, "g", 0.0, 1.0, 1.0)) == pytest.approx(1.0)
    model = Blend()
    for pair in ((0.5, 0.2), (0.2, 0.5)):
        model.learn(Candidates(T, "g", 0.2, *pair), 0.3, available_at=T + M)
    assert model.weights(T + M) == pytest.approx((0.3, 0.3))
