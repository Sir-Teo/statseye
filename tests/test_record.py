"""A player's own record as a fact of the next contest."""

import pytest

from statseye.presets import untuned
from statseye.record import DAY, Record, pitching
from statseye.skill import Contest, Skill


def test_a_short_record_is_pulled_to_the_usual():
    r = Record(half=1000, prior=100)
    r.add("usual", 0, 1000, 0)
    r.add("brief", 0, 10, 5)
    r.add("long", 0, 1000, 500)
    assert 0 < r.ask("brief", 0)[0] < r.ask("long", 0)[0]
    assert r.ask("long", 0)[1] < r.ask("brief", 0)[1] < r.ask("nobody", 0)[1] == 1
    assert r.ask("nobody", 0)[0] == 0


def test_old_work_fades_and_sides_are_fair():
    r = Record(half=10, prior=50)
    r.add("a", 0, 100, 50)
    r.add("b", 0, 100, 0)
    now, later = r.factors("a", "b", 0), r.factors("a", "b", 40 * DAY)
    assert now["record"] > later["record"] > 0
    turned = r.factors("b", "a", 0)
    assert turned == pytest.approx({k: -v for k, v in now.items()})


def test_asking_leaves_no_trace():
    r = Record(half=10, prior=50)
    r.add("a", 0, 100, 50)
    first = r.ask("a", 5 * DAY)
    r.ask("b", 90 * DAY)
    assert r.ask("a", 5 * DAY) == first


def test_the_better_pitcher_helps_his_side():
    model = Skill(untuned(4.4, factors={"record": 1.0, "unknown": 0.1}))
    record = Record(half=1000, prior=500)
    for i in range(30):
        record.add("ace", i * DAY, 25, pitching(9, 1, 0, 0))
        record.add("poor", i * DAY, 25, pitching(3, 4, 0, 2))
    at = 40 * DAY
    for i in range(200):  # The worth of a record is learned, so it is shown some games.
        ace_home = i % 2 == 0
        pair = ("ace", "poor") if ace_home else ("poor", "ace")
        model.learn(Contest(f"g{i}", at, "1", {"team:a": 1}, {"team:b": 1},
                            factors=record.factors(*pair, at, usual=5)), 2 if ace_home else -2)
    ask = lambda *pair: model.forecast(Contest(  # noqa: E731
        "next", at, "1", {"team:a": 1}, {"team:b": 1},
        factors=record.factors(*pair, at, usual=5))).home
    assert ask("ace", "poor") > ask("ace", "ace") > ask("poor", "ace")


@pytest.mark.parametrize("bad", [
    lambda: Record(0, 1), lambda: Record(1, -1),
    lambda: Record(1, 1).add("a", 0, 0, 0), lambda: Record(1, 1).add("a", 0, 1, float("nan"))])
def test_what_makes_no_sense_is_refused(bad):
    with pytest.raises(ValueError):
        bad()
