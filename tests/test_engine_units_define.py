"""Units of a sport the package has no meanings for."""

from datetime import UTC, datetime

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from statseye.engine.future import EventKey
from statseye.engine.grammar import Action, reduce
from statseye.engine.rules import BASKETBALL_RULES, TENNIS_RULES, ClockRules
from statseye.engine.semantics import READERS, general, readings
from statseye.engine.sports import Sport
from statseye.engine.units import LEVELS, define, units

HOCKEY = Sport("ice-hockey", "goals", draws=False, periods=(1200, 1200, 1200), period_code="P")
RULES = ClockRules(HOCKEY, frozenset({1}), overtime=1200)
E = EventKey("ice-hockey", "toy", "2027", "g")
NOON = datetime(2026, 11, 1, 12, tzinfo=UTC)


@pytest.fixture(autouse=True)
def as_it_was():
    held = dict(READERS), dict(LEVELS)
    yield
    for own, was in zip((READERS, LEVELS), held, strict=True):
        own.clear()
        own.update(was)


def plays(*rows):
    """Each row: kind, clock, side and what else is told. The period is the first."""
    return [
        Action(E, i + 1, kind, period=1, clock=clock, side=side, points=int(kind == "score"),
               detail=dict(more[0]) if more else {}, available_at=NOON)
        for i, (kind, clock, side, *more) in enumerate(rows)
    ]  # fmt: skip


HAS = {"control": True}
FIRST = plays(
    ("period_start", None, None),
    ("play", 1190, "home", HAS),
    ("attempt", 1180, "home"),
    ("play", 1175, "away", HAS),
    ("turnover", 1160, "away"),
    ("play", 1150, "away"),  # A hit, which does not show who has the puck.
    ("score", 1140, "home"),
    ("play", 1130, "away", HAS),
    ("foul", 1100, "home"),
    ("play", 1090, "away", HAS),
    ("stoppage", 1080, None),
    ("play", 1070, "home", HAS),
    ("period_end", 0, None),
)


def test_a_sport_is_followed_once_its_rules_are_given():
    with pytest.raises(ValueError, match="See define"):
        units(RULES, FIRST)
    with pytest.raises(ValueError, match="units.define"):
        list(readings(RULES, FIRST))
    define(RULES)
    told = units(RULES, FIRST)
    assert told.check() == [] and told.faults == ()
    assert [(u.side, u.start, u.end, u.home, u.ended) for u in told.level("spell")] == [
        ("home", 0, 20, 0, "missed"),
        ("away", 20, 40, 0, "turnover"),
        ("home", 40, 60, 1, "scored"),
        ("away", 60, 100, 0, "stopped"),
        ("away", 100, 120, 0, "stopped"),
        ("home", 120, 1200, 0, "period end"),
    ]
    rates = told.rates()
    assert rates["home"]["points"] == 1 and rates["home"]["conversions"] == 1
    assert rates["home"]["attempts"] == 2 and rates["away"]["attempts"] == 0


def test_a_sport_may_read_its_own_words():
    def read(action, before, after):
        if action.detail.get("type") == "faceoff won":
            return dict(control=action.side)
        return general(action, before, after)

    define(RULES, "shift", read=read)
    some = plays(("period_start", None, None), ("play", 1200, "away", {"type": "faceoff won"}),
                 ("score", 1100, "away", {"keeps": True}), ("score", 1000, "away"))  # fmt: skip
    told = units(RULES, some)
    assert told.levels == ("period", "shift") and told.check() == []
    assert [(u.side, u.away) for u in told.level("shift")][:2] == [("away", 1), ("away", 1)]


def test_sports_with_meanings_of_their_own_and_without_a_clock_are_refused():
    for rules, why in ((BASKETBALL_RULES, "of its own"), (TENNIS_RULES, "of its own")):
        with pytest.raises(ValueError, match=why):
            define(rules)
    with pytest.raises(ValueError, match="does not name"):
        define(RULES, "period")


@settings(max_examples=150, deadline=None)
@given(st.lists(st.tuples(st.sampled_from(["score", "attempt", "turnover", "foul", "play"]),
                          st.sampled_from(["home", "away"]), st.booleans()), max_size=30))  # fmt: skip
def test_whatever_happens_the_levels_add_up(what):
    define(RULES)
    rows = [("period_start", None, None)]
    rows += [(k, 1190 - 10 * i, s, {"control": h}) for i, (k, s, h) in enumerate(what)]
    actions = plays(*rows)
    told = units(RULES, actions)
    assert told.check() == []
    state = reduce(RULES, actions)
    assert (told.game.home, told.game.away) == (state.home, state.away)
