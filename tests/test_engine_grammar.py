"""The event grammar: actions, state derived by sport rules, and what consumes it."""

import os
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")
from hypothesis import given, settings
from hypothesis import strategies as st

from statseye import Ledger
from statseye.core import stamp
from statseye.engine import (
    BASKETBALL,
    FOOTBALL,
    TENNIS,
    Engine,
    EventKey,
    FinishLive,
    Unsupported,
    away,
    home,
    total,
)
from statseye.engine.grammar import (
    BASES,
    Action,
    Illegal,
    SportRules,
    State,
    current,
    decision,
    grouped,
    plays,
    reduce,
    remainder,
    scoreboard,
    timeline,
    trace,
    versions,
)
from statseye.engine.rules import BASKETBALL_RULES, FOOTBALL_RULES, rules_for
from statseye.engine.translate import NFLVERSE, espn_basketball, nflverse
from statseye.finish import Finish

ROOT = Path(__file__).resolve().parents[1]
GAME = EventKey("basketball", "nba", "2027", "g1")
BOWL = EventKey("american-football", "nfl", "2026", "2026_01_AAA_BBB")
T = datetime(2026, 11, 1, 23, tzinfo=UTC)
STEP = timedelta(seconds=30)
SECOND = timedelta(seconds=1)
# Each period's scores as (side, points, seconds left).
QUARTERS = (
    [("home", 2, 700), ("away", 3, 650), ("home", 1, 300)],
    [("away", 2, 500), ("home", 3, 20)],
    [("home", 2, 600), ("away", 2, 100)],
    [("away", 3, 119), ("home", 2, 40), ("home", 1, 3)],
)


def game(periods=QUARTERS, *, event=GAME, end=True, start=T):
    """A whole game as actions 30 seconds apart: periods open, score and close."""
    steps = []
    for n, scores in enumerate(periods, 1):
        steps.append(("period_start", dict(period=n)))
        for side, points, clock in scores:
            steps.append(("score", dict(period=n, side=side, points=points, clock=clock)))
        steps.append(("period_end", dict(period=n, clock=0)))
    if end:
        steps.append(("end", dict(period=len(periods))))
    return [
        Action(event=event, sequence=10 * (i + 1), kind=kind, available_at=start + i * STEP, **f)
        for i, (kind, f) in enumerate(steps)
    ]


def edit(action, **changes):
    fields = {name: getattr(action, name) for name in Action.__dataclass_fields__}
    return Action(**{**fields, **changes})


def test_football_and_tennis_have_their_own_structure():
    assert FOOTBALL.checkpoint("halftime").elapsed == 1800 and FOOTBALL.draws
    assert FOOTBALL.checkpoint("4Q 02:00").elapsed == 3480
    assert FOOTBALL.checkpoint("end 3Q").label == "end 3Q"
    assert TENNIS.checkpoint("pregame").pregame and not TENNIS.draws
    with pytest.raises(ValueError, match="tennis has no game clock"):
        TENNIS.checkpoint("halftime")
    assert (
        rules_for(BASKETBALL) is BASKETBALL_RULES
        and rules_for("american-football").sport is FOOTBALL
    )
    assert rules_for(TENNIS).sport is TENNIS
    assert rules_for("soccer").sport.key == "soccer"
    with pytest.raises(KeyError, match="no event rules for cricket"):
        rules_for("cricket")
    assert isinstance(BASKETBALL_RULES, SportRules)


def test_state_follows_from_the_actions_and_nothing_else():
    actions = game()
    state = reduce(BASKETBALL_RULES, actions)
    assert (state.home, state.away, state.phase, state.period) == (11, 10, "final", 4)
    assert state.periods == ((3, 3), (3, 2), (2, 2), (3, 3))
    assert state.applied == len(actions) and state.skipped == 0 and state.lead == 1
    assert BASKETBALL_RULES.terminal(state) and not BASKETBALL_RULES.terminal(State())
    seen = list(trace(BASKETBALL_RULES, actions))
    # Every prefix reduces to the state the trace reported there.
    for i, (action, at) in enumerate(seen):
        assert at == reduce(BASKETBALL_RULES, actions[: i + 1]) and at.sequence == action.sequence
    elapsed = [BASKETBALL_RULES.elapsed(s) for _, s in seen]
    assert elapsed == sorted(elapsed) and elapsed[0] == 0 and elapsed[-1] == 2880
    assert BASKETBALL_RULES.elapsed(seen[1][1]) == 20 and seen[1][1].clock == 700
    assert state.to_dict()["periods"][0] == [3, 3]
    # Order of arrival does not matter. Sequence does.
    assert reduce(BASKETBALL_RULES, reversed(actions)) == state


def test_the_rules_refuse_what_cannot_happen():
    actions = game()

    def broken(index, **changes):
        return [*actions[:index], edit(actions[index], **changes), *actions[index + 1 :]]

    cases = [
        (actions[1:], "no period is being played"),
        (broken(1, points=4), "no score in basketball is worth 4"),
        (broken(1, period=2), "period 1 is being played, not 2"),
        (broken(1, clock=721), "721 seconds do not fit in period 1"),
        (broken(5, period=3), "period 2 comes next, not 3"),
        ([a for a in actions if a.sequence != 60], "no period is being played"),
        ([a for a in actions if a.sequence != 50], "period 1 has not ended"),
        ([*actions, edit(actions[-1], sequence=999)], "the event has ended"),
        (actions[:5] + [edit(actions[-1], sequence=55, period=1)], "regulation has not ended"),
    ]
    for case, reason in cases:
        with pytest.raises(Illegal, match=reason):
            reduce(BASKETBALL_RULES, case)
    # Skipping instead keeps the rest of the game and counts what was dropped.
    loose = reduce(BASKETBALL_RULES, broken(1, points=4), strict=False)
    assert (loose.home, loose.away, loose.skipped, loose.phase) == (9, 10, 1, "final")
    level = [[("home", 2, 100)], [], [], [("away", 2, 100)]]
    with pytest.raises(Illegal, match="basketball cannot end level"):
        reduce(BASKETBALL_RULES, game(level))
    with pytest.raises(Illegal, match="an extra period needs a level score"):
        reduce(BASKETBALL_RULES, game([*QUARTERS, [("home", 2, 100)]]))
    extra = reduce(BASKETBALL_RULES, game([*level, [("away", 3, 200)]]))
    assert (extra.home, extra.away, extra.period) == (2, 5, 5)
    assert BASKETBALL_RULES.elapsed(extra) == 2880
    with pytest.raises(Illegal, match="5 seconds do not fit|301 seconds do not fit"):
        reduce(BASKETBALL_RULES, game([*level, [("away", 3, 301)]]))
    # Football may end level, and remembers down, distance and who has the ball.
    tied = reduce(FOOTBALL_RULES, game(level, event=BOWL))
    assert tied.phase == "final" and tied.home == tied.away == 2
    snap = Action(
        event=BOWL,
        sequence=15,
        kind="play",
        period=1,
        clock=880,
        side="away",
        detail={"possession": "away", "down": 3, "distance": 7, "yardline": 42, "type": "pass"},
        groups={"drive": 1},
    )
    held = reduce(FOOTBALL_RULES, [*game(level, event=BOWL)[:1], snap])
    assert held.possession == "away" and held.extras == {"down": 3, "distance": 7, "yardline": 42}
    with pytest.raises(Illegal, match="possession is home or away"):
        reduce(FOOTBALL_RULES, [game(level, event=BOWL)[0], edit(snap, detail={"possession": "x"})])


