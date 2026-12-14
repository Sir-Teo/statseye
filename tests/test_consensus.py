import pytest
from conftest import MIN, S, T

from statseye.consensus import Consensus
from statseye.core import canonical, stamp
from statseye.online import Key, Question


def example():
    return Consensus(S.sport, ("A", "B"), "avg", (("one", 0.1), ("two", -1.0)), T, "demo")


def quote(a, b, t=T):
    return {"decimal": {"B": b, "A": a}, "at": stamp(t)}


def ask(prices, *, t=T, target="closing"):
    return Question(Key(S, "game", target), t, ("A", "B"), {"prices": prices})


def test_price_model_round_trip_missing_and_attribution():
    m = example()
    model = Consensus.from_json(canonical(m.to_dict()))
    assert model.version == m.version
    assert model.predict(ask({"avg": quote(2, 2)}))["closing"] == (0.5, 0.5)
    v = model.explain(ask({"avg": quote(2, 2), "one": quote(2, 3)}))
    assert v["effects"]["one"] == pytest.approx((0.01, -0.01))
    assert v["missing"] == ["two"]
    assert v["closing"] == pytest.approx((0.51, 0.49))
    assert model.predict(ask({"avg": quote(2, 2), "two": quote(2, 3)}))["closing"] == pytest.approx(
        (0.45, 0.55)
    )


def test_reject_future_mismatched_and_incomplete_quotes():
    m = example()
    for q in (
        ask({}),
        ask({"avg": quote(1, 1.5)}),
        ask({"avg": quote(True, 2)}),
        ask({"avg": quote(2, 2, T + MIN)}),
        ask({"avg": quote(2, 2, T - MIN)}, t=T - MIN),
        ask({"avg": quote(2, 2), "one": quote(2, 2, T + MIN)}),
        ask({"avg": quote(2, 2), "typo": quote(2, 3)}),
        ask({"avg": quote(2, 2)}, target="winner"),
        ask({"avg": {"at": stamp(T), "decimal": {"B": 2}}}),
    ):
        with pytest.raises(ValueError):
            m.predict(q)
    for change in (
        {"format": "other"},
        {"classes": ["A", "A"]},
        {"weights": {"avg": 1}},
        {"weights": {"a": True}},
        {"unknown": 0},
    ):
        with pytest.raises(ValueError):
            Consensus.from_json(canonical(m.to_dict() | change))
