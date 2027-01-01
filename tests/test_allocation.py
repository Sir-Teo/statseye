from dataclasses import FrozenInstanceError
from math import fsum

import pytest
from hypothesis import given
from hypothesis import strategies as st

from statseye_lab.allocation import Workload, allocate


def test_withdrawal_fixes_probabilities_and_preserves_input():
    roster = {
        "out": Workload(0, 33, 48),
        "part": Workload(0.5, 20, 48, 2),
        "full": Workload(1, 10, 48),
        "fixed": Workload(0.8, 10, 12, 0),
    }
    after = allocate(roster, 36)
    assert list(after) == list(roster)
    assert after["part"].conditional == 28
    assert after["full"].conditional == 14
    assert after["fixed"] is roster["fixed"]
    assert after["out"] is roster["out"]
    assert roster["full"].conditional == 10
    with pytest.raises(FrozenInstanceError):
        after["part"].conditional = 0


def test_caps_in_both_directions():
    roster = {"a": Workload(1, 1, 2, 2), "b": Workload(0.5, 5, 10)}
    assert allocate(roster, 6)["b"].conditional == 8
    assert allocate(roster, 1)["b"].conditional == 2
    assert allocate(roster, 0)["b"].conditional == 0
    assert allocate(roster, 7)["b"].conditional == 10
    with pytest.raises(ValueError, match="infeasible"):
        allocate(roster, 7.1)


def test_locked_and_absent():
    data = {"s": Workload(0.25, 60, 90, 0), "reserve": Workload(0, 15, 30)}
    assert allocate(data, 15) == data
    for x in (14, 16):
        with pytest.raises(ValueError, match="infeasible"):
            allocate(data, x)


@pytest.mark.parametrize(
    "args",
    [
        (2, 0, 4),
        (0.1, 10, 9),
        (-1, 0, 1),
        (1, float("nan"), 2),
        (True, 1, 1),
        (1, 1, float("inf")),
        (1, 1, 1, -1),
        ("x", 1, 1),
    ],
)
def test_invalid_work(args):
    with pytest.raises(ValueError):
        Workload(*args)


@pytest.mark.parametrize(
    "players,target",
    [
        ({}, 0),
        ({"x": 1}, 0),
        ({"": Workload(1, 2, 3)}, 1),
        ({"x": Workload(1, 2, 3)}, False),
        ({"p": Workload(1, 2, 3)}, float("nan")),
    ],
)
def test_invalid_total(players, target):
    with pytest.raises(ValueError):
        allocate(players, target)


@given(
    st.lists(
        st.tuples(st.integers(1, 10), st.integers(0, 100), st.integers(1, 40)),
        min_size=1,
        max_size=20,
    ),
    st.integers(0, 100),
)
def test_feasible_optimum(rows, fraction):
    players = {str(i): Workload(p / 10, m, 100, w) for i, (p, m, w) in enumerate(rows)}
    target = fsum(v.capacity * v.participation for v in players.values()) * (fraction / 100)
    a = allocate(players, target)
    assert fsum(v.expected for v in a.values()) == pytest.approx(target, abs=1e-9)
    assert a == allocate(dict(reversed(players.items())), target)
    steps = [
        (v.conditional - players[k].conditional) / v.flexibility
        for k, v in a.items()
        if 1e-9 < v.conditional < v.capacity - 1e-9
    ]
    if steps:
        assert max(steps) - min(steps) < 1e-9
        for k, v in a.items():
            assert v.conditional == pytest.approx(
                min(v.capacity, max(0.0, players[k].conditional + steps[0] * v.flexibility)),
                abs=1e-8,
            )