def test_actions_are_validated_when_built():
    good = dict(event=GAME, sequence=1, kind="score", period=1, side="home", points=2)
    Action(**good)
    for change, reason in (
        (dict(kind="goal"), "unknown kind or origin"),
        (dict(origin="guessed"), "unknown kind or origin"),
        (dict(side="left"), "side is home, away or None"),
        (dict(points=0), "a score names a side and its points"),
        (dict(kind="play"), "nothing else has points"),
        (dict(side=None), "a score names a side"),
        (dict(sequence=-1), "sequence must be a nonnegative integer"),
        (dict(period=1.0), "period must be a nonnegative integer"),
        (dict(clock=-1), "clock is seconds left"),
        (dict(event="g1"), "an action belongs to an EventKey"),
    ):
        with pytest.raises(ValueError, match=reason):
            Action(**{**good, **change})
    with pytest.raises(ValueError, match="more than one event"):
        current([Action(**good), Action(**{**good, "event": BOWL})])
    with pytest.raises(ValueError, match="two versions of revision 1"):
        current([Action(**good), Action(**{**good, "points": 3})])
    assert current([Action(**good), Action(**good)]) == [Action(**good)]
    with pytest.raises(ValueError, match="cannot be bounded"):
        current([Action(**good)], T)


def test_a_correction_changes_state_only_from_when_it_arrived():
    actions = game()
    three = actions[2]
    assert (three.side, three.points) == ("away", 3)
    late = actions[-1].available_at + timedelta(hours=1)
    fixed = edit(three, points=2, revision=2, available_at=late)
    gone = edit(actions[1], revision=2, available_at=late + STEP, withdrawn=True)
    everything = [*actions, fixed, gone]
    at_the_time = reduce(BASKETBALL_RULES, everything, cutoff=late - SECOND)
    assert (at_the_time.home, at_the_time.away) == (11, 10)
    assert at_the_time == reduce(BASKETBALL_RULES, actions)
    once = reduce(BASKETBALL_RULES, everything, cutoff=late)
    assert (once.home, once.away, once.phase) == (11, 9, "final")
    # After the second correction the game is level, and it could not have ended there.
    with pytest.raises(Illegal, match="cannot end level"):
        reduce(BASKETBALL_RULES, everything)
    final = reduce(BASKETBALL_RULES, everything, strict=False)
    assert (final.home, final.away, final.periods[0]) == (9, 9, (1, 2))
    assert (final.skipped, final.phase) == (1, "break")
    # A lower revision that turns up afterwards is ignored.
    stale = edit(three, points=1, revision=1, available_at=late + 5 * STEP)
    assert current([fixed, stale])[0].points == 2
    # Half the game had been seen at halftime, whatever arrived later.
    half = actions[8].available_at
    seen = reduce(BASKETBALL_RULES, everything, cutoff=half)
    assert (seen.phase, seen.period, seen.home, seen.away) == ("break", 2, 6, 5)


def test_the_scoreboard_at_a_moment_waits_for_the_feed_to_show_it():
    actions = game()
    half = scoreboard(BASKETBALL_RULES, actions, "halftime")
    assert (half.state.home, half.state.away, half.state.elapsed) == (6, 5, 1440.0)
    assert half.at == actions[8].available_at and actions[8].kind == "period_end"
    assert scoreboard(BASKETBALL_RULES, actions, "halftime", cutoff=half.at - SECOND) is None
    assert scoreboard(BASKETBALL_RULES, actions, "halftime", cutoff=half.at) == half
    # Two minutes from the end the first score at 1:59 is not yet on the board.
    late = scoreboard(BASKETBALL_RULES, actions, "4Q 02:00")
    assert (late.state.home, late.state.away) == (8, 7)
    proof = next(a for a in actions if a.period == 4 and a.clock == 119)
    assert late.at == proof.available_at
    assert scoreboard(BASKETBALL_RULES, actions, "4Q 02:00", cutoff=late.at - SECOND) is None
    # A score exactly on the moment counts.
    exact = scoreboard(BASKETBALL_RULES, actions, "4Q 01:59")
    assert (exact.state.home, exact.state.away) == (8, 10)
    assert scoreboard(BASKETBALL_RULES, actions, "end 4Q").state.lead == 1
    assert remainder(BASKETBALL_RULES, actions, "halftime") == (1, 5, 5)
    assert remainder(BASKETBALL_RULES, actions, "4Q 02:00") == (1, 3, 3)
    assert remainder(BASKETBALL_RULES, actions[:-3], "halftime") is None
    with pytest.raises(ValueError, match="starts with the first period"):
        scoreboard(BASKETBALL_RULES, actions, "pregame")
    # Without clocks a moment inside a period cannot be placed.
    blind = [a if a.kind != "score" else edit(a, clock=None) for a in actions]
    blind = [a if a.kind != "period_start" else edit(a, clock=None) for a in blind]
    assert scoreboard(BASKETBALL_RULES, blind, "halftime").state.lead == 1
    silent = [edit(a, clock=None) for a in actions if a.period == 4 or a.sequence < 150]
    assert reduce(BASKETBALL_RULES, silent).home == 11


def test_actions_round_trip_through_the_ledger_with_their_revisions(tmp_path):
    actions = game()
    late = actions[-1].available_at + timedelta(hours=1)
    fixed = edit(actions[2], points=2, revision=2, available_at=late)
    gone = edit(actions[1], revision=2, available_at=late + STEP, withdrawn=True)
    drive = edit(actions[4], groups={"drive": 3, "stint": "h2"}, detail={"type": "Jump Shot"})
    stored = [*actions[:4], drive, *actions[5:], fixed, gone]
    assert Action.of(drive.fact("feed")) == drive
    with pytest.raises(ValueError, match="needs the time the action became available"):
        edit(actions[0], available_at=None).fact("feed")
    with Ledger(tmp_path / "plays.sqlite") as db:
        db.append([a.fact("feed") for a in reversed(stored)])
        db.append([a.fact("feed") for a in stored[:5]])
        view = db.view(actions[0].fact("feed").scope)
        for cutoff in (actions[3].available_at, actions[8].available_at, late - SECOND, late):
            assert plays(view, "g1", cutoff) == current(stored, cutoff)
        end = late + timedelta(days=1)
        assert plays(view, "g1", end) == current(stored)
        assert plays(view, "other", end) == []
        final = reduce(BASKETBALL_RULES, plays(view, "g1", end), strict=False)
        assert (final.home, final.away) == (9, 9)
        assert grouped(plays(view, "g1", end), "drive") == {3: [drive]}
        assert grouped(plays(view, "g1", end), "stint") == {"h2": [drive]}


