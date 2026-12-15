"""Soccer as actions: league and cup formats, kicks from the mark, and real matches.

The real matches are a public data set that is not in this repository.
Point ``STATSEYE_SOCCER_EVENTS`` at a folder holding its files, unzipped
and side by side, to run the test that reads them. It reads the two
international cups, and the five league seasons as well with
``STATSEYE_FULL_ARCHIVE=1``. Each file is checked against the SHA-256
sums listed beside this test before it is read.
"""

import hashlib
import json
import os
from collections import Counter, defaultdict
from datetime import UTC, datetime
from itertools import product
from pathlib import Path

import pytest

pytest.importorskip("numpy")
from hypothesis import given, settings
from hypothesis import strategies as st

from statseye import Ledger
from statseye.engine import BASKETBALL, SOCCER, EventKey
from statseye.engine.analytics import history, join
from statseye.engine.grammar import Action, Illegal, SportRules, reduce, scoreboard
from statseye.engine.identity import Identity, Ref
from statseye.engine.lineups import lineups
from statseye.engine.rules import SOCCER_RULES, default_rules, rules_for
from statseye.engine.soccer import KNOCKOUT, SoccerRules, decided, soccer
from statseye.engine.translate import wyscout_cast, wyscout_format, wyscout_soccer

MATCH = EventKey("soccer", "cup", "2027", "m1")
CUP = soccer()
LENGTHS = {1: 2700, 2: 2700, 3: 900, 4: 900}
END = ("end", {})


def told(rows, event=MATCH):
    return [
        Action(event=event, sequence=10 * (n + 1), kind=kind, **fields)
        for n, (kind, fields) in enumerate(rows)
    ]


def start(period):
    return "period_start", dict(period=period)


def stop(period):
    return "period_end", dict(period=period)


def at(period, second):
    """A period and the clock a number of seconds into it: 0 through added time."""
    return dict(period=period, clock=max(LENGTHS[period] - second, 0.0))


def goal(period, second, side, *actors, **detail):
    detail["second"] = second
    return "score", dict(**at(period, second), side=side, points=1, actors=actors, detail=detail)


def kick(side, scored, period=5):
    return "attempt", dict(period=period, side=side, detail={"scored": scored})


def why(rules, rows):
    """Why the last of some actions cannot happen after the others, or None."""
    actions = told(rows)
    return rules.legal(reduce(rules, actions[:-1]), actions[-1])


LEVEL = [start(1), goal(1, 600, "home"), stop(1), start(2), goal(2, 60, "away"), stop(2)]
"""Ninety minutes that end 1-1."""
EXTRA = [*LEVEL, start(3), stop(3), start(4), stop(4)]
"""And thirty more with no goal."""


def test_a_league_match_counts_added_time_before_the_half_ends_and_may_end_level():
    rows = [
        start(1),
        goal(1, 600, "home", "h9"),
        # Two minutes into added time: the clock stands at 0 and the goal is the half's.
        goal(1, 2820, "away", "a9"),
        ("foul", dict(**at(1, 2850), side="away", actors=("a4",), detail={"sent_off": True})),
        stop(1),
        start(2),
        # On the stroke of the hour, and one second after it.
        goal(2, 900, "home", "h9"),
        goal(2, 901, "away", "h3", own_goal=True),
        ("foul", dict(**at(2, 1000), side="home", actors=("h5",), detail={"card": "yellow"})),
        ("foul", dict(**at(2, 1100), side="home", actors=("h5",), detail={"sent_off": True})),
        ("foul", dict(**at(2, 1200), side="away", actors=("a5",), detail={"sent_off": True})),
        stop(2),
        END,
    ]
    actions = told(rows)
    assert isinstance(SOCCER_RULES, SportRules) and rules_for("soccer") is SOCCER_RULES
    assert default_rules(SOCCER) is SOCCER_RULES and default_rules(KNOCKOUT) is None
    state = reduce(SOCCER_RULES, actions)
    assert (state.phase, state.home, state.away) == ("final", 2, 2)
    assert state.periods == ((1, 1), (1, 1)) and state.extras["dismissed"] == (1, 2)
    assert SOCCER_RULES.winner(state) is None and SOCCER_RULES.complete(state)
    assert SOCCER_RULES.elapsed(state) == 5400.0
    half = reduce(SOCCER_RULES, actions[:3])
    # Through added time the half is not over, and it has not run past its length.
    assert (half.clock, SOCCER_RULES.elapsed(half), half.phase) == (0.0, 2700.0, "live")
    shown = {label: scoreboard(SOCCER_RULES, actions, label).state for label in ("30'", "halftime")}
    assert (shown["30'"].home, shown["30'"].away) == (1, 0)
    assert (shown["halftime"].home, shown["halftime"].away) == (1, 1)
    hour = scoreboard(SOCCER_RULES, actions, "60'").state
    assert (hour.home, hour.away) == (2, 1)
    assert scoreboard(SOCCER_RULES, actions[:5], "halftime").state.away == 1
    # While added time is being played the half has not been shown to end.
    assert scoreboard(SOCCER_RULES, actions[:4], "halftime") is None
    # What a league match may end as.
    rules = SOCCER_RULES
    assert rules.valid_final(None, 0, 0) and rules.valid_final(state, 2, 2)
    assert not rules.valid_final(state, 1, 2) and not rules.valid_final(None, 1, 0.5)
    assert rules.valid_result(None, 0) and rules.valid_result(None, 0, 1, 1)
    assert not rules.valid_result(None, 1, 1, 1) and not rules.valid_result(None, 0, 2, 1)
    assert rules.valid_result(None, 1, 2, 1) and not rules.valid_result(None, 2)
    assert (rules.last, rules.mark) == (2, None)
    assert [rules.length(p) for p in (1, 2, 3)] == [2700.0, 2700.0, 0.0]
    # What cannot happen in one.
    assert why(rules, [*rows[:-1], start(3)]) == "this format has no period 3"
    assert why(rules, [start(1), stop(1), END]) == "regulation has not ended"
    assert why(rules, [start(1), END]) == "regulation has not ended"
    assert why(rules, [start(1), start(2)]) == "period 1 has not ended"
    assert why(rules, [start(1), stop(1), start(3)]) == "period 2 comes next, not 3"
    assert why(rules, [start(1), stop(1), goal(1, 5, "home")]) == (
        "no period is being played (break)"
    )
    assert why(rules, [start(1), goal(2, 5, "home")]) == "period 1 is being played, not 2"
    double = ("score", dict(**at(1, 5), side="home", points=2))
    assert why(rules, [start(1), double]) == "a goal counts 1"
    late = ("play", dict(period=1, clock=2701.0))
    assert why(rules, [start(1), late]) == "2701 seconds do not fit in period 1"
    off = ("foul", dict(**at(1, 5), detail={"sent_off": True}))
    assert why(rules, [start(1), off]) == "a sending off names a side"
    held = ("play", dict(**at(1, 5), detail={"possession": "them"}))
    assert why(rules, [start(1), held]) == "possession is home or away"
    assert why(rules, [*rows, start(3)]) == "the event has ended"
    with pytest.raises(Illegal, match="m1 #20 score: a goal counts 1"):
        reduce(rules, told([start(1), double]))
    assert reduce(rules, told([start(1), double]), strict=False).skipped == 1
    ball = ("play", dict(**at(1, 30), side="away", detail={"possession": "away"}))
    assert reduce(rules, told([start(1), ball])).possession == "away"
    assert reduce(rules, told([("period_start", dict(period=1, clock=2000.0))])).clock == 2000.0


