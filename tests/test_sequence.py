from datetime import UTC, datetime, timedelta
from math import exp, log, sqrt

import pytest

from statseye_lab.sequence import FRACTIONS, ScoreSequence, advantages

START = datetime(2026, 1, 1, tzinfo=UTC)
LATER = START + timedelta(hours=1)


def test_nominal_and_fractional_advantage():
    a, b = [0.1, 0.6, 0.3], [0.2, 0.4, 0.4]
    y = [0.5, 0.5, 0.0]
    expected = 0.5 * sum((p - r) ** 2 - (q - r) ** 2 for p, q, r in zip(a, b, y, strict=True))
    s = ScoreSequence(rho=0.1)
    s.issue(START, {"s": a, "f": 0.3}, {"s": b, "f": 0.6})
    a[0] = 1
    evidence = s.resolve(LATER, {"s": y, "f": 0.7})
    assert evidence.mean_gain == pytest.approx((expected + (0.3 - 0.7) ** 2 - (0.6 - 0.7) ** 2) / 2)
    assert evidence.issued == 2 and evidence.missing == 0


def test_missing_is_zero_and_cannot_change_support():
    s = ScoreSequence(rho=0.0001)
    s.issue(START, dict(a=0.5, b=0.4), dict(a=0.55, b=0.35))
    result = s.resolve(LATER, dict(a=1, b=None))
    assert result.missing == 1 and result.mean_gain == pytest.approx(0.0475 / 2)
    radius = sqrt((0.0001 + 0.05**2) * (log(1 + 0.05**2 / 0.0001) - 2 * log(0.05)))
    assert result.upper - result.mean_gain == pytest.approx(radius)


def test_duplicating_a_block_never_sharpens_evidence():
    def run(count):
        s = ScoreSequence(rho=0.1)
        labels = list(map(str, range(count)))
        s.issue(START, dict.fromkeys(labels, 0.5), dict.fromkeys(labels, 0.55))
        return s.resolve(LATER, dict.fromkeys(labels, 1))

    one, many = run(1), run(200)
    assert one.log_e == pytest.approx(many.log_e)
    assert one.mean_gain == pytest.approx(many.mean_gain)
    assert one.lower == pytest.approx(many.lower)
    assert one.blocks == many.blocks == 1 and many.issued == 200
    assert exp(one.log_e) == pytest.approx(
        sum(1 + f * 0.0475 / 0.0525 for f in FRACTIONS) / len(FRACTIONS)
    )


def test_rejected_update_is_atomic_and_misses_count():
    seq = ScoreSequence(rho=1)
    with pytest.raises(ValueError):
        seq.issue(START, dict(x=0.5), dict(y=0.4))
    seq.issue(START, dict(x=0.5), dict(x=0.4))
    with pytest.raises(ValueError):
        seq.issue(LATER, dict(x=0.5), dict(x=0.4))
    for r in ({}, dict(x=[0.1, 0.4, 0.5]), dict(x=-0.1), dict(x=True)):
        with pytest.raises(ValueError):
            seq.resolve(LATER, r)
    with pytest.raises(ValueError):
        seq.resolve(START, dict(x=1))
    e = seq.resolve(LATER, dict(x=None))
    assert e.missing == 1 and e.blocks == 1 and e.log_e == 0
    with pytest.raises(ValueError):
        seq.issue(START, dict(x=0.1), dict(x=0.1))
    seq.issue(LATER, dict(x=0.8), dict(x=0.8))
    g = seq.resolve(LATER + timedelta(seconds=2), dict(x=0))
    assert g.log_e == 0 and g.blocks == 2


@pytest.mark.parametrize("value", [0.0, -1, float("inf"), float("nan"), True])
def test_invalid_parameters(value):
    with pytest.raises(ValueError):
        ScoreSequence(rho=value)
    with pytest.raises(ValueError):
        ScoreSequence(rho=1, alpha=value)


@pytest.mark.parametrize("value", [-1, 1.3, float("nan"), [0.2], [], [0, 0.1], [0.2, 0.2, 0.6]])
def test_bad_probabilities(value):
    with pytest.raises(ValueError):
        advantages(0.5, value)


def test_concurrent_uses_first_free_and_weights_by_blocks():
    from statseye_lab.sequence import ConcurrentScores

    scores = ConcurrentScores(rho=0.1)
    t = [START + timedelta(days=i) for i in range(5)]
    a = scores.issue(t[0], {"a": 0.5}, {"a": 0.55})
    b = scores.issue(t[1], {"b": 0.5, "c": 0.5}, {"b": 0.55, "c": 0.55})
    first = scores.resolve(t[2], b, {"b": 0, "c": 0})
    assert first.pending_blocks == 1 and first.mean_gain == pytest.approx(-0.0525)
    c = scores.issue(t[2], {"c": 0.5}, {"c": 0.55})
    scores.resolve(t[3], a, {"a": 1})
    result = scores.resolve(t[4], c, {"c": None})
    assert result.streams == 2 and result.pending_blocks == 0
    assert result.blocks == 3 and result.resolved_rows == 4 and result.missing == 1
    assert result.mean_gain == pytest.approx((-0.0525 + 0.0475) / 3)
    radius = sum(
        sqrt((0.1 + n * 0.05**2) * (log(1 + n * 0.05**2 / 0.1) - 2 * log(0.05 / k)))
        for n, k in [(1, 2), (2, 6)]
    )
    assert result.lower == pytest.approx(result.mean_gain - radius / 3)


def test_concurrent_timestamps_and_failed_resolution_preserve_tickets():
    from statseye_lab.sequence import ConcurrentScores

    s = ConcurrentScores(rho=0.1)
    a = s.issue(START, dict(x=0.4), dict(x=0.3))
    for t in [START, START - timedelta(seconds=1)]:
        with pytest.raises(ValueError):
            s.issue(t, dict(y=0.3), dict(y=0.2))
    for key in [a, True, 0, 1.0]:
        with pytest.raises(ValueError):
            s.resolve(LATER, key, {} if type(key) is int else dict(x=1))
    b = s.issue(LATER, dict(x=0.4), dict(x=0.3))
    with pytest.raises(ValueError):
        s.resolve(LATER, a, dict(x=1))
    end = LATER + timedelta(seconds=1)
    s.resolve(end, a, dict(x=1))
    with pytest.raises(ValueError):
        s.resolve(end, a, dict(x=1))
    s.resolve(end, b, dict(x=0))
    with pytest.raises(ValueError):
        s.issue(end, {}, {})
    c = s.issue(end, dict(x=0.4), dict(x=0.3))
    assert s.resolve(end + timedelta(seconds=1), c, dict(x=1)).streams == 2