def test_a_derived_score_is_available_only_once_everything_it_rests_on_arrived():
    actions = game()
    marker = actions[8]
    assert marker.kind == "period_end" and marker.period == 2
    late = actions[-1].available_at + timedelta(hours=1)
    fixed = edit(actions[2], points=2, revision=2, available_at=late)
    gone = edit(actions[6], revision=2, available_at=late + STEP, withdrawn=True)
    everything = [*actions, fixed, gone]

    def score(moment):
        return moment.state.home, moment.state.away, moment.at

    # The feed first showed halftime at 6-5. Corrections never move that decision.
    first = decision(BASKETBALL_RULES, everything, "halftime")
    assert score(first) == (6, 5, marker.available_at)
    assert decision(BASKETBALL_RULES, everything, "halftime", until=first.at) == first
    assert decision(BASKETBALL_RULES, everything, "halftime", until=first.at - SECOND) is None
    assert decision(BASKETBALL_RULES, actions, "halftime") == first
    # The score as now described rests on both corrections, so it dates from the second.
    # The withdrawal counts even though it leaves no action behind.
    now = scoreboard(BASKETBALL_RULES, everything, "halftime")
    between = scoreboard(BASKETBALL_RULES, everything, "halftime", cutoff=late)
    assert score(now) == (6, 2, late + STEP) and score(between) == (6, 4, late)
    assert scoreboard(BASKETBALL_RULES, everything, "halftime", cutoff=late - SECOND) == first
    # Each moment is the one derived from the actions bounded at its own time.
    for moment in (first, between, now):
        assert scoreboard(BASKETBALL_RULES, everything, "halftime", cutoff=moment.at) == moment
    # A correction to a later play leaves the halftime score and its time alone.
    after = edit(actions[10], points=3, revision=2, available_at=late)
    assert scoreboard(BASKETBALL_RULES, [*actions, after], "halftime") == first
    # A play that arrives after its period's end marker was not on the board at halftime.
    slow = [
        edit(a, available_at=marker.available_at + 5 * SECOND) if a is actions[7] else a
        for a in actions
    ]
    assert score(decision(BASKETBALL_RULES, slow, "halftime")) == (3, 5, marker.available_at)
    assert score(scoreboard(BASKETBALL_RULES, slow, "halftime")) == (
        6,
        5,
        marker.available_at + 5 * SECOND,
    )
    # A feed that breaks the rules shows nothing until a later arrival repairs it.
    opener = [
        edit(a, available_at=marker.available_at + STEP) if a is actions[5] else a for a in actions
    ]
    assert decision(BASKETBALL_RULES, opener, "halftime").at == marker.available_at + STEP
    # Without times of arrival there is a score but no time, and no decision.
    blank = [edit(a, available_at=None) for a in actions]
    assert scoreboard(BASKETBALL_RULES, blank, "halftime")[1:] == (None, None)
    with pytest.raises(ValueError, match="cannot be placed in time"):
        decision(BASKETBALL_RULES, blank, "halftime")
    with pytest.raises(ValueError, match="more than one event"):
        decision(BASKETBALL_RULES, [*actions, *game(event=BOWL)], "halftime")
    with pytest.raises(ValueError, match="starts with the first period"):
        decision(BASKETBALL_RULES, actions, "pregame")


def test_what_a_game_teaches_is_dated_by_the_feed():
    actions = game()
    ended = actions[17]
    assert ended.kind == "period_end" and ended.period == 4
    marks = ["halftime", "end 3Q"]
    taught = {"halftime": (1, 5, 5), "end 3Q": (1, 3, 3)}
    assert timeline(BASKETBALL_RULES, actions, marks) == [(ended.available_at, taught)]
    assert timeline(BASKETBALL_RULES, actions[:17], marks) == []
    assert timeline(BASKETBALL_RULES, actions, marks, until=ended.available_at - SECOND) == []
    hour = ended.available_at + timedelta(hours=1)
    third = edit(actions[10], points=3, revision=2, available_at=hour)
    first = edit(actions[1], revision=2, available_at=hour + STEP, withdrawn=True)
    unseen = edit(actions[7], detail={"type": "relabelled"}, revision=2, available_at=hour + STEP)
    reopened = edit(ended, revision=2, available_at=hour + 2 * STEP, withdrawn=True)
    everything = [*actions, third, first, unseen, reopened]
    assert timeline(BASKETBALL_RULES, everything, marks) == [
        (ended.available_at, taught),
        # A third-quarter score changes what followed halftime, and the lead after three.
        (hour, {"halftime": (1, 6, 5), "end 3Q": (2, 3, 3)}),
        # Losing a first-quarter score changes both leads. A relabelled play changes nothing.
        (hour + STEP, {"halftime": (-1, 6, 5), "end 3Q": (0, 3, 3)}),
        # With the last period's end withdrawn the feed no longer shows a finished game.
        (hour + 2 * STEP, {"halftime": None, "end 3Q": None}),
    ]
    # What was dated earlier does not depend on what arrived later.
    assert timeline(BASKETBALL_RULES, everything, marks, until=hour) == [
        (ended.available_at, taught),
        (hour, {"halftime": (1, 6, 5), "end 3Q": (2, 3, 3)}),
    ]
    assert timeline(BASKETBALL_RULES, everything, marks)[1][1]["halftime"] == remainder(
        BASKETBALL_RULES, everything, "halftime", cutoff=hour
    )


