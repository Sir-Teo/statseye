import numpy as np
import pytest

from statseye.attribution import execution_terms, score_terms


def test_probability_and_settlement_identities():
    rng = np.random.default_rng(137)
    q = rng.uniform(0.03, 0.97, 500)
    y = rng.choice([0, 0.5, 1], len(q))
    p = rng.random(len(q))
    s = score_terms(q, p, y)
    np.testing.assert_allclose(s.gain, (y - q) ** 2 - (y - p) ** 2, atol=1e-15)
    assert (s.penalty >= 0).all()
    side = rng.random(len(q)) > 0.5
    ask = np.where(side, q, 1 - q) + 0.01
    paid = ask - rng.uniform(0, 0.02, len(q))
    fee = np.full(len(q), 0.02)
    v = execution_terms(q, y, side, ask, paid, fee)
    np.testing.assert_allclose(v.net, np.where(side, y, 1 - y) - paid - fee, atol=1e-15)
    np.testing.assert_allclose(v.spread, 0.01)
    np.testing.assert_allclose(v.improvement, ask - paid)


@pytest.mark.parametrize(
    "bad",
    [
        dict(midpoint=-0.01),
        dict(payout=np.nan),
        dict(yes=1),
        dict(yes=[True]),
        dict(limit=0.49),
        dict(limit=1.0),
        dict(price=0.6),
        dict(price=0),
        dict(fee=-0.01),
        dict(fee=[0.02]),
    ],
)
def test_execution_rejects_invalid_values_and_broadcasts(bad):
    args = dict(midpoint=0.5, payout=1.0, yes=True, limit=0.51, price=0.50, fee=0.02)
    with pytest.raises(ValueError):
        execution_terms(**(args | bad))


def test_score_requires_a_common_question_set():
    with pytest.raises(ValueError):
        score_terms([0.4, 0.3], [0.42], [0, 1])
