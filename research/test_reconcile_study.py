import numpy as np
import pytest

from research.arena.data import checksum
from research.edge.execution import fee
from research.passive.tape import CONTRACT, DOLLAR, SECOND
from research.reconcile import fixtures, friction, grade, limits, outcome, source, threes


def test_protocols():
    for module, filename in (
        (source, "plan"),
        (threes, "threes"),
        (limits, "limits"),
        (friction, "friction"),
    ):
        assert checksum(source.HERE / (filename + ".md")) == module.PLAN
    assert checksum(source.HERE / "transfer.md") == fixtures.TRANSFER


def test_rolling_blend_embargo_and_optimum():
    week = np.arange(5)
    a = np.full(5, 0.2)
    b = np.full(5, 0.4)
    w = grade.blend(a, b, week, week + 2)
    np.testing.assert_array_equal(w[:2], 0)
    assert w[2] == pytest.approx((np.sqrt(1.2) - 1) / 2)
    assert grade.weight(b, a) == 0
    assert grade.weight(np.full(100, 0.1), np.full(100, 0.9)) == 1
    with pytest.raises(ValueError):
        grade.blend(a, b, week, week)


def test_aggregate_only_first_ties_and_respect_boundaries():
    data = np.array(
        [
            [SECOND, 4300, CONTRACT, 0],
            [SECOND + 1, 5100, 20, 0],
            [SECOND + 1, 5200, 80, 0],
            [SECOND + 2, 5300, CONTRACT, 0],
            [2 * SECOND, 3800, CONTRACT, 1],
            [61 * SECOND, 6000, CONTRACT, 1],
        ]
    )
    assert limits.first_print(data, 0, 1, 60) == 5200
    assert limits.first_print(data, 1, 1, 2) == -1
    assert limits.first_print(data, 1, 1, 80) == 6200
    data[1, 2] = 19
    assert limits.first_print(data, 0, 1, 80) == -2


def test_max_debit_preserves_original_hurdle():
    values = np.linspace(0.04, 0.99, 250)
    price = limits.cap(values) / DOLLAR
    assert (values - price - fee(price) >= 0.01 - 1e-10).all()
    next_tick = price + 1 / DOLLAR
    assert (values - next_tick - fee(next_tick) < 0.01 - 1e-10).all()


def test_missing_close_preserves_decision_and_adverse_price():
    d = dict(
        B365=np.array([[2, 3, 3]] * 3, float),
        B365C=np.array([[1.8, 4, 3], [np.nan, 5, 2], [3, 4, 5]]),
        y=np.array([0, 0, 2]),
    )
    p = np.array([[0.6, 0.3, 0.1]] * 3)
    r = outcome.execution(d, p)
    assert r["take"].all()
    np.testing.assert_allclose(r["initial"], [0.98, 0.98, -1])
    np.testing.assert_allclose(r["worse"], [0.784, 0, -1])


def test_missing_shot_fields_keep_game_and_result():
    r = dict(
        Div="E1", HomeTeam="H", AwayTeam="A", Date="45000", Time=".5", FTHG="2", FTAG="1", FTR="H"
    )
    omitted = fixtures.fixture(2023, "E1", r)
    assert omitted["goal"] == 1 and not omitted["valid"]
    impossible = fixtures.fixture(2023, "E1", dict(r, HS="1", HST="2", AS="1", AST="0"))
    assert impossible["seen"] and not impossible["valid"]
    assert impossible["event"] == omitted["event"]