def test_an_action_keeps_how_its_time_is_known(tmp_path):
    actions = game()
    source = T - timedelta(seconds=7)
    for basis in BASES:
        action = edit(actions[2], basis=basis, effective_at=source)
        fact = action.fact("feed")
        assert (fact.basis, fact.available_at, fact.effective_at) == (
            basis,
            action.available_at,
            source,
        )
        assert Action.of(fact) == action and Action.of(fact).fact("feed") == fact
    with pytest.raises(ValueError, match="basis is one of"):
        edit(actions[2], basis="guessed")
    # A derived score is only as well timed as the weakest action under it.
    assert scoreboard(BASKETBALL_RULES, actions, "halftime").basis == "recorded"
    mixed = [edit(actions[1], basis="reported"), *actions[2:], actions[0]]
    assert scoreboard(BASKETBALL_RULES, mixed, "halftime").basis == "reported"
    mixed[3] = edit(mixed[3], basis="estimated")
    assert scoreboard(BASKETBALL_RULES, mixed, "halftime").basis == "estimated"
    assert decision(BASKETBALL_RULES, mixed, "halftime").basis == "estimated"
    # An estimate after the moment in sequence does not weaken it.
    tail = [*actions[:12], edit(actions[12], basis="estimated"), *actions[13:]]
    assert scoreboard(BASKETBALL_RULES, tail, "halftime").basis == "recorded"
    assert scoreboard(BASKETBALL_RULES, tail, "end 3Q").basis == "estimated"
    # The ledger keeps estimated times out of a view that admits only recorded ones.
    late = actions[-1].available_at + timedelta(hours=1)
    guessed = [edit(a, basis="estimated", effective_at=a.available_at - SECOND) for a in actions]
    fixed = edit(guessed[2], points=2, revision=2, available_at=late)
    gone = edit(guessed[6], revision=2, available_at=late + STEP, withdrawn=True)
    stale = edit(guessed[3], points=2, revision=0, available_at=late + STEP)
    stored = [*guessed, fixed, gone]
    end = late + timedelta(days=1)
    with Ledger(tmp_path / "estimated.sqlite") as db:
        db.append([a.fact("feed") for a in [*stored, stale]])
        db.append([edit(actions[2], sequence=35, points=1).fact("other")])
        scope = guessed[0].fact("feed").scope
        assert plays(db.view(scope), "g1", end, source="feed") == []
        view = db.view(scope, mode="historical")
        assert plays(view, "g1", end, source="feed") == current(stored)
        assert {a.basis for a in plays(view, "g1", end, source="feed")} == {"estimated"}
        assert len(plays(view, "g1", end)) == len(current(stored)) + 1
        # Every version comes back in order of arrival, so the feed can be followed in time.
        history = versions(view, "g1", end, source="feed")
        assert sorted(history, key=lambda a: (a.available_at, a.sequence)) == history
        assert len(history) == len(stored) and guessed[2] in history
        # A withdrawal is stored without content: only its identity and time remain.
        assert [(a.sequence, a.revision, a.available_at) for a in history if a.withdrawn] == [
            (gone.sequence, 2, gone.available_at)
        ]
        assert stale not in history
        assert versions(view, "g1", late - SECOND, source="feed") == guessed
        assert versions(view, "other", end) == []
        for mark in ("halftime", "end 3Q"):
            assert decision(BASKETBALL_RULES, history, mark) == decision(
                BASKETBALL_RULES, stored, mark
            )
        assert timeline(BASKETBALL_RULES, history, ["halftime"]) == timeline(
            BASKETBALL_RULES, stored, ["halftime"]
        )


@st.composite
def histories(draw, event=GAME, start=T):
    """A legal game, then corrections, withdrawals, late arrivals, repeats and shuffling."""
    periods = []
    for _ in range(4):
        clocks = sorted(draw(st.lists(st.integers(1, 719), max_size=4, unique=True)), reverse=True)
        periods.append(
            [(draw(st.sampled_from(["home", "away"])), draw(st.integers(1, 3)), c) for c in clocks]
        )
    lead = sum(p if side == "home" else -p for scores in periods for side, p, _ in scores)
    if lead == 0:
        periods.append([("home", 2, 100)])
    actions = game(periods, event=event, start=start)
    end = actions[-1].available_at
    extra = []
    for action in actions:
        if action.kind != "score":
            continue
        change = draw(st.sampled_from(["keep", "keep", "fix", "void", "late"]))
        after = end + draw(st.integers(1, 40)) * STEP
        if change == "fix":
            extra.append(
                edit(action, points=draw(st.integers(1, 3)), revision=2, available_at=after)
            )
        elif change == "void":
            extra.append(edit(action, revision=2, available_at=after, withdrawn=True))
        elif change == "late":
            actions[actions.index(action)] = edit(action, available_at=after)
    everything = [*actions, *extra]
    everything += draw(st.lists(st.sampled_from(everything), max_size=3))
    return list(draw(st.permutations(everything)))


@settings(max_examples=120, deadline=None)
@given(st.data())
def test_later_actions_never_change_state_derived_at_an_earlier_time(data):
    everything = data.draw(histories())
    times = sorted({a.available_at for a in everything})
    cutoff = data.draw(st.sampled_from(times)) + data.draw(st.sampled_from([-1, 0, 1])) * SECOND
    early = [a for a in everything if a.available_at <= cutoff]
    bounded = reduce(BASKETBALL_RULES, everything, cutoff=cutoff, strict=False)
    assert bounded == reduce(BASKETBALL_RULES, early, strict=False)
    assert bounded == reduce(
        BASKETBALL_RULES, sorted(early, key=lambda a: a.sequence), strict=False
    )
    accepted = current(everything, cutoff)
    assert [a.sequence for a in accepted] == sorted({a.sequence for a in accepted})
    if not bounded.skipped:
        scored = defaultdict(int)
        for action in accepted:
            scored[action.side] += action.points
        assert (bounded.home, bounded.away) == (scored["home"], scored["away"])
        assert tuple(map(sum, zip(*bounded.periods, strict=True))) in (
            (),
            (bounded.home, bounded.away),
        )
    for moment in ("halftime", "end 3Q", "4Q 02:00"):
        try:
            seen = scoreboard(BASKETBALL_RULES, everything, moment, cutoff=cutoff)
            again = scoreboard(BASKETBALL_RULES, early, moment)
        except Illegal:
            continue
        assert seen == again


def shown(everything, moment, cutoff):
    """The scoreboard at a cutoff, or None while the feed breaks the rules."""
    try:
        return scoreboard(BASKETBALL_RULES, everything, moment, cutoff=cutoff)
    except Illegal:
        return None


def taught(everything, moment, cutoff):
    try:
        return remainder(BASKETBALL_RULES, everything, moment, cutoff=cutoff)
    except Illegal:
        return None


@settings(max_examples=100, deadline=None)
@given(st.data())
def test_a_moment_holds_at_its_own_time_and_a_decision_never_moves(data):
    everything = data.draw(histories())
    times = sorted({a.available_at for a in everything})
    cutoff = data.draw(st.sampled_from(times)) + data.draw(st.sampled_from([-1, 0, 1])) * SECOND
    early = [a for a in everything if a.available_at <= cutoff]
    for moment in ("halftime", "end 3Q", "4Q 02:00", "end 4Q"):
        seen = shown(everything, moment, cutoff)
        if seen is not None:
            assert seen.at <= cutoff
            assert scoreboard(BASKETBALL_RULES, everything, moment, cutoff=seen.at) == seen
        # The decision is the first arrival at which the feed showed the moment.
        expected = next(
            (m for t in times if t <= cutoff and (m := shown(everything, moment, t))), None
        )
        first = decision(BASKETBALL_RULES, everything, moment, until=cutoff)
        assert first == expected == decision(BASKETBALL_RULES, early, moment)
        if first is not None:
            assert first == decision(BASKETBALL_RULES, everything, moment)
    marks = ["halftime", "end 3Q"]
    entries = timeline(BASKETBALL_RULES, everything, marks, until=cutoff)
    whole = timeline(BASKETBALL_RULES, everything, marks)
    assert (
        entries == [e for e in whole if e[0] <= cutoff] == timeline(BASKETBALL_RULES, early, marks)
    )
    # At every arrival the entry in force is what the actions then taught.
    for t in times:
        in_force = next((e[1] for e in reversed(whole) if e[0] <= t), dict.fromkeys(marks))
        assert in_force == {m: taught(everything, m, t) for m in marks}