def test_a_cup_match_plays_on_from_a_level_score_and_kicks_decide_without_changing_it():
    assert (CUP.sport, CUP.extra, CUP.shootout, CUP.last, CUP.mark) == (
        KNOCKOUT,
        (900, 900),
        True,
        4,
        5,
    )
    assert [CUP.length(p) for p in range(1, 6)] == [2700.0, 2700.0, 900.0, 900.0, 0.0]
    ahead = [*LEVEL[:-1], goal(2, 100, "home"), stop(2)]
    # Decided in ninety minutes: it ends there, and no extra time may start.
    assert why(CUP, [*ahead, END]) is None
    assert why(CUP, [*ahead, start(3)]) == (
        "play goes on after regulation only while the score is level"
    )
    assert CUP.winner(reduce(CUP, told([*ahead, END]))) == "home"
    # Level after ninety: it cannot end, and extra time is played to its end.
    assert why(CUP, [*LEVEL, END]) == "extra time comes next"
    first = [*LEVEL, start(3), goal(3, 300, "away"), stop(3)]
    assert why(CUP, [*first, END]) == "extra time is played to its end"
    assert why(CUP, [*first, start(4)]) is None
    # While extra time is played, regulation stays at its ninety minutes.
    assert CUP.elapsed(reduce(CUP, told(first[:-1]))) == 5400.0
    won = reduce(CUP, told([*first, start(4), stop(4), END]))
    assert (won.home, won.away, CUP.winner(won)) == (1, 2, "away")
    assert won.periods == ((1, 0), (0, 1), (0, 1), (0, 0)) and "kicks" not in won.extras
    # Regulation's score is the one at ninety minutes, whatever extra time added.
    full = scoreboard(CUP, told([*first, start(4), stop(4), END]), "90'").state
    assert (full.home, full.away) == (1, 1) and CUP.elapsed(won) == 5400.0
    # Decided in extra time: no kicks.
    assert why(CUP, [*first, start(4), stop(4), start(5)]) == (
        "play goes on after regulation only while the score is level"
    )
    # Still level after extra time: kicks from the mark, and nothing else ends it.
    assert why(CUP, [*EXTRA, END]) == "kicks from the mark come next"
    assert why(CUP, [*EXTRA, start(5)]) is None
    kicks = [*EXTRA, start(5)]
    assert reduce(CUP, told(kicks)).clock is None
    assert why(CUP, [*kicks, stop(5)]) == "the kicks are not decided"
    scored = ("score", dict(period=5, side="home", points=1))
    assert why(CUP, [*kicks, scored]) == (
        "a kick from the mark is an attempt, and the score stays as it was"
    )
    unsaid = ("attempt", dict(period=5, side="home"))
    nobody = ("attempt", dict(period=5, detail={"scored": True}))
    for bad in (unsaid, nobody, ("attempt", dict(period=5, side="home", detail={"scored": 1}))):
        assert why(CUP, [*kicks, bad]) == (
            "a kick from the mark names its side and says whether it was scored"
        )
    assert why(CUP, [*kicks, kick("home", True), kick("home", True)]) == (
        "home would be two kicks ahead of away"
    )
    # Three scored against none of three: the fourth kicks cannot change it.
    early = [*kicks]
    for _ in range(3):
        early += [kick("home", True), kick("away", False)]
    assert why(CUP, [*early, kick("home", True)]) == "the kicks are decided"
    assert why(CUP, [*early, stop(5)]) is None
    assert why(CUP, [*early, stop(5), start(6)]) == "this format has no period 6"
    done = reduce(CUP, told([*early, stop(5), END]))
    assert (done.home, done.away, CUP.winner(done)) == (1, 1, "home")
    assert done.extras["kicks"] == {"home": (3, 3), "away": (3, 0)}
    assert done.periods == ((1, 0), (0, 1), (0, 0), (0, 0), (0, 0)) and done.clock is None
    # Other things may happen between kicks, and a card may be shown.
    card = ("foul", dict(period=5, side="away", actors=("a1",), detail={"card": "yellow"}))
    assert why(CUP, [*kicks, kick("home", True), card]) is None
    # Level after five each, they go on kick for kick until one scores and one misses.
    long = [*kicks]
    for scored in (True, False, True, True, False):
        long += [kick("away", scored), kick("home", scored)]
    assert why(CUP, [*long, stop(5)]) == "the kicks are not decided"
    long += [kick("away", True)]
    assert why(CUP, [*long, stop(5)]) == "the kicks are not decided"
    long += [kick("home", False)]
    assert why(CUP, [*long, kick("away", True)]) == "the kicks are decided"
    away = reduce(CUP, told([*long, stop(5), END]))
    assert CUP.winner(away) == "away" and away.extras["kicks"]["away"] == (6, 4)
    # Sides may take turns in pairs: home, away, away, home.
    pairs = [kick("home", True), kick("away", True), kick("away", True), kick("home", True)]
    assert reduce(CUP, told([*kicks, *pairs])).extras["kicks"] == {
        "home": (2, 2),
        "away": (2, 2),
    }
    # What a cup match may end as: level with either side through, never a draw.
    assert CUP.valid_final(None, 1, 1) and CUP.valid_final(None, 2, 1)
    assert not CUP.valid_final(done, 0, 0) and not CUP.valid_final(None, 1.5, 1.5)
    assert CUP.valid_result(None, 1, 1, 1) and CUP.valid_result(None, -1, 1, 1)
    assert not CUP.valid_result(None, 0, 1, 1) and not CUP.valid_result(None, 0)
    assert CUP.valid_result(None, 1, 2, 1) and not CUP.valid_result(None, -1, 2, 1)
    assert not CUP.valid_result(None, 2, 1, 1)
    assert CUP.winner(reduce(CUP, told(kicks))) is None


