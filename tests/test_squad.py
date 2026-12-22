"""Who is expected to play, and for how long."""

import pytest

pytest.importorskip("numpy")
from statseye.squad import Squad, share


def test_a_full_floor_is_shared_and_nobody_goes_past_the_most():
    got = share({"a": 38, "b": 20, "c": 14, "d": 7}, 100, 40)
    assert sum(got.values()) == pytest.approx(100, abs=0.5) and got["a"] == 40
    assert got["b"] / got["d"] == pytest.approx(20 / 7)
    # Somebody past it already keeps their time.
    assert share({"a": 42, "b": 30, "c": 30}, 100, 40)["a"] == 42
    assert share({}, 100, 40) == {}
    # A short list is not stretched without end.
    assert share({"a": 10}, 100, 40) == {"a": pytest.approx(40)}


def lines(**times):
    return {p: (t, [t * 0.5]) for p, t in times.items()}


def test_one_ruled_out_keeps_their_weight_and_one_left_out_loses_it():
    squad = Squad(100, 40, {"pts": 0.4})
    for _ in range(5):
        squad.played("x", lines(a=38, b=32, c=30))
    for _ in range(6):
        squad.played("x", lines(c=36, d=34, e=30), ruled_out={"a"})
    assert squad.times["a"] == pytest.approx(38) and squad.times["b"] < 32
    full, without = squad.expected("x"), squad.expected("x", {"a": 0.0})
    assert "a" in full and "a" not in without
    assert squad.expected("x", {"a": 0.5})["a"] < full["a"]


def test_a_move_is_followed_and_rates_are_held_back_while_little_is_seen():
    squad = Squad(100, 40, {"pts": 0.4}, prior=300)
    squad.played("x", lines(a=30))
    assert 0 < squad.rate("a")[0] < 0.1 / 5  # A tenth above the usual, on thirty minutes.
    squad.join("a", "y")
    assert "a" not in squad.expected("x") and "a" in squad.expected("y")
    assert squad.rate("nobody")[0] == 0
    for _ in range(80):
        squad.played("y", lines(a=30))
    assert squad.rate("a")[0] > 0.06
    there = squad.factors({"a": 40.0}, {})
    assert there["pts"] == pytest.approx(40 * squad.rate("a")[0])
    assert squad.factors({}, {"a": 40.0})["pts"] == -there["pts"]


def test_camp_says_where_somebody_is_and_nothing_of_how_good():
    squad = Squad(100, 40, {"pts": 0.4}, camp=8)
    squad.camped("x", ["new"])
    assert squad.times["new"] == 8 and squad.side_of["new"] == "x" and squad.rate("new")[0] == 0
    assert squad.usual("x", {"new": 20.0, "late": 25.0})["late"] > 0