def wide():
    return Finish(40, 12, reflect=False)


@settings(max_examples=60, deadline=None)
@given(st.data())
def test_learning_a_game_never_changes_what_a_table_held_before_a_correction(data):
    everything = data.draw(histories())
    times = sorted({a.available_at for a in everything})
    cutoff = data.draw(st.sampled_from(times)) + data.draw(st.sampled_from([-1, 0, 1])) * SECOND
    early = [a for a in everything if a.available_at <= cutoff]
    marks = ("halftime", "end 3Q")
    full, part, twice = (FinishLive(BASKETBALL, {m: wide() for m in marks}) for _ in range(3))
    full.learn_game(BASKETBALL_RULES, everything)
    if early:
        part.learn_game(BASKETBALL_RULES, early)
        twice.learn_game(BASKETBALL_RULES, early)
    twice.learn_game(BASKETBALL_RULES, data.draw(st.permutations(everything)))
    twice.learn_game(BASKETBALL_RULES, everything)

    def held(live, mark, at):
        return live._tables[BASKETBALL.checkpoint(mark)].at(at)[0]._counts

    for mark in marks:
        expected = wide()
        rows = taught(everything, mark, cutoff)
        if rows is not None:
            expected.update(*([x] for x in rows))
        for live in (full, part, twice):
            assert (held(live, mark, cutoff) == expected._counts).all()
        # Learning in stages ends where learning at once does.
        assert (held(twice, mark, None) == held(full, mark, None)).all()
        assert full.ready(BASKETBALL.checkpoint(mark), cutoff) == (rows is not None)


def summary(plays, *, final=(5, 3)):
    """An ESPN-shaped game summary around a list of plays."""
    return {
        "header": {
            "competitions": [
                {
                    "competitors": [
                        {"homeAway": "home", "team": {"id": "18"}, "score": str(final[0])},
                        {"homeAway": "away", "team": {"id": "5"}, "score": str(final[1])},
                    ]
                }
            ]
        },
        "plays": plays,
    }


def espn(number, kind, period, clock, second, *, team=None, value=0, shot=False, running=(0, 0)):
    play = {
        "id": f"4018{number}",
        "sequenceNumber": str(number),
        "type": {"text": kind},
        "period": {"number": period},
        "clock": {"displayValue": clock},
        "scoringPlay": bool(value),
        "scoreValue": value,
        "shootingPlay": shot,
        "homeScore": running[0],
        "awayScore": running[1],
        "wallclock": (T + second * SECOND).isoformat().replace("+00:00", "Z"),
        "participants": [{"athlete": {"id": "77"}}] if shot else [],
    }
    if team:
        play["team"] = {"id": team}
    return play


def test_an_espn_play_list_becomes_a_legal_game_despite_its_quirks():
    rows = [
        espn(4, "Jumpball", 1, "12:00", 0, team="18"),
        # Play numbers are not in order, and the running score is wrong from here on.
        espn(9, "Jump Shot", 1, "11:40", 20, team="18", value=2, shot=True, running=(3, 0)),
        espn(7, "Jump Shot", 1, "11:10", 50, team="5", shot=True, running=(3, 0)),
        espn(12, "Bad Pass\nTurnover", 1, "10:00", 120, team="5", running=(3, 0)),
        espn(13, "Shooting Foul", 1, "9:00", 180, team="18", running=(3, 0)),
        espn(
            14, "Free Throw - 1 of 1", 1, "9:00", 190, team="5", value=1, shot=True, running=(3, 1)
        ),
        espn(15, "Full Timeout", 1, "8:00", 240, team="5", running=(3, 1)),
        espn(16, "Substitution", 1, "8:00", 250, team="5", running=(3, 1)),
        espn(20, "End Period", 1, "0.3", 730, running=(3, 1)),
        # Listed after the period's end marker, though it happened before it.
        espn(21, "Heave Jump Shot", 1, "0.0", 725, team="5", value=2, shot=True, running=(3, 3)),
        espn(30, "Jump Shot", 2, "6:00", 1200, team="18", value=3, shot=True, running=(6, 3)),
        *[espn(40 + n, "End Period", n, "0.0", 1300 + n) for n in (2, 3, 4)],
        espn(50, "End Game", 4, "0.0", 1400, running=(5, 3)),
        espn(51, "End Game", 4, "0.0", 1401, running=(5, 3)),
    ]
    actions = espn_basketball(summary(rows), GAME)
    state = reduce(BASKETBALL_RULES, actions)
    assert (state.home, state.away, state.phase) == (5, 3, "final")
    assert state.periods == ((2, 3), (3, 0), (0, 0), (0, 0))
    kinds = [a.kind for a in actions]
    assert kinds.count("end") == 1 and kinds.count("period_start") == 4
    assert {a.origin for a in actions if a.kind == "period_start"} == {"inferred"}
    assert [a.kind for a in actions[:9]] == [
        "period_start",
        "play",
        "score",
        "attempt",
        "turnover",
        "foul",
        "score",
        "stoppage",
        "substitution",
    ]
    heave = next(a for a in actions if a.detail.get("type") == "Heave Jump Shot")
    marker = next(a for a in actions if a.kind == "period_end")
    assert heave.sequence < marker.sequence and heave.available_at < marker.available_at
    assert heave.actors == ("77",) and heave.clock == 0.0 and marker.clock == 0.3
    assert next(a for a in actions if a.points == 1).detail["free_throw"] is True
    assert actions[2].clock == 700 and actions[2].available_at == T + 20 * SECOND
    # A reading bounded before a play arrived does not include it.
    assert reduce(BASKETBALL_RULES, actions, cutoff=T + 200 * SECOND).away == 1
    # ESPN's own times are estimates of arrival, and are kept apart from it.
    assert {a.basis for a in actions} == {"estimated"}
    assert heave.effective_at == heave.available_at == T + 725 * SECOND
    assert actions[0].origin == "inferred" and actions[0].effective_at == T
    released = espn_basketball(summary(rows), GAME, available=T, basis="recorded")
    assert {a.available_at for a in released} == {T} and {a.basis for a in released} == {"recorded"}
    assert {a.effective_at for a in released} == {a.effective_at for a in actions}
    with pytest.raises(ValueError, match="more than 30 plays after a period's end marker"):
        crowd = [
            espn(60 + n, "Jump Shot", 1, "0.0", 800 + n, team="5", shot=True) for n in range(31)
        ]
        espn_basketball(summary([*rows[:9], *crowd]), GAME)