def test_other_formats_go_straight_to_the_kicks_or_cannot_end_level():
    straight = soccer(extra=())
    assert (straight.last, straight.mark, straight.length(3)) == (2, 3, 0.0)
    assert why(straight, [*LEVEL, END]) == "kicks from the mark come next"
    rows = [*LEVEL, start(3)]
    for _ in range(3):
        rows += [kick("away", True, 3), kick("home", False, 3)]
    final = reduce(straight, told([*rows, stop(3), END]))
    assert (final.home, final.away, straight.winner(final)) == (1, 1, "away")
    # Three kicks each to begin with: decided after two when one side has missed both.
    short = soccer(extra=(), kicks=3)
    two = [*LEVEL, start(3), kick("home", True, 3), kick("away", False, 3)]
    two += [kick("home", True, 3), kick("away", False, 3)]
    assert why(short, [*two, stop(3)]) is None and why(straight, [*two, stop(3)]) is not None
    # One half of extra time of ten minutes, as some competitions have played.
    one = soccer(extra=(600,), shootout=False)
    assert (one.last, one.mark, one.length(3)) == (3, None, 600.0)
    winning = ("score", dict(period=3, clock=300.0, side="home", points=1))
    played = [*LEVEL, start(3), winning, stop(3), END]
    assert one.winner(reduce(one, told(played))) == "home"
    # With no kicks to follow, a match that must have a winner cannot end level.
    assert why(one, [*LEVEL, start(3), stop(3), END]) == "soccer of this format cannot end level"
    assert why(one, [*LEVEL, start(3), stop(3), start(4)]) == "this format has no period 4"
    assert not one.valid_final(None, 1, 1) and one.valid_final(None, 1, 1, regulation=True)
    assert not one.valid_result(None, 1, 1, 1) and one.valid_result(None, 1, 1, 1, regulation=True)
    with pytest.raises(ValueError, match="a format that plays on from a level score has no draws"):
        SoccerRules(SOCCER, extra=(900, 900))
    with pytest.raises(ValueError, match="a format that plays on from a level score has no draws"):
        SoccerRules(SOCCER, shootout=True)
    with pytest.raises(ValueError, match="soccer rules are for soccer"):
        SoccerRules(BASKETBALL)
    with pytest.raises(ValueError, match="an extra period lasts a whole number of seconds"):
        soccer(extra=(900, 0))
    with pytest.raises(ValueError, match="each side takes at least one kick"):
        soccer(kicks=0)


def settled(home, away, best=5):
    """A second reading of whether kicks are decided: try every way the rest could go.

    The kicks left are those up to ``best`` each, or after that the one
    that brings the sides level in number. It is decided when the same
    side is ahead however they go.
    """
    left = []
    for side, (taken, _) in (("home", home), ("away", away)):
        other = (away if side == "home" else home)[0]
        left += [side] * (
            max(best - taken, 0) if min(home[0], away[0]) < best else max(other - taken, 0)
        )
    ends = set()
    for scored in product((0, 1), repeat=len(left)):
        tally = {"home": home[1], "away": away[1]}
        for side, add in zip(left, scored, strict=True):
            tally[side] += add
        ends.add((tally["home"] > tally["away"]) - (tally["home"] < tally["away"]))
    return ends in ({1}, {-1})


def test_when_kicks_are_decided():
    assert not decided((0, 0), (0, 0)) and not decided((5, 5), (5, 5))
    assert decided((3, 3), (3, 0)) and not decided((3, 3), (2, 0))
    assert decided((3, 3), (2, 0), best=3) and decided((5, 3), (4, 4))
    assert not decided((5, 3), (4, 3)) and decided((5, 3), (5, 2))
    assert not decided((6, 4), (5, 3)) and decided((6, 4), (6, 3))
    assert not decided((6, 4), (6, 4)) and decided((1, 0), (1, 1), best=1)
    for best in (1, 2, 3):
        counts = range(best + 3)
        for ht, at_ in product(counts, repeat=2):
            if abs(ht - at_) > 1:
                continue
            for hs, as_ in product(range(ht + 1), range(at_ + 1)):
                assert decided((ht, hs), (at_, as_), best) == settled((ht, hs), (at_, as_), best)


