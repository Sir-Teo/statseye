import numpy as np
import pytest

from research.margins.condition import generate, reconcile
from research.margins.lines import implied, settle
from research.margins.market import BASE, DECISION, execution, infer, orders
from research.margins.model import compare, density, fit
from research.margins.transfer import grade, predict
from statseye.margin import MarginHistory, MarginLaw


@pytest.mark.parametrize("base", [BASE, MarginLaw(14, 100), MarginLaw(1.65, 20)])
def test_serving_batch_agree(base):
    rng = np.random.default_rng(9)
    x = rng.normal(size=100) * base.scale
    y = np.rint(x).astype(int)
    if not base.weight(0):
        y[y == 0] = 1
    h = MarginHistory(base)
    for loc, m in zip(x, y, strict=True):
        h.observe(float(loc), int(m))
    model = fit(base, x, y)
    np.testing.assert_allclose(model.weights, h.freeze().weights, rtol=0, atol=1e-12)
    np.testing.assert_allclose(density(model, x), [model.pmf(v) for v in x], atol=1e-13, rtol=0)
    outcomes = np.tile([0.31, 0.12, 0.57] if base.weight(0) else [0.31, 0.69], (100, 1))
    result, _ = generate(base, x, y, x, outcomes)
    for p in result.values():
        np.testing.assert_allclose(p.sum(1), 1)
        np.testing.assert_allclose(p[:, base.bound + 1 :].sum(1), outcomes[:, -1])
        np.testing.assert_allclose(p[:, : base.bound].sum(1), outcomes[:, 0])


def test_history_validation_and_timing():
    for y in (np.array([0]), np.array([0.5]), np.array([101])):
        with pytest.raises(ValueError):
            fit(BASE, [1], y)
    d = dict(
        league="nba",
        year=np.array([2024, 2024, 2025, 2026]),
        x=np.arange(4.0),
        cut=np.array([1, 2, 4, 10]),
        ready=np.array([2, 5, 7, 12]),
        margin=np.array([3, 4, 5, 9]),
    )
    start, h = predict(d)
    assert h["2025"]["n"] == 1 and h["2026"]["n"] == 3
    altered, _ = predict(dict(d, margin=np.array([3, 5, 6, 10])))
    np.testing.assert_array_equal(start[0], altered[0])
    assert not np.allclose(start[1], altered[1])
    with pytest.raises(ValueError):
        predict(dict(d, ready=d["cut"]))


def test_equal_teams_missing_and_inverted_books():
    level = np.array([[-4.5, -1.5, 1.5, 4.5]])
    price = np.array(
        [[[0.61, 0.40], [0.6, 0.41], [0.8, 0.21], [0.72, 0.29], [0.45, 0.56], [0.4, 0.61]]]
    )
    age = np.zeros((1, 6))
    pred = infer(BASE, level, price, age)
    mirror = infer(BASE, -level, price[..., ::-1], age)
    for k, v in pred.items():
        np.testing.assert_allclose(v, 1 - mirror[k], rtol=0, atol=1e-11)
        assert (np.diff(v[:, 2:]) < 0).all()
    assert not np.allclose(pred["anchor"], pred["joint"])
    price[:, 2:4] = np.nan
    age[:, 2:4] = np.nan
    fallback = infer(BASE, level, price, age)
    np.testing.assert_array_equal(fallback["joint"], fallback["anchor"])
    price[:, 1] = np.nan
    with pytest.raises(ValueError):
        infer(BASE, level, price, age)


def test_execution_locks_side_limit_and_one_route():
    quote = np.array([[[0.48, 0.53], [0.5, 0.51], [0.5, 0.51], [0.45, 0.56]]])
    signal = orders(np.array([[0.50, 0.51, 0.38, 0.54]]), quote)
    assert tuple(v.item() for v in signal) == (True, 2, 1)
    bars = np.full((1, 4, DECISION + 6, 5), np.nan)
    paid = np.array([[1, 1, 0, 0]])
    bars[0, 2, DECISION + 1] = [0.52, 0.49, 0.5, 0, 1]
    bars[0, 2, DECISION + 3] = [0.49, 0.52, 0.5, 1, 1]
    assert execution(signal, quote, bars, paid, 1, False)["net"] == 47
    assert execution(signal, quote, bars, paid, 1, True)["observed"] == 0
    assert execution(signal, quote, bars, paid, 3, False)["observed"] == 0
    assert execution(signal, quote, bars, paid, 5, False)["observed"] == 0


def test_settlement_and_scoring():
    p = np.array([[0.2, 0.3, 0.5], [0.4, 0.2, 0.4]])
    push, cover = settle(p, np.array([0, -0.5]))
    np.testing.assert_allclose(push, [0.3, 0])
    np.testing.assert_allclose(cover, [0.5 / 0.7, 0.6])
    np.testing.assert_allclose(implied([-200, 200]), [2 / 3, 1 / 3])
    scores = grade(p, np.array([1, -1]), True)
    np.testing.assert_allclose(scores["rps"], [0.2**2 + 0.5**2, 0.6**2 + 0.4**2])
    np.testing.assert_allclose(scores["exact"], -np.log([0.5, 0.4]))
    with pytest.raises(ValueError):
        reconcile(p, np.zeros_like(p))
    with pytest.raises(ValueError):
        grade(p, np.array([0, 1]), False)


def test_paired_clusters():
    result = compare([1, 1, 1, 2], np.zeros(4), np.array([1, 1, 1, -1]), 3)
    assert result["delta"] == 0.5 and result["clusters"] == 2
    assert result["interval"] == [-1.0, 1.0]


def test_winner_recovery_and_partial_quotes():
    from research.margins.anchor import recover, smooth, trades

    law = smooth(np.arange(6.0), np.array([1, 3, 5, 7, 15, 25]))
    assert law.weight(1) != law.weight(3)
    assert law.weight(2) == law.weight(3)
    assert law.weight(25) == law.weight(50)
    p = recover(law, np.array([0.1, 0.5, 0.9]))
    np.testing.assert_allclose(p[0], p[2, ::-1], atol=1e-12)
    np.testing.assert_allclose(p[:, 101:].sum(1), [0.1, 0.5, 0.9])
    bars = np.zeros((1, 2, DECISION + 6, 5))
    bars[0, 0, DECISION + 1] = [0.51, 0.50, 0.5, 1, 1]
    d = dict(spread=bars, paid=np.array([[1.0, 1.0]]), date=np.array(["2026-12-13"]))
    q = np.array([[[0.51, 0.50], [np.nan, np.nan]]])
    out = trades(np.array([[0.6, np.nan]]), q, d, np.array([[True, False]]))
    assert out["replay"]["1m_vol1"]["winners"] == 0
    assert out["replay"]["1m_vol1"]["net"] == 47