def row(number, quarter, left, kind=None, text="", offense="AAA", **flags):
    base = dict.fromkeys(NFLVERSE)
    base.update(
        play_id=float(number),
        qtr=float(quarter),
        quarter_seconds_remaining=float(left),
        play_type=kind,
        desc=text,
        posteam=offense if kind else None,
        defteam=None if not kind else "BBB" if offense == "AAA" else "AAA",
        quarter_end=0.0,
        touchdown=0.0,
        safety=0.0,
        drive=1.0 if kind else None,
    )
    base.update(flags)
    return base


def test_nflverse_rows_become_a_legal_game_with_every_kind_of_score():
    rows = [
        row(1, 1, 900, text="GAME"),
        row(40, 1, 880, "pass", down=1.0, ydstogo=10.0, yardline_100=75.0),
        row(60, 1, 700, "pass", touchdown=1.0, td_team="AAA"),
        row(75, 1, 700, "extra_point", extra_point_result="good"),
        row(90, 1, 500, "field_goal", offense="BBB", field_goal_result="made", drive=2.0),
        # A punt downed in the receiver's own end zone scores for the kicking team.
        row(120, 1, 300, "punt", offense="BBB", safety=1.0, return_team="AAA", drive=3.0),
        row(130, 1, 0, text="END QUARTER 1", quarter_end=1.0),
        row(140, 2, 800, "run", safety=1.0, drive=4.0),
        row(150, 2, 600, "run", touchdown=1.0, td_team="BBB", drive=4.0),
        row(160, 2, 600, "pass", offense="BBB", two_point_conv_result="success", drive=4.0),
        row(170, 2, 400, "extra_point", extra_point_result="failed"),
        row(180, 2, 300, "no_play", penalty=1.0),
        row(190, 2, 200, "pass", two_point_conv_result="failure", defensive_two_point_conv=1.0),
        row(195, 2, 100, "field_goal", field_goal_result="missed"),
        row(200, 2, 0, text="END QUARTER 2", quarter_end=1.0),
        row(210, 3, 500, "run", timeout=1.0),
        row(230, 4, 30, "qb_kneel"),
        row(240, 4, 0, text="END GAME"),
        row(250, 4, 0, "no_play", text="BLANK PLAY"),
    ]
    actions = nflverse(rows, BOWL, home="AAA", away="BBB", available=T)
    assert {(a.basis, a.effective_at, a.available_at) for a in actions} == {("estimated", None, T)}
    state = reduce(FOOTBALL_RULES, actions)
    assert (state.home, state.away, state.phase, state.period) == (7, 17, "final", 4)
    assert state.periods == ((7, 5), (0, 12), (0, 0), (0, 0))
    scores = [(a.side, a.points) for a in actions if a.kind == "score"]
    assert scores == [
        ("home", 6),
        ("home", 1),
        ("away", 3),
        ("away", 2),
        ("away", 2),
        ("away", 6),
        ("away", 2),
        ("away", 2),
    ]
    by_kind = defaultdict(int)
    for action in actions:
        by_kind[action.kind, action.origin] += 1
    assert by_kind["period_start", "inferred"] == 4 and by_kind["period_end", "observed"] == 2
    # The third quarter and the game end without a marker of their own.
    assert by_kind["period_end", "inferred"] == 2 and by_kind["end", "observed"] == 1
    assert by_kind["attempt", "observed"] == 2 and by_kind["foul", "observed"] == 1
    blank = next(a for a in actions if a.detail.get("id") == 250)
    assert blank.sequence < next(a.sequence for a in actions if a.kind == "end")
    first = actions[2]
    assert first.detail == {
        "type": "pass",
        "id": 40,
        "possession": "home",
        "down": 1,
        "distance": 10,
        "yardline": 75,
    }
    assert set(grouped(actions, "drive")) == {1, 2, 3, 4}
    assert len(grouped(actions, "drive")[4]) == 3
    half = scoreboard(FOOTBALL_RULES, actions, "halftime")
    assert (half.state.home, half.state.away, half.at) == (7, 17, T)
    assert remainder(FOOTBALL_RULES, actions, "halftime") == (-10, 0, 0)


def table():
    return Finish(12, 6, reflect=False)


def test_a_corrected_game_replaces_what_an_in_play_table_learned():
    one, two = (
        EventKey("basketball", "nba", "2027", "a"),
        EventKey("basketball", "nba", "2027", "b"),
    )
    hours = [T + timedelta(hours=n) for n in range(8)]

    def learned(*calls):
        live = FinishLive(BASKETBALL, {"halftime": table()})
        for call in calls:
            call(live)
        return live

    def counts(live, at):
        return live._tables[BASKETBALL.checkpoint("halftime")].at(at)[0]._counts

    first = lambda live: live.learn("halftime", 2, 5, 3, released=hours[1], event=one)  # noqa: E731
    second = lambda live: live.learn("halftime", -1, 4, 4, released=hours[2], event=two)  # noqa: E731
    fixed = lambda live: live.learn("halftime", 2, 6, 3, released=hours[4], event=one, revision=2)  # noqa: E731
    gone = lambda live: live.retract("halftime", two, released=hours[5], revision=2)  # noqa: E731
    loose = lambda live: live.learn("halftime", [0, 1], [2, 2], [1, 1], released=hours[3])  # noqa: E731
    live = learned(first, second, loose, fixed, gone)

    def reference(*rows):
        expected = table()
        for lead, added_home, added_away in rows:
            expected.update([lead], [added_home], [added_away])
        return expected._counts

    assert (counts(live, hours[1]) == reference((2, 5, 3))).all()
    assert (counts(live, hours[3]) == reference((2, 5, 3), (-1, 4, 4), (0, 2, 1), (1, 2, 1))).all()
    # From its release the correction stands in for the first version.
    assert (counts(live, hours[4]) == reference((2, 6, 3), (-1, 4, 4), (0, 2, 1), (1, 2, 1))).all()
    assert (counts(live, hours[6]) == reference((2, 6, 3), (0, 2, 1), (1, 2, 1))).all()
    # Earlier times still read as they did. Order of learning makes no difference.
    assert (counts(live, hours[2]) == reference((2, 5, 3), (-1, 4, 4))).all()
    other = learned(gone, fixed, loose, second, first, first)
    for at in hours:
        assert (counts(other, at) == counts(live, at)).all()
    assert not live.ready(BASKETBALL.checkpoint("halftime"), hours[0])
    only = learned(second, gone)
    assert only.ready(BASKETBALL.checkpoint("halftime"), hours[3])
    assert not only.ready(BASKETBALL.checkpoint("halftime"), hours[5])
    with pytest.raises(ValueError, match="already has a different revision 1"):
        live.learn("halftime", 2, 9, 9, released=hours[6], event=one)
    with pytest.raises(ValueError, match="a game learned with its event is one game"):
        live.learn("halftime", [0, 1], [2, 2], [1, 1], released=hours[6], event=one, revision=3)
    with pytest.raises(ValueError, match="revision must be a positive integer"):
        live.learn("halftime", 2, 5, 3, released=hours[6], event=one, revision=0)
    # A lower revision that arrives after a higher one changes nothing.
    stale = learned(
        fixed, lambda live: live.learn("halftime", 2, 5, 3, released=hours[6], event=one)
    )
    assert (counts(stale, hours[7]) == reference((2, 6, 3))).all()