@given(
    st.lists(st.booleans(), max_size=40),
    st.booleans(),
    st.sampled_from([1, 3, 5]),
    st.booleans(),
)
@settings(max_examples=300, deadline=None)
def test_generated_kicks_end_exactly_when_no_run_of_the_rest_could_change_the_winner(
    outcomes, home_first, best, pairs
):
    rules = soccer(kicks=best)
    order = ("home", "away") if home_first else ("away", "home")
    rows, taken = [*EXTRA, start(5)], {"home": (0, 0), "away": (0, 0)}
    state = reduce(rules, told(rows))
    for n, scored in enumerate(outcomes):
        # In turn, or in pairs after the first kick: A, B, B, A, A, B.
        side = order[((n + 1) // 2) % 2] if pairs else order[n % 2]
        action = told([*rows, kick(side, scored)])[-1]
        reason = rules.legal(state, action)
        if settled(taken["home"], taken["away"], best):
            assert reason == "the kicks are decided"
            break
        assert reason is None
        rows.append(kick(side, scored))
        state = rules.apply(state, action)
        taken[side] = (taken[side][0] + 1, taken[side][1] + scored)
        assert state.extras["kicks"] == taken
    over = settled(taken["home"], taken["away"], best)
    assert (why(rules, [*rows, stop(5)]) is None) == over
    if over:
        final = reduce(rules, told([*rows, stop(5), END]))
        ahead = "home" if taken["home"][1] > taken["away"][1] else "away"
        assert rules.winner(final) == ahead and (final.home, final.away) == (1, 1)


moments = st.lists(
    st.tuples(st.integers(0, 3000), st.sampled_from(["home", "away"]), st.sampled_from("gggcrp")),
    max_size=8,
)


@given(
    moments,
    moments,
    moments,
    moments,
    st.booleans(),
    st.lists(st.booleans(), min_size=40, max_size=40),
)
@settings(max_examples=200, deadline=None)
def test_generated_matches_reduce_to_a_tally_kept_by_hand(one, two, three, four, cup, spots):
    rules = CUP if cup else SOCCER_RULES
    rows, score, by_period, off = [], [0, 0], [], [0, 0]

    def play(period, happenings):
        rows.append(start(period))
        here = [0, 0]
        for second, side, what in sorted(happenings):
            second = min(second, LENGTHS[period] + 300)
            n = side == "away"
            if what == "g":
                rows.append(goal(period, second, side))
                score[n] += 1
                here[n] += 1
            elif what == "r":
                rows.append(
                    ("foul", dict(**at(period, second), side=side, detail={"sent_off": True}))
                )
                off[n] += 1
            else:
                kind = "foul" if what == "c" else "play"
                rows.append((kind, dict(**at(period, second), side=side)))
        rows.append(stop(period))
        by_period.append(tuple(here))

    play(1, one)
    play(2, two)
    regulation = tuple(score)
    winner = None
    if cup and score[0] == score[1]:
        play(3, three)
        play(4, four)
        if score[0] == score[1]:
            rows.append(start(5))
            by_period.append((0, 0))
            taken = {"home": (0, 0), "away": (0, 0)}
            for n, scored in enumerate(spots):
                if settled(taken["home"], taken["away"]):
                    break
                side = ("home", "away")[n % 2]
                rows.append(kick(side, scored))
                taken[side] = (taken[side][0] + 1, taken[side][1] + scored)
            if not settled(taken["home"], taken["away"]):
                # Forty kicks without an end: the match is still being decided.
                assert why(rules, [*rows, stop(5)]) == "the kicks are not decided"
                return
            rows.append(stop(5))
            winner = "home" if taken["home"][1] > taken["away"][1] else "away"
    if score[0] != score[1]:
        winner = "home" if score[0] > score[1] else "away"
    actions = told([*rows, END])
    state = reduce(rules, actions)
    assert (state.phase, state.home, state.away) == ("final", *score)
    assert state.periods == tuple(by_period) and rules.winner(state) == winner
    assert state.extras.get("dismissed", (0, 0)) == tuple(off)
    assert state.applied == len(actions) and state.skipped == 0
    full = scoreboard(rules, actions, "90'").state
    assert (full.home, full.away) == regulation
    half = scoreboard(rules, actions, "halftime").state
    assert (half.home, half.away) == by_period[0]
    result = {"home": 1, "away": -1, None: 0}[winner]
    assert rules.valid_final(None, *score) and rules.valid_result(None, result, *score)


def row(id, period, second, team, player, name="Pass", sub="Simple pass", tags=()):
    return {
        "id": id,
        "matchPeriod": period,
        "eventSec": float(second),
        "teamId": team,
        "playerId": player,
        "eventName": name,
        "subEventName": sub,
        "tags": [{"id": tag} for tag in tags],
    }


def record(changes_home=(), changes_away=(), **fields):
    def team(side, first, changes):
        return {
            "side": side,
            "teamId": 10 if side == "home" else 20,
            "formation": {
                "lineup": [{"playerId": first + n} for n in (1, 2)],
                "bench": [{"playerId": first + n} for n in (3, 4)],
                "substitutions": [
                    {"playerIn": i, "playerOut": o, "minute": m} for i, o, m in changes
                ],
            },
        }

    return {
        "wyId": 7,
        "status": "Played",
        "dateutc": "2018-06-14 15:00:00",
        "gameweek": 0,
        "teamsData": {"10": team("home", 100, changes_home), "20": team("away", 200, changes_away)},
        **fields,
    }


def test_the_public_data_set_is_read_as_actions_with_nothing_made_up():
    match = record(
        # In the thirtieth minute, at halftime, and in the ninetieth, which is also added time.
        changes_home=[(103, 101, 30), (104, 102, 46)],
        changes_away=[(203, 201, 90), (204, 202, 93)],
    )
    events = [
        row(1, "1H", 5, 10, 101),
        row(2, "1H", 700, 10, 101, "Shot", "Shot", (101, 401)),
        # The goalkeeper's record of the same goal is not a second one.
        row(3, "1H", 701, 20, 201, "Save attempt", "Save attempt", (101,)),
        row(4, "1H", 1700, 20, 202, "Foul", "Foul", (1702,)),
        row(5, "1H", 1745, 10, 101),
        row(6, "1H", 1750, 20, 201),
        row(7, "1H", 1790, 10, 101, "Shot", "Shot", (1801,)),
        row(8, "1H", 1795, 10, 103),
        row(9, "1H", 1900, 10, 102, "Offside", ""),
        row(10, "1H", 2000, 20, 0, "Interruption", "Whistle"),
        # Three minutes into added time, an own goal by a home player.
        row(11, "1H", 2880, 10, 102, "Others on the ball", "Touch", (102,)),
        row(12, "2H", 3, 10, 104),
        row(13, "2H", 600, 20, 202, "Free Kick", "Penalty", (101,)),
        row(14, "2H", 900, 20, 202, "Free Kick", "Free kick shot"),
        row(15, "2H", 1000, 10, 104, "Foul", "Foul", (1703,)),
        row(16, "2H", 2650, 20, 201),
        row(17, "2H", 2820, 20, 201),
        row(18, "2H", 2830, 20, 203),
        # Shown a red card from the bench, after going off.
        row(19, "2H", 2900, 10, 101, "Foul", "Protest", (1701,)),
    ]
    actions = wyscout_soccer(match, events, MATCH)
    assert [a.sequence for a in actions] == sorted({a.sequence for a in actions})
    shown = [(a.kind, a.period, a.side, a.points, a.actors, a.origin) for a in actions]
    assert shown == [
        ("period_start", 1, None, 0, (), "inferred"),
        ("play", 1, "home", 0, ("101",), "observed"),
        ("score", 1, "home", 1, ("101",), "observed"),
        ("play", 1, "away", 0, ("201",), "observed"),
        ("foul", 1, "away", 0, ("202",), "observed"),
        ("play", 1, "home", 0, ("101",), "observed"),
        ("play", 1, "away", 0, ("201",), "observed"),
        ("attempt", 1, "home", 0, ("101",), "observed"),
        # After the last thing the player going off did in the minute.
        ("substitution", 1, "home", 0, ("103", "101"), "observed"),
        ("play", 1, "home", 0, ("103",), "observed"),
        ("turnover", 1, "home", 0, ("102",), "observed"),
        ("stoppage", 1, "away", 0, (), "observed"),
        ("score", 1, "away", 1, ("102",), "observed"),
        ("period_end", 1, None, 0, (), "inferred"),
        ("period_start", 2, None, 0, (), "inferred"),
        # At halftime: once the half has started, before anything in it.
        ("substitution", 2, "home", 0, ("104", "102"), "observed"),
        ("play", 2, "home", 0, ("104",), "observed"),
        ("score", 2, "away", 1, ("202",), "observed"),
        ("attempt", 2, "away", 0, ("202",), "observed"),
        ("foul", 2, "home", 0, ("104",), "observed"),
        ("play", 2, "away", 0, ("201",), "observed"),
        # Listed for the ninety-third minute of a match with no extra time: added time,
        # and nothing by the player going off in it, so at the start of that minute.
        ("substitution", 2, "away", 0, ("204", "202"), "observed"),
        ("play", 2, "away", 0, ("201",), "observed"),
        # The ninetieth minute stands for added time too.
        ("substitution", 2, "away", 0, ("203", "201"), "observed"),
        ("play", 2, "away", 0, ("203",), "observed"),
        ("foul", 2, "home", 0, ("101",), "observed"),
        ("period_end", 2, None, 0, (), "inferred"),
        ("end", 2, None, 0, (), "inferred"),
    ]
    by_id = {a.detail.get("id"): a for a in actions if "id" in a.detail}
    assert by_id[2].clock == 2000.0 and by_id[2].detail["second"] == 700.0
    assert by_id[11].clock == 0.0 and by_id[11].detail["own_goal"] is True
    assert by_id[4].detail["card"] == "yellow" and "sent_off" not in by_id[4].detail
    assert by_id[15].detail["card"] == "second yellow" and by_id[15].detail["sent_off"] is True
    assert by_id[19].detail["card"] == "red" and by_id[19].detail["sent_off"] is True
    assert by_id[13].detail == {
        "type": "Free Kick",
        "subtype": "Penalty",
        "id": 13,
        "second": 600.0,
    }
    changes = {a.actors: a for a in actions if a.kind == "substitution"}
    first = changes["103", "101"]
    assert (first.clock, first.detail["second"], first.detail["minute"]) == (910.0, 1790.0, 30)
    assert first.detail["placed"] == "within its minute"
    assert (changes["104", "102"].clock, changes["104", "102"].detail["second"]) == (2700.0, 0.0)
    assert (changes["203", "201"].clock, changes["203", "201"].detail["second"]) == (0.0, 2820.0)
    assert (changes["204", "202"].clock, changes["204", "202"].detail["second"]) == (0.0, 2820.0)
    # Nothing in the source says when anything reached a reader, and no time is made up.
    assert all(a.available_at is None and a.effective_at is None for a in actions)
    assert all(a.basis == "estimated" and a.key is None for a in actions)
    state = reduce(SOCCER_RULES, actions)
    assert (state.phase, state.home, state.away, state.periods) == ("final", 1, 2, ((1, 1), (0, 1)))
    assert state.extras["dismissed"] == (2, 0)
    # Who took part, and the lineups those substitutions make.
    cast = wyscout_cast(match)
    assert cast["starts"] == datetime(2018, 6, 14, 15, tzinfo=UTC)
    assert cast["sides"] == {"home": "10", "away": "20"} and set(cast["teams"]) == {"10", "20"}
    assert [(p["id"], p["starter"], p["played"], p["on"], p["off"]) for p in cast["players"]] == [
        ("101", True, True, None, 30),
        ("102", True, True, None, 46),
        ("103", False, True, 30, None),
        ("104", False, True, 46, None),
        ("201", True, True, None, 90),
        ("202", True, True, None, 93),
        ("203", False, True, 90, None),
        ("204", False, True, 93, None),
    ]
    told_ = lineups(SOCCER_RULES, actions, {"home": ["101", "102"], "away": ["201", "202"]})
    assert told_.sound and told_.finished and told_.played == 5400.0
    assert [(s.players, s.start, s.end, s.scored, s.conceded) for s in told_.of("home")] == [
        (("101", "102"), 0.0, 1790.0, 1, 0),
        (("102", "103"), 1790.0, 2700.0, 0, 1),
        (("103", "104"), 2700.0, 3700.0, 0, 1),
        # A second yellow: one short from then, and nobody comes on.
        (("103",), 3700.0, 5400.0, 0, 0),
    ]
    # Changes made in added time take no time off the clock. The red card shown to a
    # player already taken off changes nothing on the pitch.
    assert [(s.players, s.start, s.end, s.scored, s.conceded) for s in told_.of("away")] == [
        (("201", "202"), 0.0, 5400.0, 2, 1),
        (("203", "204"), 5400.0, 5400.0, 0, 0),
    ]
    assert told_.seconds() == {
        "101": 1790.0,
        "102": 2700.0,
        "103": 3610.0,
        "104": 1000.0,
        "201": 5400.0,
        "202": 5400.0,
        "203": 0.0,
        "204": 0.0,
    }
    # With a time of receipt for the whole match, and the source's own names as keys.
    now = datetime(2027, 1, 2, tzinfo=UTC)
    kept = wyscout_soccer(match, events, MATCH, available=now, basis="recorded", keys=True)
    assert all(a.available_at == now and a.basis == "recorded" for a in kept)
    assert [a.key for a in kept[:3]] == ["period_start-1", "1", "2"]
    assert kept[8].key == "substitution-103-101" and len({a.key for a in kept}) == len(kept)
    # A match the record does not call played is left open.
    unplayed = wyscout_soccer({**match, "status": "Postponed"}, events, MATCH)
    assert unplayed[-1].kind == "foul" and len(unplayed) == len(actions) - 2
    assert reduce(SOCCER_RULES, unplayed).phase == "live"
    with pytest.raises(ValueError, match="a match has a home side and an away side"):
        wyscout_soccer(
            {**match, "teamsData": {"10": {"side": "home"}, "20": {"side": "home"}}}, events, MATCH
        )
    late = record(changes_home=[(103, 101, 97)])
    with pytest.raises(ValueError, match="a substitution in period 3, which has no events"):
        wyscout_soccer(late, [*events, row(30, "E2", 5, 10, 102)], MATCH, rules=CUP)
    # The rules come from where the match was played.
    league, cup = {"format": "Domestic league"}, {"format": "International cup"}
    assert wyscout_format(league, {"gameweek": 0}) is SOCCER_RULES
    assert wyscout_format(league, {"gameweek": 38}) is SOCCER_RULES
    assert wyscout_format(cup, {"gameweek": 3}) is SOCCER_RULES
    assert wyscout_format(cup, {"gameweek": 0}) == CUP


def test_extra_time_and_the_kicks_are_read_into_the_periods_the_format_gives_them():
    match = record(changes_home=[(103, 101, 97), (104, 102, 120)], changes_away=[(203, 201, 108)])
    events = [
        row(1, "1H", 5, 10, 101),
        row(2, "2H", 5, 20, 201),
        row(3, "E1", 10, 10, 101),
        row(4, "E1", 400, 10, 103),
        row(5, "E2", 20, 20, 201),
        row(6, "E2", 130, 20, 203),
        row(7, "E2", 960, 10, 102),
        row(8, "P", 10, 10, 103, "Free Kick", "Penalty", (101,)),
        row(9, "P", 11, 20, 202, "Save attempt", "Save attempt", (101,)),
        row(10, "P", 60, 20, 202, "Free Kick", "Penalty"),
        row(11, "P", 120, 10, 104, "Free Kick", "Penalty", (101,)),
        row(12, "P", 180, 20, 203, "Free Kick", "Penalty"),
        row(13, "P", 240, 10, 103, "Free Kick", "Penalty", (101,)),
        row(14, "P", 300, 20, 202, "Free Kick", "Penalty"),
    ]
    actions = wyscout_soccer(match, events, MATCH, rules=CUP)
    state = reduce(CUP, actions)
    assert (state.phase, state.period, state.home, state.away) == ("final", 5, 0, 0)
    assert state.extras["kicks"] == {"home": (3, 3), "away": (3, 0)}
    assert CUP.winner(state) == "home"
    taken = [a for a in actions if a.period == 5 and a.kind == "attempt"]
    assert [(a.side, a.detail["scored"], a.clock) for a in taken] == [
        ("home", True, None),
        ("away", False, None),
        ("home", True, None),
        ("away", False, None),
        ("home", True, None),
        ("away", False, None),
    ]
    assert [a.kind for a in actions if a.period == 5][:3] == ["period_start", "attempt", "play"]
    changes = {a.actors: (a.period, a.clock) for a in actions if a.kind == "substitution"}
    # Minutes 97 and 108 are in the two halves of extra time, and 120 is the last, added time too.
    assert changes == {
        ("103", "101"): (3, 540.0),
        ("203", "201"): (4, 780.0),
        ("104", "102"): (4, 0.0),
    }
    told_ = lineups(CUP, actions, {"home": ["101", "102"], "away": ["201", "202"]})
    assert told_.sound and told_.played == 7200.0
    assert told_.seconds()["103"] == 7200.0 - 5760.0 and told_.seconds()["104"] == 0.0
    # In a format with no extra time the same kicks are the third period.
    straight = soccer(extra=())
    short = [e for e in events if e["matchPeriod"] in ("1H", "2H", "P")]
    read = wyscout_soccer(record(), short, MATCH, rules=straight)
    assert {a.period for a in read} == {1, 2, 3}
    assert straight.winner(reduce(straight, read)) == "home"
    # A league's rules have no such period, and say so when the actions are read.
    with pytest.raises(Illegal, match="this format has no period 3"):
        reduce(SOCCER_RULES, wyscout_soccer(record(), short, MATCH))


def test_a_player_sent_off_leaves_the_floor_and_an_own_goal_is_the_other_side_s_player():
    starters = {"home": ["h1", "h2"], "away": ["a1", "a2"]}
    rows = [
        start(1),
        goal(1, 100, "away", "h2", own_goal=True),
        ("foul", dict(**at(1, 600), side="home", actors=("h2",), detail={"sent_off": True})),
        goal(1, 700, "away", "a1"),
        # Sent off from the bench: nobody leaves the floor.
        ("foul", dict(**at(1, 800), side="away", actors=("a7",), detail={"sent_off": True})),
        # An own goal credited to a player who had been sent off, and a shot by him.
        goal(1, 900, "away", "h2", own_goal=True),
        ("attempt", dict(**at(1, 1000), side="home", actors=("h2",))),
        # An own goal by a player of the side it counted for is not one.
        goal(1, 1100, "home", "h1", own_goal=True),
        stop(1),
        start(2),
        stop(2),
        END,
    ]
    told_ = lineups(SOCCER_RULES, told(rows), starters)
    assert [(s.players, s.start, s.end, s.scored, s.conceded) for s in told_.of("home")] == [
        (("h1", "h2"), 0.0, 600.0, 0, 1),
        (("h1",), 600.0, 5400.0, 1, 2),
    ]
    assert [(s.players, s.scored, s.conceded) for s in told_.of("away")] == [(("a1", "a2"), 3, 1)]
    assert [(f.at, f.side, f.reason) for f in told_.faults] == [
        (900.0, "away", "h2 scored and was not on the floor"),
        (1000.0, "home", "h2 shot and was not on the floor"),
        (1100.0, "home", "h1 scored and was not on the floor"),
    ]
    assert told_.seconds() == {"h1": 5400.0, "h2": 600.0, "a1": 5400.0, "a2": 5400.0}
    assert told_.plus_minus() == {"h1": -2, "h2": -1, "a1": 2, "a2": 2}


COLLECTION = "10.6084/m9.figshare.c.4415000.v5"
SUMS = Path(__file__).with_name("soccer_match_event_dataset.sha256")
ARCHIVE = os.environ.get("STATSEYE_SOCCER_EVENTS")
EVERY = os.environ.get("STATSEYE_FULL_ARCHIVE") == "1"
CUPS = ("European_Championship", "World_Cup")
LEAGUES = ("England", "France", "Germany", "Italy", "Spain")


def sums() -> dict[str, str]:
    found = {}
    for line in SUMS.read_text().splitlines():
        digest, name = line.split("  ")
        assert name not in found, f"{name} is listed twice"
        found[name] = digest
    return found


def pinned(name) -> Path:
    """A file of the data set, once its bytes are the ones the figures were counted from."""
    expected = sums().get(name)
    assert expected is not None, f"{name} is not a file of the data set {COLLECTION}"
    path = Path(ARCHIVE) / name
    found = hashlib.sha256(path.read_bytes()).hexdigest()
    assert found == expected, (
        f"{name} is not the file of {COLLECTION} that the figures here were counted from: "
        f"its SHA-256 is {found}, and the list has {expected}"
    )
    return path


def loaded(name):
    with open(pinned(name), encoding="utf-8") as file:
        return json.load(file)


def test_the_data_set_s_files_are_listed_with_their_sums():
    listed = sums()
    assert sorted(listed) == sorted(
        [
            *(f"{kind}_{name}.json" for kind in ("events", "matches") for name in CUPS + LEAGUES),
            "competitions.json",
            "playerank.json",
            "players.json",
            "teams.json",
        ]
    )
    assert all(len(d) == 64 and set(d) <= set("0123456789abcdef") for d in listed.values())
    assert len(set(listed.values())) == len(listed)


def team(id):
    return Ref("wyscout", "participant", f"team:{id}")


@pytest.mark.skipif(not ARCHIVE, reason="set STATSEYE_SOCCER_EVENTS to the public soccer data set")
def test_real_matches_rebuild_to_the_scores_scorers_cards_and_tables_the_data_set_lists(tmp_path):
    formats = {c["wyId"]: c for c in loaded("competitions.json")}
    minutes = defaultdict(dict)
    for line in loaded("playerank.json"):
        minutes[line["matchId"]][str(line["playerId"])] = line["minutesPlayed"]
    tally, reasons, apart, late, owned = Counter(), Counter(), Counter(), Counter(), Counter()
    odd = {"score": [], "half": [], "winner": [], "unsound": []}
    for name in CUPS + LEAGUES if EVERY else CUPS:
        matches = {m["wyId"]: m for m in loaded(f"matches_{name}.json")}
        events = defaultdict(list)
        for event in loaded(f"events_{name}.json"):
            events[event["matchId"]].append(event)
        assert set(events) == set(matches)
        # For each team: matches, won, drawn, lost, goals for and against.
        games, casts, points = {}, {}, defaultdict(lambda: [0, 0, 0, 0, 0, 0])
        for id, match in sorted(matches.items()):
            rules = wyscout_format(formats[match["competitionId"]], match)
            key = EventKey("soccer", name.lower().replace("_", "-"), "all", str(id))
            actions = wyscout_soccer(match, events[id], key, rules=rules)
            # Every match is legal by its own format's rules, from first action to last.
            state = reduce(rules, actions, strict=True)
            tally["matches"] += 1
            assert state.phase == "final" and state.skipped == 0
            assert state.applied == len(actions) and len(actions) > len(events[id])
            sides = {data["side"]: data for data in match["teamsData"].values()}
            listed = {
                part: tuple(sides[side][part] for side in ("home", "away"))
                for part in ("scoreHT", "score", "scoreET", "scoreP")
            }
            long = match["duration"] != "Regular"
            final = listed["scoreET"] if long else listed["score"]
            tally[match["duration"]] += 1
            # How far a match went is the format's to allow and the score's to decide.
            assert state.period == {"Regular": 2, "ExtraTime": 4, "Penalties": 5}[match["duration"]]
            assert long <= (rules == CUP)
            if (state.home, state.away) != final:
                odd["score"].append(id)
            if state.periods[0] != listed["scoreHT"]:
                odd["half"].append(id)
            if (state.home, state.away) != final:
                # The events and the record disagree on the score. Nothing more is asked.
                continue
            tally["final scores equal"] += 1
            regulation = tuple(a + b for a, b in zip(*state.periods[:2], strict=True))
            assert regulation == listed["score"]
            shown = scoreboard(rules, actions, "90'").state
            assert (shown.home, shown.away) == listed["score"]
            if state.periods[0] == listed["scoreHT"]:
                shown = scoreboard(rules, actions, "halftime").state
                assert (shown.home, shown.away) == listed["scoreHT"]
            kicks = state.extras.get("kicks")
            if match["duration"] == "Penalties":
                assert (kicks["home"][1], kicks["away"][1]) == listed["scoreP"]
                assert state.home == state.away and listed["scoreP"][0] != listed["scoreP"][1]
            else:
                assert kicks is None and listed["scoreP"] == (0, 0)
            # The winner, from the record's own scores. Its winner field is checked apart.
            ahead = (final[0] > final[1]) - (final[0] < final[1])
            ahead = ahead or (listed["scoreP"][0] > listed["scoreP"][1]) - (
                listed["scoreP"][0] < listed["scoreP"][1]
            )
            winner = rules.winner(state)
            assert winner == {1: "home", -1: "away", 0: None}[ahead]
            named = {0: None, sides["home"]["teamId"]: "home", sides["away"]["teamId"]: "away"}
            if named[match["winner"]] != winner:
                odd["winner"].append(id)
            # Each player's goals, own goals and cards, against the record's own list of them.
            goals, own, cards = Counter(), Counter(), defaultdict(set)
            sent = [0, 0]
            for action in actions:
                # Every goal and every card names a player.
                if action.kind == "score":
                    (own if action.detail.get("own_goal") else goals)[action.actors[0]] += 1
                if "card" in action.detail:
                    cards[action.actors[0]].add(action.detail["card"])
                if action.detail.get("sent_off"):
                    sent[action.side == "away"] += 1
            assert state.extras.get("dismissed", (0, 0)) == tuple(sent)
            for side in ("home", "away"):
                formation = sides[side]["formation"]
                for player in formation["lineup"] + formation["bench"]:
                    who = str(player["playerId"])
                    red = bool(cards[who] & {"red", "second yellow"})
                    same = (
                        goals[who] == int(player["goals"].replace("null", "0")),
                        ("yellow" in cards[who]) == (player["yellowCards"] != "0"),
                        red == (player["redCards"] != "0"),
                    )
                    tally["players listed"] += 1
                    for what, equal in zip(("goals", "yellow", "red"), same, strict=True):
                        tally[f"{what} as listed"] += equal
                    # The league files give 2 in this field for many players who scored
                    # no own goal, so it is counted by what it says and what was found.
                    owned[f"listed {player['ownGoals']}, found {own[who]}"] += 1
                    tally["goals"] += goals[who]
                    tally["own goals"] += own[who]
                    tally["shown a yellow card"] += "yellow" in cards[who]
                    tally["sent off"] += red
            # Every goal has a scorer among the players the record lists.
            assert sum(goals.values()) + sum(own.values()) == state.home + state.away
            # Who was on the pitch, from the starters and the substitutions.
            cast = wyscout_cast(match)
            side_of = {id_: side for side, id_ in cast["sides"].items()}
            starters = {"home": [], "away": []}
            for player in cast["players"]:
                if player["starter"]:
                    starters[side_of[player["team"]]].append(player["id"])
            game = lineups(rules, actions, starters)
            assert game.finished and game.skipped == 0 and game.size == 11
            assert game.played == {2: 5400.0, 4: 7200.0, 5: 7200.0}[state.period]
            assert {s: sum(x.scored for x in game.of(s)) for s in ("home", "away")} == {
                "home": state.home,
                "away": state.away,
            }
            unlisted = any(
                not isinstance(sides[side]["formation"]["substitutions"], list) for side in sides
            )
            if unlisted:
                # The record gives one side's substitutions as unknown.
                tally["substitutions not listed"] += 1
            elif not game.sound:
                odd["unsound"].append(id)
                for fault in game.faults:
                    reasons[fault.reason.split(" ", 1)[1]] += 1
            else:
                tally["lineups sound"] += 1
                seconds = game.seconds()
                assert set(seconds) == {p["id"] for p in cast["players"] if p["played"]}
                gone = {
                    a.actors[0]
                    for a in actions
                    if a.detail.get("sent_off") and a.actors[0] in seconds
                }
                for side in ("home", "away"):
                    # Eleven until someone is sent off, and one fewer each time.
                    sizes = [len(s.players) for s in game.of(side)]
                    assert sizes[0] == 11 and sizes == sorted(sizes, reverse=True)
                    off = sum(
                        side_of[p["team"]] == side for p in cast["players"] if p["id"] in gone
                    )
                    # One sent off after being taken off leaves the eleven as they were.
                    assert 11 - off <= sizes[-1] <= 11
                    tally["sides short at the end"] += sizes[-1] < 11
                # Minutes, against the data set's own file of them. That file is worked out
                # from the same substitutions, so this checks the reading and not the facts.
                changed = {p["id"] for p in cast["players"] if p["on"] or p["off"]}
                for who, told_ in minutes[id].items():
                    if who not in seconds:
                        late["only in the minutes file"] += 1
                        continue
                    gap = abs(seconds[who] / 60 - told_)
                    if gap <= 1.0001:
                        apart["within a minute"] += 1
                    elif who in gone:
                        apart["sent off"] += 1
                    elif not 0 <= told_ <= game.played / 60:
                        apart["the file's minutes are not in the match"] += 1
                    elif who in changed:
                        apart["came on or went off"] += 1
                    else:
                        apart["played throughout"] += 1
            # The table: every side's results from the actions alone.
            games[key], casts[key] = (rules, actions), cast
            for side, way in (("home", 1), ("away", -1)):
                line = points[sides[side]["teamId"]]
                mine, theirs = final[::way]
                line[0] += 1
                # A match settled by kicks is won and lost, with its score level.
                line[2 - ahead * way] += 1
                line[4] += mine
                line[5] += theirs
        # One history of the competition's matches, the two formats of a cup joined.
        whole = join(
            *(
                history(rules, [actions for used, actions in games.values() if used == rules])
                for rules in (SOCCER_RULES, CUP)
                if any(used == rules for used, _ in games.values())
            )
        )
        assert len(whole.games) == len(games) and not whole.unfinished
        with Ledger(tmp_path / f"{name}.sqlite") as names:
            registry = Identity(names)
            with registry.write(received=NOW, by="soccer data set", whole=True) as w:
                for key, cast in casts.items():
                    ref = w.record(Ref.event("wyscout", key), starts=cast["starts"].isoformat())
                    for side, id_ in cast["sides"].items():
                        w.appear(ref, team(id_), side=side, source="wyscout")
            merged = registry.at(NOW).merged({"wyscout": whole})
            table = merged.records()
            got = {r.participant: r for r in table}
            assert set(got) == {team(id_).key for id_ in points}
            for id_, line in points.items():
                found = got[team(id_).key]
                assert [found.games, found.won, found.drew, found.lost] == line[:4]
                assert [found.scored, found.conceded, found.no_result] == [*line[4:], 0]
            # Three points for a win and one for a draw, then goal difference.
            top = max(table, key=lambda r: (3 * r.won + r.drew, r.scored - r.conceded))
            if name in TABLES:
                # The champions' line in the season's final table as published.
                assert (len(table), top.games, 3 * top.won + top.drew) == TABLES[name][:3]
                assert (top.won, top.drew, top.lost, top.scored, top.conceded) == TABLES[name][3:]
            # One side's view: its home and away matches in one question.
            best = next(id_ for id_ in points if team(id_).key == top.participant)
            view = merged.of(team(best))
            assert len(view.games) == top.games and len(view.where(view.won)) == top.won
            assert len(view.where(view.at_home)) + len(view.where(~view.at_home)) == top.games
            assert sum(view.games.values(view.points_for)) == top.scored
            tally["tables"] += 1
    assert tally["matches"] == tally["Regular"] + tally["ExtraTime"] + tally["Penalties"]
    assert tally["matches"] - tally["final scores equal"] == len(odd["score"])
    figures = PINNED[EVERY]
    assert dict(tally) == figures["tally"]
    assert {k: sorted(v) for k, v in odd.items()} == figures["odd"]
    assert dict(reasons) == figures["faults"]
    assert dict(apart) == figures["minutes"] and dict(late) == figures["late"]
    assert dict(owned) == figures["own"]


NOW = datetime.now(UTC)
"""When the registry of the data set's names is written: now, as it is read. The data
set does not say when anything was first known, and its actions are given no time."""
TABLES = {
    "France": (20, 38, 93, 29, 6, 3, 108, 29),
    "Germany": (18, 34, 84, 27, 3, 4, 92, 28),
    "Italy": (20, 38, 95, 30, 5, 3, 86, 24),
    "Spain": (20, 38, 93, 28, 9, 1, 99, 29),
}
"""The 2017-18 champions' lines as published: teams in the league, matches, points, won,
drawn, lost, goals for and against. England's is left out: the events of one of the
champions' matches hold no goal for a match the record gives as 0-1."""
PINNED = {
    False: {
        "faults": {},
        "late": {"only in the minutes file": 1},
        "minutes": {
            "came on or went off": 3,
            "sent off": 5,
            "the file's minutes are not in the match": 11,
            "within a minute": 2744,
        },
        "odd": {"half": [], "score": [], "unsound": [], "winner": []},
        "own": {"listed 0, found 0": 5196, "listed 1, found 1": 15},
        "tally": {
            "ExtraTime": 3,
            "Penalties": 7,
            "Regular": 105,
            "final scores equal": 115,
            "goals": 262,
            "goals as listed": 5211,
            "lineups sound": 115,
            "matches": 115,
            "own goals": 15,
            "players listed": 5211,
            "red as listed": 5211,
            "sent off": 7,
            "shown a yellow card": 424,
            "sides short at the end": 7,
            "tables": 2,
            "yellow as listed": 5211,
        },
    },
    True: {
        "faults": {
            "came on and was already on the floor": 5,
            "lost the ball and was not on the floor": 4,
            "scored and was not on the floor": 2,
            "shot and was not on the floor": 12,
        },
        "late": {"only in the minutes file": 8},
        "minutes": {
            "came on or went off": 16,
            "sent off": 249,
            "the file's minutes are not in the match": 139,
            "within a minute": 45954,
        },
        "odd": {
            "half": [2500001, 2500998, 2565842],
            "score": [2499781],
            "unsound": [
                2499886,
                2499906,
                2499910,
                2501043,
                2516964,
                2516966,
                2565687,
                2565753,
                2565904,
                2575959,
                2575963,
                2575965,
                2575980,
                2576016,
                2576247,
                2576321,
            ],
            "winner": [2499997, 2500012, 2501047, 2501057, 2516941, 2516998, 2565862],
        },
        "own": {
            "listed 0, found 0": 66870,
            "listed 0, found 1": 1,
            "listed 1, found 0": 1,
            "listed 1, found 1": 137,
            "listed 2, found 0": 7025,
            "listed 2, found 1": 26,
            "listed 2, found 2": 2,
        },
        "tally": {
            "ExtraTime": 3,
            "Penalties": 7,
            "Regular": 1931,
            "final scores equal": 1940,
            "goals": 5055,
            "goals as listed": 74058,
            "lineups sound": 1918,
            "matches": 1941,
            "own goals": 168,
            "players listed": 74062,
            "red as listed": 74059,
            "sent off": 339,
            "shown a yellow card": 7439,
            "sides short at the end": 325,
            "substitutions not listed": 6,
            "tables": 7,
            "yellow as listed": 74041,
        },
    },
}
"""Figures for the two cups, and for all seven competitions. ``odd`` names the matches
whose events and record disagree: on the final score, on the score at half-time, the
record's winner against its own score, and lineups that contradict the events."""
