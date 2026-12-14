from dataclasses import FrozenInstanceError

import pytest
from hypothesis import given
from hypothesis import strategies as st

from research.restart.rotation import Presence, Rotation


def test_unseen_uncertain_then_partial_window_with_frozen_prefix():
    game = Rotation()
    game.advance(14)
    assert game.state("wing") == Presence()
    game.observe("wing", "touch")
    early = game.state("wing")
    game.advance(18)
    game.observe("wing", "exit")
    game.advance(27)
    game.observe("wing", "enter")
    game.advance(31)
    assert game.state("wing") == Presence(True, True, 22, 27, 1, 1, 0)
    assert early == Presence(True, True, 14, 14)
    with pytest.raises(FrozenInstanceError):
        early.active = False


def test_simultaneous_and_initial_subs():
    g = Rotation()
    g.observe("new", "enter")
    g.observe("old", "exit")
    g.advance(20)
    assert g.state("new") == Presence(True, True, 20, 0, 1)
    assert g.state("old") == Presence(False, False, 0, 0, 0, 1)
    g.observe("new", "exit")
    g.observe("old", "enter")
    g.advance(21)
    assert g.state("old").played == 1
    assert g.state("new").played == 20


def test_reversed_clock_and_impossible_reports_are_counted():
    g = Rotation()
    g.advance(17)
    g.observe("p", "exit")
    g.advance(13)
    g.observe("p", "exit")
    g.advance(24)
    g.observe("p", "touch")
    g.advance(28)
    assert g.reversals == 1
    assert g.state("p") == Presence(True, True, 21, 24, 0, 2, 2)


@pytest.mark.parametrize("bad", [True, None, -1, float("nan"), float("inf"), "1"])
def test_invalid_time_is_atomic(bad):
    g = Rotation()
    with pytest.raises(ValueError):
        g.advance(bad)
    assert g.elapsed == g.reversals == 0


def test_invalid_events():
    g = Rotation()
    with pytest.raises(ValueError):
        g.observe("a", "miss")
    with pytest.raises(ValueError):
        g.observe("", "touch")
    assert g.state("a") == Presence()


@given(
    st.lists(
        st.tuples(st.integers(0, 900), st.sampled_from(["touch", "enter", "exit"])), min_size=1
    )
)
def test_duration_is_bounded_at_every_prefix(events):
    g = Rotation()
    previous = 0
    for t, action in events:
        g.advance(t)
        g.observe("p", action)
        p = g.state("p")
        assert previous <= p.played <= g.elapsed
        assert p.active == (action != "exit")
        previous = p.played