def test_an_in_play_model_learns_and_forecasts_from_derived_state():
    engine = Engine()
    live = FinishLive(BASKETBALL, {"halftime": table(), "end 3Q": table()})
    by_hand = FinishLive(BASKETBALL, {"halftime": table(), "end 3Q": table()})
    engine.register("nba", BASKETBALL, [live])
    earlier = game(event=EventKey("basketball", "nba", "2027", "g0"), start=T - timedelta(days=2))
    assert live.learn_game(BASKETBALL_RULES, earlier) == ["halftime", "end 3Q"]
    released = earlier[-2].available_at
    by_hand.learn("halftime", 1, 5, 5, released=released)
    by_hand.learn("end 3Q", 1, 3, 3, released=released)
    tonight = game()
    moment = scoreboard(BASKETBALL_RULES, tonight, "halftime")
    future = engine.event("nba", GAME).forecast("halftime", state=moment.state, at=moment.at)
    assert future.provenance.references["released_games"] == 1
    assert future.provenance.as_of == moment.at and future.provenance.inputs["home"] == 6
    other = Engine()
    other.register("nba", BASKETBALL, [by_hand])
    same = other.event("nba", GAME).forecast("halftime", state=moment.state, at=moment.at)
    assert same.forecast_id == future.forecast_id
    assert future.probability(total >= 21) == same.probability(total >= 21) > 0.5
    # A correction to the earlier game reaches forecasts made after it arrives, and no others.
    # Nobody says when: the time comes from the corrected action itself.
    when = moment.at + timedelta(hours=1)
    amended = [*earlier, edit(earlier[10], points=3, revision=2, available_at=when)]
    assert live.learn_game(BASKETBALL_RULES, amended) == ["halftime", "end 3Q"]
    game_ = engine.event("nba", GAME)
    again = game_.forecast("halftime", state=moment.state, at=moment.at)
    assert again.forecast_id == future.forecast_id
    assert again.expected(home.score) == future.expected(home.score)
    assert game_.forecast("halftime", state=moment.state, at=when - SECOND).probability(
        total >= 21
    ) == future.probability(total >= 21)
    after = game_.forecast("halftime", state=moment.state, at=when)
    assert after.forecast_id != future.forecast_id
    assert after.provenance.references["released_games"] == 1
    assert after.provenance.references["released_through"] == stamp(when)
    assert after.expected(home.score) > future.expected(home.score)
    assert after.expected(away.score) == pytest.approx(future.expected(away.score))
    # Learning the same actions again, or the earlier ones, changes nothing.
    assert live.learn_game(BASKETBALL_RULES, amended) == ["halftime", "end 3Q"]
    assert live.learn_game(BASKETBALL_RULES, earlier) == ["halftime", "end 3Q"]
    assert game_.forecast("halftime", state=moment.state, at=when).forecast_id == after.forecast_id
    # A withdrawal is a correction too, dated by its own arrival.
    later = when + timedelta(hours=1)
    voided = [*amended, edit(earlier[11], revision=2, available_at=later, withdrawn=True)]
    live.learn_game(BASKETBALL_RULES, voided)
    assert game_.forecast("halftime", state=moment.state, at=when).forecast_id == after.forecast_id
    last = game_.forecast("halftime", state=moment.state, at=later)
    assert last.expected(away.score) < after.expected(away.score)
    # Once the feed no longer shows the game finishing, the table lets go of it.
    reopened = [*voided, edit(earlier[17], revision=2, available_at=later + STEP, withdrawn=True)]
    assert live.learn_game(BASKETBALL_RULES, reopened) == []
    assert game_.forecast("halftime", state=moment.state, at=later).forecast_id == last.forecast_id
    with pytest.raises(Unsupported, match="had no released games"):
        game_.forecast("halftime", state=moment.state, at=later + STEP)
    with pytest.raises(Unsupported, match="had no released games"):
        game_.forecast("halftime", state=moment.state, at=released - SECOND)
    with pytest.raises(ValueError, match="learns basketball, not american-football"):
        live.learn_game(FOOTBALL_RULES, game(event=BOWL))
    with pytest.raises(ValueError, match="no actions to learn from"):
        live.learn_game(BASKETBALL_RULES, [])
    with pytest.raises(ValueError, match="revisions are numbered from the actions"):
        live.learn_game(BASKETBALL_RULES, earlier, revision=2)


def test_a_game_without_times_is_learned_when_the_caller_says_and_no_earlier():
    live = FinishLive(BASKETBALL, {"halftime": table(), "end 3Q": table()})
    earlier = game(event=EventKey("basketball", "nba", "2027", "g0"), start=T - timedelta(days=2))
    untimed = [edit(a, available_at=None) for a in earlier]
    with pytest.raises(ValueError, match="do not say when they arrived"):
        live.learn_game(BASKETBALL_RULES, untimed)
    assert live.learn_game(BASKETBALL_RULES, untimed, released=T) == ["halftime", "end 3Q"]
    assert live.ready(BASKETBALL.checkpoint("halftime"), T)
    assert not live.ready(BASKETBALL.checkpoint("halftime"), T - SECOND)
    assert live.learn_game(BASKETBALL_RULES, untimed[:8], released=T) == []
    # With times, a release before the last action it rests on arrived is refused.
    other = FinishLive(BASKETBALL, {"halftime": table()})
    when = earlier[-1].available_at + timedelta(hours=1)
    amended = [*earlier, edit(earlier[10], points=3, revision=2, available_at=when)]
    with pytest.raises(ValueError, match="is before the actions it rests on had all arrived"):
        other.learn_game(BASKETBALL_RULES, amended, released=when - SECOND)
    with pytest.raises(ValueError, match="is before the actions it rests on had all arrived"):
        other.learn_game(BASKETBALL_RULES, earlier, released=earlier[17].available_at - SECOND)
    assert not other.ready(BASKETBALL.checkpoint("halftime"), when + STEP)
    assert other.learn_game(BASKETBALL_RULES, earlier, released=earlier[17].available_at) == [
        "halftime"
    ]
    assert other.learn_game(BASKETBALL_RULES, amended, released=when, revision=2) == ["halftime"]
    counts = other._tables[BASKETBALL.checkpoint("halftime")]
    assert counts.at(when - SECOND)[0]._counts[6 + 1, 5, 5] == 1
    assert counts.at(when)[0]._counts[6 + 1, 6, 5] == 1


