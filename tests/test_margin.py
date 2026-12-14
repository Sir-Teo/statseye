import math

import pytest

from statseye.margin import MarginHistory, MarginLaw


@pytest.mark.parametrize(
    "law",
    [
        MarginLaw(13, 100, (0, 1)),
        MarginLaw(1.65, 20, (1.3, 1)),
        MarginLaw(14, 100, (0.2, 1, 1, 3, 1)),
    ],
)
def test_normalization_orientation_and_inverse(law):
    for x in (-3.25, 0, 1.5):
        p = law.pmf(x)
        assert math.fsum(p) == pytest.approx(1)
        assert p == pytest.approx(law.pmf(-x)[::-1])
        away, draw, home = law.outcomes(x)
        assert draw == p[law.bound]
        assert away == pytest.approx(law.over(-x, 0))
        assert home == pytest.approx(law.over(x, 0))
        assert law.locate(home) == pytest.approx(x, abs=1e-9)
        assert law.over(x, 2.5) - law.over(x, 3) == pytest.approx(p[law.bound + 3])
        assert law.over(x, 2.5) == law.over(x, 2)
        assert law.over(x, law.bound) == 0
        assert law.over(x, -law.bound - 1) == pytest.approx(1)
    assert law.over(3, 2) > law.over(0, 2) > law.over(-3, 2)


def test_reconcile_preserves_shape_and_odds():
    law = MarginLaw(1.65, 20)
    p = law.reconcile(0.5, (0.3, 0.2, 0.5))
    assert sum(p[:20]) == pytest.approx(0.3)
    assert p[20] == 0.2
    assert sum(p[21:]) == pytest.approx(0.5)
    raw = law.pmf(0.5)
    assert p[23] / p[21] == pytest.approx(raw[23] / raw[21])
    assert law.reconcile(0, (0.0, 1.0, 0.0))[20] == 1


@pytest.mark.parametrize(
    "args",
    [
        (0, 2),
        (0.5, 0),
        (2, 2, ()),
        (2, 2, (0,)),
        (1, 2, (1, 0, 1)),
        (1, 1, (1, 1, 1)),
        (1, 2, (math.nan, 1)),
        (math.inf, 1),
    ],
)
def test_invalid_law(args):
    with pytest.raises(ValueError):
        MarginLaw(*args)


def test_invalid_inputs():
    law = MarginLaw(1.5, 5, (0, 1))
    for p in (0, 1, -1, math.nan, 0.999999):
        with pytest.raises(ValueError):
            law.locate(p)
    for x in (-6, math.inf, math.nan):
        with pytest.raises(ValueError):
            law.pmf(x)
    with pytest.raises(ValueError):
        law.over(0, math.nan)
    for probs in ((0.5, 0.5, 0.5), (0.4, 0.1, 0.5), (-0.1, 0, 1.1), (1.0, 0), (math.nan, 0, 0)):
        with pytest.raises(ValueError):
            law.reconcile(1, probs)


def test_histories_merge_and_freeze():
    law = MarginLaw(2, 10, (0, 1))
    left, right, whole = [MarginHistory(law) for _ in range(3)]
    assert left.freeze() == law
    for x, y in [(1, 2), (0, -2), (-1, -2), (1, 8)]:
        whole.observe(x, y)
        (left if x > 0 else right).observe(x, y)
    before = left.freeze()
    left.merge(right)
    assert len(left) == 4 and len(right) == 2
    assert left.freeze().weights == pytest.approx(whole.freeze().weights)
    assert left.freeze().weight(2) > 1
    assert before != left.freeze()
    assert left.freeze().weight(6) == left.freeze().weight(9)
    for other in (left, MarginHistory(MarginLaw(2, 10))):
        with pytest.raises(ValueError):
            left.merge(other)
    for x, y in [(1, 0), (1, 11), (1, True), (1, 1.5), (11, 2)]:
        with pytest.raises(ValueError):
            left.observe(x, y)
    assert len(left) == 4


def test_deep_underdog_keeps_external_mass():
    p = MarginLaw(0.25, 100, (0, 1)).reconcile(50, (0.001, 0, 0.999))
    assert sum(p[:100]) == pytest.approx(0.001)
    assert sum(p[101:]) == pytest.approx(0.999)