# Real archives. Every game is rebuilt with STATSEYE_FULL_ARCHIVE=1, a sample otherwise.

EVERY = os.environ.get("STATSEYE_FULL_ARCHIVE") == "1"
# The play list of these games disagrees with the official score, or stops early.
GAPS = {"0022500029", "0022500232", "0022500247", "0022500614", "0022600272"}


@pytest.mark.skipif(
    not (ROOT / ".data" / "realtime" / "plays").is_dir(), reason="local NBA play archive"
)
def test_archived_nba_games_rebuild_to_their_official_scores():
    from research.intermission.archive import summaries

    here = Path.cwd()
    os.chdir(ROOT)
    try:
        derived, stored = (FinishLive(BASKETBALL, {"halftime": Finish(110, 30)}) for _ in range(2))
        rebuilt = overtime = late = games_late = moved = 0
        last = None
        for prefix, season in (("previous_", "2026"), ("", "2027")):
            for n, (event, _, body) in enumerate(summaries(prefix)):
                if (n % 12 and not EVERY) or event in GAPS:
                    continue
                teams = body["header"]["competitions"][0]["competitors"]
                lines = {
                    t["homeAway"]: [int(float(v["displayValue"])) for v in t["linescores"]]
                    for t in teams
                }
                official = {t["homeAway"]: int(t["score"]) for t in teams}
                actions = espn_basketball(body, EventKey("basketball", "nba", season, event))
                state = reduce(BASKETBALL_RULES, actions)
                assert (state.home, state.away) == (official["home"], official["away"]), event
                assert state.periods == tuple(zip(lines["home"], lines["away"], strict=True)), event
                assert state.phase == "final", event
                half = scoreboard(BASKETBALL_RULES, actions, "halftime")
                lead = sum(lines["home"][:2]) - sum(lines["away"][:2])
                assert half.state.lead == lead and half.at is not None, event
                # The source's play times are estimates of arrival, and not always in order.
                # The halftime score holds at its own time, and so does the score the feed
                # first showed, which a play stamped after the buzzer can leave short.
                assert half.basis == "estimated", event
                assert scoreboard(BASKETBALL_RULES, actions, "halftime", cutoff=half.at) == half
                first = decision(BASKETBALL_RULES, actions, "halftime")
                assert first.at <= half.at, event
                assert scoreboard(BASKETBALL_RULES, actions, "halftime", cutoff=first.at) == first
                moved += first.state != half.state
                ends = {a.period: a.available_at for a in actions if a.kind == "period_end"}
                slow = sum(a.kind == "score" and a.available_at > ends[a.period] for a in actions)
                late += slow
                games_late += bool(slow)
                # The same table from derived state and from the official line score.
                released = scoreboard(BASKETBALL_RULES, actions, "end 4Q").at
                assert derived.learn_game(BASKETBALL_RULES, actions) == ["halftime"]
                stored.learn(
                    "halftime",
                    lead,
                    sum(lines["home"][2:4]),
                    sum(lines["away"][2:4]),
                    released=released,
                )
                rebuilt += 1
                overtime += state.period > 4
                last = (EventKey("basketball", "nba", season, event), half)
        assert rebuilt >= (1579 if EVERY else 125) and overtime
        if EVERY:
            # 82 scores in nine games are stamped after their own period's end marker. In
            # four games that left the halftime score the feed first showed short.
            assert (late, games_late, moved) == (82, 9, 4)
        event, half = last
        engines = []
        for adapter in (derived, stored):
            engines.append(Engine())
            engines[-1].register("nba", BASKETBALL, [adapter])
        ids = {
            e.event("nba", event).forecast("halftime", state=half.state, at=half.at).forecast_id
            for e in engines
        }
        assert len(ids) == 1
    finally:
        os.chdir(here)


@pytest.mark.skipif(not (ROOT / ".data" / "field" / "2025.parquet").exists(), reason="NFL plays")
def test_archived_nfl_games_rebuild_every_running_score():
    import duckdb

    from research.field import data

    here = Path.cwd()
    os.chdir(ROOT)
    try:
        games = data.schedule()
        columns = ", ".join(f'"{name}"' for name in NFLVERSE)
        query = (
            "select game_id, home_team, away_team, total_home_score, total_away_score, "
            f"{columns} from read_parquet(?, file_row_number=true) order by file_row_number"
        )
        rebuilt = rows_checked = ties = 0
        with duckdb.connect(config={"threads": 1}) as db:
            for year in data.YEARS if EVERY else (2016, 2025):
                found = db.execute(query, [str(data.source(year))])
                names = [d[0] for d in found.description]
                by_game = defaultdict(list)
                for values in found.fetchall():
                    by_game[values[0]].append(dict(zip(names, values, strict=True)))
                for key, rows in by_game.items():
                    if key not in games:
                        continue
                    actions = nflverse(
                        rows,
                        EventKey("american-football", "nfl", str(year), key),
                        home=rows[0]["home_team"],
                        away=rows[0]["away_team"],
                    )
                    seen = list(trace(FOOTBALL_RULES, actions))
                    # After a row's last action the derived score is the row's running total.
                    for (action, state), following in zip(seen, [*seen[1:], None], strict=True):
                        if action.sequence % 100 < 50:
                            continue
                        index = action.sequence // 100
                        if following and following[0].sequence // 100 == index:
                            continue
                        expected = (
                            rows[index]["total_home_score"],
                            rows[index]["total_away_score"],
                        )
                        assert (state.home, state.away) == expected, (key, action.sequence)
                        rows_checked += 1
                    final = seen[-1][1]
                    assert (final.home, final.away) == (games[key]["h"], games[key]["a"]), key
                    assert final.phase == "final", key
                    half = scoreboard(FOOTBALL_RULES, actions, "halftime").state
                    stored = [r for r in rows if r["qtr"] <= 2][-1]
                    assert (half.home, half.away) == (
                        stored["total_home_score"],
                        stored["total_away_score"],
                    ), key
                    rebuilt += 1
                    ties += final.home == final.away
        assert rebuilt >= (4557 if EVERY else 530) and rows_checked > 150 * rebuilt
        assert ties >= (14 if EVERY else 1)
    finally:
        os.chdir(here)
