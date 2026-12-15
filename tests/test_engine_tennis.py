"""Tennis through the shared grammar: points into games, sets and a match, with no clock."""

import random
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

pytest.importorskip("numpy")
import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from statseye import Ledger
from statseye.engine import (
    RESULT,
    TENNIS,
    TENNIS_FIVE,
    Engine,
    EventKey,
    FinishLive,
    Unsupported,
    away,
    home,
    total,
)
from statseye.engine.analytics import summarize
from statseye.engine.conformance import moments_hold, reading, temporal_invariance
from statseye.engine.grammar import (
    Action,
    Illegal,
    SportRules,
    current,
    decision,
    reduce,
    remainder,
    scoreboard,
    timeline,
    trace,
)
from statseye.engine.intake import Intake
from statseye.engine.past import (
    Query,
    came_back,
    comeback,
    completed,
    ending,
    final_margin,
    lead,
    lead_changes,
    mean,
    points,
    ties,
    trailed,
    win_rate,
    winner,
    winning_margin,
)
from statseye.engine.rules import TENNIS_RULES, TennisRules, rules_for, tennis
from statseye.engine.tennis import levels
from statseye.engine.translate import tennis_points
from statseye.finish import Finish

T = datetime(2026, 1, 18, 9, tzinfo=UTC)
STEP = timedelta(seconds=30)
SECOND = timedelta(seconds=1)
MATCH = EventKey("tennis", "atp", "2027", "m1")
SIDES = ("home", "away")
HOLD, BREAK = "SSSS", "RRRR"
FORMATS = {
    "tour": dict(),
    "five": dict(best_of=5),
    "slam": dict(best_of=5, final=10),
    "played out": dict(best_of=5, final=None),
    "twelve all": dict(best_of=5, final_at=12),
    "no tiebreaks": dict(tiebreak=None),
    "doubles": dict(decider=10, no_ad=True),
    "short": dict(games=4, tiebreak=5),
}


def match(name="m1"):
    return EventKey("tennis", "atp", "2027", name)


def point(number, side, *, period=1, event=MATCH, **more):
    return Action(
        event=event, sequence=10 * number, kind="score", period=period, side=side, points=1, **more
    )


def play(
    rng,
    *,
    hold=0.65,
    first="home",
    best_of=3,
    games=6,
    tiebreak=7,
    final="same",
    final_at=None,
    decider=None,
    no_ad=False,
):
    """Play a match with a scorer of its own, written level by level.

    Returns the match in point notation with every separator, the games of
    each set, each tiebreak's points, who served every point and who won
    each set. Nothing here is shared with the engine's rules.
    """
    text, servers, sets, breaks, won = [], [], [], [], []
    serving = SIDES.index(first)

    def rally(server):
        servers.append(SIDES[server])
        held = rng.random() < hold
        text.append(rng.choice("SA" if held else "RD") if rng.random() < 0.2 else "SR"[not held])
        return server if held else 1 - server

    def breaker(target, opener):
        points = [0, 0]
        played = 0
        while max(points) < target or abs(points[0] - points[1]) < 2:
            # The opener serves one point, then the serve changes every two.
            server = opener if ((played + 1) // 2) % 2 == 0 else 1 - opener
            if played and server != SIDES.index(servers[-1]):
                text.append("/")
            points[rally(server)] += 1
            played += 1
        return points

    while max(won.count(0), won.count(1)) < best_of // 2 + 1:
        number = len(sets) + 1
        deciding = number == best_of
        tally = [0, 0]
        if deciding and decider:
            points = breaker(decider, serving)
            breaks.append((number, *points))
            tally[points[1] > points[0]] += 1
            serving = 1 - serving
        else:
            level = (final_at or games) if deciding else games
            target = (tiebreak if final == "same" else final) if deciding else tiebreak
            while True:
                if tally[0] == tally[1] == level and target is not None:
                    points = breaker(target, serving)
                    breaks.append((number, *points))
                    tally[points[1] > points[0]] += 1
                    serving = 1 - serving
                    break
                points = [0, 0]
                while True:
                    points[rally(serving)] += 1
                    ahead, behind = max(points), min(points)
                    if ahead >= 4 and (no_ad or ahead - behind >= 2):
                        break
                tally[points[1] > points[0]] += 1
                serving = 1 - serving
                if max(tally) >= games and abs(tally[0] - tally[1]) >= 2:
                    break
                text.append(";")
        text.append(";.")
        sets.append(tuple(tally))
        won.append(int(tally[1] > tally[0]))
    return "".join(text), sets, breaks, servers, won


def rules_named(name) -> TennisRules:
    return tennis(**FORMATS[name])


def test_tennis_has_sets_for_periods_and_no_clock():
    assert not TENNIS.clock and not TENNIS.level and not TENNIS.draws
    assert (TENNIS.regulation, TENNIS_FIVE.regulation, TENNIS.horizon) == (3, 5, "event")
    for text in ("end 1S", "END OF SET 1", "after set 1", "end S1"):
        assert TENNIS.checkpoint(text) == TENNIS.checkpoint("end 1S")
    assert (TENNIS.checkpoint("end 2S").label, TENNIS.checkpoint("end 2S").elapsed) == (
        "end 2S",
        2.0,
    )
    assert TENNIS.checkpoint("pregame").pregame
    assert TENNIS_FIVE.checkpoint("end 5S").elapsed == 5.0
    for wrong in ("halftime", "2S 03:00", "45'", "end 4S", "end 0S"):
        with pytest.raises(ValueError, match="tennis has no game clock"):
            TENNIS.checkpoint(wrong)
    assert rules_for("tennis") is TENNIS_RULES and isinstance(TENNIS_RULES, SportRules)
    assert (TENNIS_RULES.sets, tennis(5).sets) == (2, 3)
    with pytest.raises(ValueError, match="best of three or five"):
        tennis(4)
    with pytest.raises(ValueError, match="positive whole numbers"):
        tennis(tiebreak=0)
    with pytest.raises(ValueError, match="cannot start earlier"):
        tennis(final_at=5)


def test_points_make_games_with_deuce_and_advantage():
    rules = TENNIS_RULES
    assert rules.call(rules.initial()) == "0-0"
    # The home side serves and holds to love.
    calls = [rules.call(s) for _, s in trace(rules, tennis_points("SSSS", MATCH, first="home"))]
    assert calls == ["0-0, 15-0", "0-0, 30-0", "0-0, 40-0", "1-0"]
    # Deuce, advantage to each side in turn, and the game goes to the receiver.
    actions = tennis_points("SRSRSR SR RS RR", MATCH, first="home")
    states = [s for _, s in trace(rules, actions)]
    assert [rules.call(s) for s in states[4:]] == [
        "0-0, 40-30",
        "0-0, deuce",
        "0-0, advantage home",
        "0-0, deuce",
        "0-0, advantage away",
        "0-0, deuce",
        "0-0, advantage away",
        "0-1",
    ]
    assert [s.extras["points"] for s in states[5:8]] == [(3, 3), (4, 3), (4, 4)]
    last = states[-1]
    assert (last.home, last.away, last.periods, last.phase) == (0, 0, ((0, 1),), "live")
    # The serve passes to the other side with the game, and stays through it.
    assert [s.possession for s in states] == ["home"] * 11 + ["away"]
    assert last.clock is None and rules.elapsed(last) == 0.0
    # With no advantage the point after deuce wins the game.
    short = reduce(tennis(no_ad=True), tennis_points("SRSRSR R", MATCH, first="home"))
    assert short.periods == ((0, 1),)
    assert levels(last)["games"] == ((0, 1),) and levels(last)["server"] == "away"


def test_games_make_sets_and_sets_make_the_match():
    rules = TENNIS_RULES
    # Home serves first, holds every time and breaks once: 6-4, then 6-0.
    first = (HOLD + ";" + HOLD + ";") * 4 + HOLD + ";" + BREAK + ";."
    second = (HOLD + ";" + BREAK + ";") * 3 + "."
    actions = tennis_points(first + second, MATCH, first="home")
    states = [s for _, s in trace(rules, actions)]
    after_one = states[39]
    assert (after_one.phase, after_one.home, after_one.away) == ("break", 1, 0)
    assert after_one.periods == ((6, 4),) and rules.elapsed(after_one) == 1.0
    # The next point opens the second set without a marker.
    assert (states[40].phase, states[40].period, states[40].periods[-1]) == ("live", 2, (0, 0))
    assert actions[40].period == 2
    final = states[-1]
    assert (final.phase, final.home, final.away, final.periods) == ("final", 2, 0, ((6, 4), (6, 0)))
    assert rules.terminal(final) and rules.complete(final) and rules.winner(final) == "home"
    assert rules.call(final) == "6-4 6-0" and rules.elapsed(final) == 2.0
    assert (sum(a.side == "home" for a in actions), sum(a.side == "away" for a in actions)) == (
        48,
        16,
    )
    # A set needs two games clear: 5-5 goes to 7-5, not to a tiebreak.
    seven = reduce(rules, tennis_points((HOLD + HOLD) * 5 + HOLD + BREAK, MATCH, first="home"))
    assert (seven.periods, seven.home, seven.phase) == (((7, 5),), 1, "break")
    with pytest.raises(Illegal, match="the event has ended"):
        rules.apply(final, point(999, "home", period=2))


def tiebreak_set(points):
    """Six games all on serve, then a tiebreak written from the server's side."""
    return (HOLD + ";") * 12 + points


def test_a_tiebreak_changes_the_serve_and_who_opens_the_next_set():
    rules = TENNIS_RULES
    # Home opened the set, so home opens the tiebreak. Every point goes with serve to 6-6,
    # then home wins one on its own serve and one on the other's.
    breaker = "S/SS/SS/SS/SS/SS/S" + "S/R"
    actions = tennis_points(tiebreak_set(breaker) + ";.", MATCH, first="home")
    assert len(actions) == 48 + 14
    served = [a.detail["possession"] for a in actions[48:]]
    assert served == [
        "home",
        "away",
        "away",
        "home",
        "home",
        "away",
        "away",
        "home",
        "home",
        "away",
        "away",
        "home",
        "home",
        "away",
    ]
    states = [s for _, s in trace(rules, actions)]
    assert states[47].extras["tiebreak"] == 7 and states[47].periods == ((6, 6),)
    assert rules.call(states[50]) == "6-6, 1-2 in the tiebreak"
    # 6-6 in points is not enough. Home wins it 8-6 and the set 7-6.
    assert states[59].extras["points"] == (6, 6) and states[59].phase == "live"
    done = states[-1]
    assert (done.periods, done.home, done.phase) == (((7, 6),), 1, "break")
    assert done.extras["tiebreaks"] == ((1, 8, 6),) and rules.call(done) == "7-6(6)"
    # Away received the tiebreak's first point, so away serves first in the second set.
    assert done.possession == "away"
    more = tennis_points(tiebreak_set(breaker) + ";." + "SSSS", MATCH, first="home")
    assert [a.detail["possession"] for a in more[-4:]] == ["away"] * 4
    # A point named for the wrong server is refused.
    wrong = point(700, "home", period=2, detail={"possession": "home"})
    with pytest.raises(Illegal, match="away is serving, not home"):
        rules.apply(done, wrong)
    # Separators are checked against the rules.
    for text, why in (
        ("SSS;", "no game has just ended"),
        ("SSSS.", "no set has just ended"),
        ("SS/SS", "the serve does not change here"),
        (tiebreak_set("SS/"), "the serve does not change here"),
        ("SSXS", "not a point or a separator"),
    ):
        with pytest.raises(ValueError, match=why):
            tennis_points(text, MATCH, first="home")
    with pytest.raises(ValueError, match="the match has ended"):
        tennis_points(((HOLD + BREAK) * 3) * 2 + "S", MATCH, first="home")
    with pytest.raises(ValueError, match="serves first"):
        tennis_points("SSSS", MATCH, first="nobody")


def scored(rules, text):
    """A match written in points, read and reduced under one format's rules."""
    return reduce(rules, tennis_points(text, MATCH, first="home", rules=rules))


def test_the_deciding_set_follows_its_own_format():
    level = (HOLD + BREAK) * 3 + (BREAK + HOLD) * 3  # one set each, both 6-0
    on_serve = (HOLD + ";") * 12
    # Played out: no tiebreak at six all in the third set, which goes to 8-6.
    out = scored(tennis(final=None), level + on_serve + HOLD + BREAK)
    assert (out.periods[-1], out.phase, out.extras["tiebreaks"]) == ((8, 6), "final", ())
    # The same six games all under the tour's rules: a tiebreak begins.
    tour = scored(TENNIS_RULES, level + on_serve + "SSSS")
    assert (tour.extras["tiebreak"], tour.extras["points"]) == (7, (2, 2))
    # A tiebreak to ten in the deciding set only.
    ten = tennis(final=10)
    ahead = "S/RR/SS/RR/SS"  # home wins the first nine points on either serve
    nine = scored(ten, level + on_serve + ahead)
    assert (nine.extras["tiebreak"], nine.extras["points"], nine.phase) == (10, (9, 0), "live")
    won = scored(ten, level + on_serve + ahead + "/R")
    assert (won.periods[-1], won.extras["tiebreaks"], won.home) == ((7, 6), ((3, 10, 0),), 2)
    earlier = scored(ten, on_serve + "S/RR/SS/RR")
    assert earlier.periods == ((7, 6),) and earlier.extras["tiebreaks"] == ((1, 7, 0),)
    # The deciding set's tiebreak starting at twelve games all.
    late = scored(tennis(final_at=12), level + on_serve * 2 + "S")
    assert (late.periods[-1], late.extras["tiebreak"], late.extras["points"]) == (
        (12, 12),
        7,
        (1, 0),
    )
    # One tiebreak to ten in place of a third set.
    doubles = tennis(decider=10, no_ad=True)
    decided = scored(doubles, level + ahead + "/R")
    assert (decided.periods[-1], decided.home, decided.phase) == ((1, 0), 2, "final")
    assert doubles.call(decided) == "6-0 0-6 1-0(0)"
    # Five sets need three.
    five = tennis(5)
    two_up = scored(five, (HOLD + BREAK) * 6)
    assert (two_up.home, two_up.phase, five.complete(two_up)) == (2, "break", False)
    three = scored(five, (HOLD + BREAK) * 9)
    assert (three.home, three.phase, five.elapsed(three)) == (3, "final", 3.0)
    # Points written for one format do not pass as another's: the serve gives them away.
    with pytest.raises(Illegal, match="is serving, not"):
        reduce(
            tennis(final=None),
            tennis_points(level + on_serve + "SSSSSSS" + "SSSS", MATCH, first="home", rules=ten)[
                :-1
            ]
            + tennis_points(level + on_serve + "SSSSSSS" + "SSSS", MATCH, first="home")[-1:],
        )


def test_a_match_can_end_early_and_the_rules_say_who_won():
    rules = TENNIS_RULES
    set_one = tennis_points((HOLD + BREAK) * 3 + "SS", MATCH, first="home")
    retired = Action(
        event=MATCH,
        sequence=5000,
        kind="end",
        period=2,
        side="home",
        detail={"reason": "retired"},
    )
    state = reduce(rules, [*set_one, retired])
    # Home led by a set and retired: the sets stand and the other side won.
    assert (state.phase, state.home, state.away, state.extras["ended"]) == (
        "final",
        1,
        0,
        "retired",
    )
    assert rules.terminal(state) and not rules.complete(state) and rules.winner(state) == "away"
    assert rules.call(state) == "6-0 0-0, home retired"
    # The first set was played to its end. No later moment was reached.
    assert scoreboard(rules, [*set_one, retired], "end 1S").state.lead == 1
    assert scoreboard(rules, [*set_one, retired], "end 2S") is None
    assert scoreboard(rules, [*set_one, retired], "end 3S") is None
    told = summarize(rules, [*set_one, retired])
    assert (told.finished, told.winner, told.early, told.regulation) == (True, -1, "retired", None)
    assert told.final == (1, 0)
    walkover = Action(
        event=MATCH, sequence=10, kind="end", period=0, side="away", detail={"reason": "walkover"}
    )
    never = reduce(rules, [walkover])
    assert (never.phase, rules.winner(never), rules.complete(never)) == ("final", None, False)
    assert rules.call(never) == "walkover, away"
    assert summarize(rules, [walkover]).winner == 0
    default = Action(
        event=MATCH, sequence=5000, kind="end", period=2, side="away", detail={"reason": "default"}
    )
    assert rules.winner(reduce(rules, [*set_one, default])) == "home"
    for wrong, why in (
        (Action(event=MATCH, sequence=5000, kind="end", period=2), "An early end names a reason"),
        (
            Action(event=MATCH, sequence=5000, kind="end", period=2, detail={"reason": "retired"}),
            "names the side that could not go on",
        ),
        (
            Action(
                event=MATCH,
                sequence=5000,
                kind="end",
                period=2,
                side="home",
                detail={"reason": "walkover"},
            ),
            "a walkover comes before the first point",
        ),
        (point(500, "home", period=2, clock=10.0), "tennis has no game clock"),
        (point(500, "home", period=1), "set 2 is being played, not 1"),
        (
            Action(event=MATCH, sequence=5000, kind="period_end", period=2),
            "ends with its last point",
        ),
        (
            Action(event=MATCH, sequence=5000, kind="score", period=2, side="home", points=2),
            "a point is worth 1",
        ),
        (Action(event=MATCH, sequence=5000, kind="period_start", period=1), "set 2 has not ended"),
    ):
        with pytest.raises(Illegal, match=why):
            reduce(rules, [*set_one, wrong])
    # A set may be opened by a marker that names the server, and other plays change nothing.
    opened = [
        Action(
            event=MATCH, sequence=5, kind="period_start", period=1, detail={"possession": "away"}
        ),
        Action(event=MATCH, sequence=7, kind="stoppage", period=1, detail={"reason": "rain"}),
        *[point(n, "away") for n in range(1, 5)],
    ]
    held = reduce(rules, opened)
    assert (held.periods, held.possession, held.applied) == (((0, 1),), "home", 6)
    # Without anything naming a server the score is derived and the server stays unknown.
    silent = reduce(rules, [point(n, "home") for n in range(1, 5)])
    assert (silent.periods, silent.possession) == (((1, 0),), None)


@given(st.sampled_from(sorted(FORMATS)), st.integers(0, 2**32), st.sampled_from(SIDES), st.data())
@settings(max_examples=150, deadline=None)
def test_the_rules_score_generated_matches_as_an_independent_scorer_does(name, seed, first, data):
    rules = rules_named(name)
    hold = data.draw(st.sampled_from([0.35, 0.5, 0.65, 0.8, 0.95]))
    text, sets, breaks, servers, won = play(
        random.Random(seed), hold=hold, first=first, **FORMATS[name]
    )
    # Every separator the scorer wrote stands where the rules end a game, a set or a turn.
    actions = tennis_points(text, MATCH, first=first, rules=rules)
    bare = "".join(c for c in text if c not in ";./")
    assert tennis_points(bare, MATCH, first=first, rules=rules) == actions
    assert [a.detail["possession"] for a in actions] == servers
    final = reduce(rules, actions)
    assert final.periods == tuple(sets) and final.extras["tiebreaks"] == tuple(breaks)
    assert (final.home, final.away) == (won.count(0), won.count(1))
    assert final.phase == "final" and rules.complete(final)
    assert rules.winner(final) == SIDES[won[-1]] and final.clock is None
    assert max(final.home, final.away) == rules.sets
    # One point fewer and the match is still on.
    assert not rules.terminal(reduce(rules, actions[:-1]))
    progress = [rules.elapsed(s) for _, s in trace(rules, actions)]
    assert progress == sorted(progress) and progress[-1] == len(sets)
    # The score after each set, and the final score at every moment the match did not reach.
    told = summarize(rules, actions)
    for n in range(1, len(rules.sport.periods) + 1):
        played = won[:n]
        shown = scoreboard(rules, actions, f"end {n}S").state
        assert (shown.home, shown.away) == (played.count(0), played.count(1)) == told.at(float(n))
    assert (told.final, told.periods, told.finished) == (
        (final.home, final.away),
        final.periods,
        True,
    )
    assert (told.winner, told.early, told.regulation) == (1 - 2 * won[-1], None, told.final)
    assert told.scores == (
        sum(a.side == "home" for a in actions),
        sum(a.side == "away" for a in actions),
    )
    # Leads and comebacks count sets.
    margin, behind, changes, leader = 0, [0, 0], 0, 0
    for side in won:
        margin += 1 - 2 * side
        behind[0], behind[1] = max(behind[0], -margin), max(behind[1], margin)
        now = (margin > 0) - (margin < 0)
        changes += now != 0 and leader != 0 and now != leader
        leader = now or leader
    assert (told.comeback, told.lead_changes) == (behind[won[-1]], changes)
    assert told.led is None and not told.overtime
    # The story moves when a set is won, not with every point: runs are sets in a row.
    runs, streak = [0, 0], [0, 0]
    for side in won:
        streak[side] += 1
        streak[1 - side] = 0
        runs[side] = max(runs[side], streak[side])
    assert told.longest_run == tuple(runs) and len(told.worm) == len(sets)
    # Named for one point only, anywhere in the match, the server is known from there on,
    # and the score needs no server at all.
    cut = data.draw(st.integers(0, len(actions) - 1))
    quiet = [
        _edit(a, detail={"possession": servers[i]} if i == cut else {})
        for i, a in enumerate(actions)
    ]
    state = rules.initial()
    for i, action in enumerate(quiet):
        assert state.possession == (servers[i] if i > cut else None)
        state = rules.apply(state, action)
    assert (state.periods, state.home, state.away) == (final.periods, final.home, final.away)
    # A separator moved to a place the rules end nothing is refused.
    if ";" in text[:-2]:
        at = text.index(";")
        with pytest.raises(ValueError, match="no game has just ended"):
            tennis_points(text[: at - 1] + ";" + text[at - 1], MATCH, first=first, rules=rules)


@st.composite
def corrected_matches(draw):
    """A match arriving point by point, then points changed, withdrawn and delayed."""
    name = draw(st.sampled_from(["tour", "five", "short"]))
    rules = rules_named(name)
    text, *_ = play(random.Random(draw(st.integers(0, 2**32))), **FORMATS[name])
    actions = tennis_points(
        text, MATCH, first="home", rules=rules, available=T, every=STEP, basis="recorded"
    )
    end = actions[-1].available_at
    everything = list(actions)
    for i in draw(st.lists(st.integers(0, len(actions) - 1), max_size=4, unique=True)):
        action = actions[i]
        after = end + draw(st.integers(1, 40)) * STEP
        change = draw(st.sampled_from(["flip", "void", "late"]))
        if change == "flip":
            other = SIDES[1 - SIDES.index(action.side)]
            everything.append(_edit(action, side=other, revision=2, available_at=after))
        elif change == "void":
            everything.append(_edit(action, revision=2, available_at=after, withdrawn=True))
        else:
            everything[i] = _edit(action, available_at=after)
    return rules, list(draw(st.permutations(everything)))


def _edit(action, **changes):
    fields = {name: getattr(action, name) for name in action.__dataclass_fields__}
    return Action(**{**fields, **changes})


@given(st.data())
@settings(max_examples=40, deadline=None)
def test_later_points_never_change_what_a_match_showed_earlier(data):
    rules, everything = data.draw(corrected_matches())
    marks = [f"end {n}S" for n in range(1, len(rules.sport.periods))]
    times = sorted({a.available_at for a in everything})
    cutoff = data.draw(st.sampled_from(times)) + data.draw(st.sampled_from([-1, 0, 1])) * SECOND
    early = [a for a in everything if a.available_at <= cutoff]
    bounded = reduce(rules, everything, cutoff=cutoff, strict=False)
    assert bounded == reduce(rules, early, strict=False)
    assert summarize(rules, everything, cutoff=cutoff) == summarize(rules, early) if early else True

    def showing(moment, at):
        try:
            return scoreboard(rules, everything, moment, cutoff=at)
        except Illegal:
            return None

    def teaching(moment, at):
        try:
            return remainder(rules, everything, moment, cutoff=at)
        except Illegal:
            return None

    for moment in (*marks, f"end {len(rules.sport.periods)}S"):
        seen = showing(moment, cutoff)
        if seen is not None:
            assert seen.at <= cutoff and showing(moment, seen.at) == seen
        expected = next((m for t in times if t <= cutoff and (m := showing(moment, t))), None)
        first = decision(rules, everything, moment, until=cutoff)
        assert first == expected == decision(rules, early, moment)
    whole = timeline(rules, everything, marks)
    assert [e for e in whole if e[0] <= cutoff] == timeline(rules, early, marks)
    for t in times:
        in_force = next((e[1] for e in reversed(whole) if e[0] <= t), dict.fromkeys(marks))
        assert in_force == {m: teaching(m, t) for m in marks}
    moments_hold(rules, everything, marks, [cutoff, None])


def season(count=14, seed=7):
    """Generated matches one after another, with one retirement and one walkover among them."""
    rng = random.Random(seed)
    stored, told = [], {}
    start = T
    for n in range(count):
        event = match(f"m{n:02d}")
        text, sets, breaks, servers, won = play(rng, hold=0.6, first=SIDES[n % 2])
        actions = tennis_points(
            text, event, first=SIDES[n % 2], available=start, every=STEP, basis="recorded"
        )
        ended = None
        if n == 5:
            # Retired three points into the second set by whoever lost the first.
            cut = next(i for i, a in enumerate(actions) if a.period == 2) + 3
            out = SIDES[1 - won[0]]
            actions = actions[:cut] + [
                Action(
                    event=event,
                    sequence=10 * (cut + 1),
                    kind="end",
                    period=2,
                    side=out,
                    detail={"reason": "retired"},
                    available_at=actions[cut].available_at,
                )
            ]
            sets, won, ended = sets[:1], won[:1], ("retired", out)
        if n == 9:
            actions = [
                Action(
                    event=event,
                    sequence=10,
                    kind="end",
                    period=0,
                    side="home",
                    detail={"reason": "walkover"},
                    available_at=start,
                )
            ]
            sets, won, ended = [], [], ("walkover", "home")
        stored += [a.fact("feed") for a in actions]
        told[event.event_id] = dict(sets=sets, won=won, ended=ended, actions=actions)
        start = actions[-1].available_at + 20 * STEP
    return stored, told


def tables():
    return FinishLive(
        TENNIS, {"end 1S": Finish(2, 2, reflect=False), "end 2S": Finish(2, 2, reflect=False)}
    )


class Tour:
    """Ledgers of tennis matches in a temporary folder, each behind an engine."""

    def __init__(self):
        self.folder = TemporaryDirectory()
        self.open = []

    def build(self, facts):
        db = Ledger(Path(self.folder.name) / f"{len(self.open)}.sqlite")
        self.open.append(db)
        if facts:
            db.append(facts)
        engine = Engine()
        view = db.view(_scope())
        engine.register("atp", TENNIS, [tables()], view=view, source="feed", rules=TENNIS_RULES)
        return engine

    def __enter__(self):
        return self

    def __exit__(self, *error):
        for db in self.open:
            db.close()
        self.folder.cleanup()


def _scope():
    return point(1, "home", available_at=T).fact("feed").scope


def test_the_engine_reads_forecasts_and_grades_tennis_from_points():
    stored, told = season()
    last = max(f.available_at for f in stored)
    ask = [home.wins(), total, home.score >= 2]
    with Tour() as tour:
        engine = tour.build(stored)
        # State at any time, from the points received by then.
        early = told["m00"]["actions"]
        state = engine.event("atp", "m00").state(as_of=early[9].available_at)
        assert state == reduce(TENNIS_RULES, early[:10])
        assert sum(state.extras["points"]) + sum(map(sum, state.periods)) > 0
        assert engine.event("atp", "m00").state(as_of=last).phase == "final"
        # A match is listed at the end of a set once its points showed that set over, with
        # more to play and an earlier match to learn from. The walkover never is, and a
        # straight-sets win is not at two sets.
        shown = {e.event_id for e in engine.events("atp", "end 1S", until=last)}
        assert shown == {e for e in told if e not in ("m00", "m09")}
        deciders = {e for e, m in told.items() if len(m["won"]) == 3 and e != "m00"}
        assert {e.event_id for e in engine.events("atp", "end 2S", until=last)} == deciders
        assert engine.learned("atp") == {"games": 12, "skipped": {}}
        # The table holds the completed matches that ended before this one's first set did.
        name = "m12"
        played = told[name]
        future = engine.event("atp", name).forecast("end 1S")
        own_lead = 1 - 2 * played["won"][0]
        assert future.provenance.inputs == {
            "elapsed": 1.0,
            "home": int(own_lead > 0),
            "away": int(own_lead < 0),
        }
        assert future.provenance.horizon == "event" and future.provenance.checkpoint == "end 1S"
        earlier = [
            m for e, m in told.items() if e < name and m["ended"] is None and len(m["won"]) >= 2
        ]
        assert future.provenance.references["released_games"] == len(earlier) == 10
        table = Finish(2, 2, reflect=False)
        for m in earlier:
            rest = m["won"][1:]
            table.update([1 - 2 * m["won"][0]], [rest.count(0)], [rest.count(1)])
        joint = table.joint([own_lead], conditional=False)[0]
        # The table pools what followed either lead, so it holds scores this match cannot
        # reach: a third set won by the player already two up, or a set each and no more.
        # Only the scores the rules allow are left, in the table's own proportions.
        ends = {
            (int(own_lead > 0) + h, int(own_lead < 0) + a): joint[h, a]
            for h in range(3)
            for a in range(3)
            if joint[h, a]
        }
        legal = {score: p for score, p in ends.items() if max(score) == 2 and min(score) < 2}
        assert set(legal) < set(ends) and 0 < sum(legal.values()) < 1
        wins = sum(p for (h, a), p in legal.items() if h > a) / sum(legal.values())
        # The final score cannot be level, so it names the winner with no other model.
        assert future.probability(home.wins()) == pytest.approx(wins)
        assert future.probability(home.wins()) + future.probability(away.wins()) == pytest.approx(1)
        assert 0 < wins < 1
        removed = future.provenance.references["removed_by_rules"]
        assert removed == pytest.approx(1 - sum(legal.values()))
        assert "removed and the rest rescaled" in future.provenance.warnings[0]
        for h, a in ends:
            asked = future.probability((home.score == h) & (away.score == a))
            assert asked == pytest.approx(legal.get((h, a), 0) / sum(legal.values()))
        with pytest.raises(Unsupported):
            engine.event("atp", "m09").forecast("end 1S")
        with pytest.raises(ValueError, match="no game clock"):
            engine.event("atp", name).forecast("halftime")
        # Grading: a completed match on everything, the retirement on the winner alone, and
        # the walkover on nothing.
        card = engine.score("atp", ask, as_of="end 1S", until=last)
        track = card.track()
        forecast = len(shown)
        assert track["home win"]["scored"] == forecast == 12
        assert track["total"]["scored"] == track["score threshold"]["scored"] == forecast - 1
        assert card.pending == 0
        result = engine._leagues["atp"].outcome(match("m05"), last)
        assert result == {RESULT: 1 if told["m05"]["ended"][1] == "away" else -1}
        assert engine._leagues["atp"].outcome(match("m09"), last) is None
        cover = engine.coverage("atp", until=last)
        assert cover.moments["end 1S"] == {
            "reached": 13,
            "hindsight": 0,
            "forecast": 12,
            "graded": 12,
            "pending": 0,
        }
        # Every completed match has a score after two sets. For a straight-sets win it came
        # with the result, so there was nothing left to forecast.
        straight = sum(m["ended"] is None and len(m["won"]) == 2 for m in told.values())
        assert cover.moments["end 2S"]["reached"] == 12
        assert cover.moments["end 2S"]["hindsight"] == straight
        # The stored points rebuild the set scores, and a wrong reference is caught.
        lines = {e: m["sets"] for e, m in told.items() if m["ended"] is None}
        report = engine.audit("atp", periods=lines)
        assert not report.flagged("illegal", "unfinished", "periods", "unread")
        lines["m03"] = [(0, 6)] + lines["m03"][1:]
        assert engine.audit("atp", periods=lines).flagged("periods") == ["m03"]
        # No reading bounded at a time changes when later points are stored.
        middle = told["m07"]["actions"][30].available_at
        for cutoff in (middle, told["m12"]["actions"][-1].available_at):
            temporal_invariance(
                tour.build, stored, cutoff, key="atp", moments=("end 1S", "end 2S"), questions=ask
            )
        cut = [f for f in stored if f.available_at <= middle]
        read = dict(moments=("end 1S", "end 2S"), questions=ask)
        assert reading(engine, "atp", middle, **read) == reading(
            tour.build(cut), "atp", middle, **read
        )


def test_past_matches_answer_questions_in_sets():
    stored, told = season(count=40, seed=11)
    with Tour() as tour:
        engine = tour.build(stored)
        past = engine.history("atp")
        assert len(past) == 40 and not past.unfinished
        by_end = past.group_by(ending).sizes()
        assert by_end == {("played",): 38, ("retired",): 1, ("walkover",): 1}
        whole = [m for m in told.values() if m["ended"] is None]
        assert len(past.where(completed)) == len(whole) == 38
        # How often the home side won after losing the first set.
        lost_first = [m for m in whole if m["won"][0] == 1]
        answer = past.where(completed, lead("end 1S") < 0).describe(win_rate)
        figure = answer.figure("win_rate")
        assert figure.n == len(lost_first)
        assert figure.value == pytest.approx(np.mean([m["won"][-1] == 0 for m in lost_first]))
        assert 0 < figure.value < 0.5 and figure.low < figure.value < figure.high
        # Level after two sets means a third was played. Two sets up means it was over.
        level = past.where(completed, lead("end 2S") == 0)
        assert len(level) == sum(len(m["won"]) == 3 for m in whole)
        ahead = past.where(completed, lead("end 2S") == 2)
        assert len(ahead) == sum(m["won"] == [0, 0] for m in whole)
        assert ahead.describe(win_rate).figure("win_rate").value == 1.0
        # The retirement has a winner and counts. The walkover has none and is left out.
        every = past.describe(win_rate).figure("win_rate")
        assert (every.n, every.missing) == (39, 1)
        # The definition asks the same question again.
        again = Query.of(answer.definition).run(past)
        assert (again.id, again.figure("win_rate")) == (answer.id, figure)
        totals = past.totals()
        assert totals["home_wins"] + totals["away_wins"] == 39 and totals["draws"] == 0
        assert (totals["games"], totals["ended_early"]) == (40, 2)
        # An early end has no final score, as in grading: its sets never enter a mean. The
        # retirement keeps the set it completed, and nothing after. The walkover has nothing.
        told_whole = [m for m in told.values() if m["ended"] is None]
        sets_won = [(m["won"].count(0), m["won"].count(1)) for m in told_whole]
        answer = past.describe(
            mean(final_margin), mean(points), mean(lead("end 1S")), mean(lead("end 2S")), trailed
        )
        margin, total_sets = answer.figure("final_margin"), answer.figure("points")
        assert (margin.n, margin.missing) == (total_sets.n, total_sets.missing) == (38, 2)
        assert margin.value == pytest.approx(np.mean([h - a for h, a in sets_won]))
        assert total_sets.value == pytest.approx(np.mean([h + a for h, a in sets_won]))
        assert totals["home_points"] == pytest.approx(np.mean([h for h, _ in sets_won]))
        first, second = answer.figure("lead(end 1S)"), answer.figure("lead(end 2S)")
        assert (first.n, first.missing) == (39, 1) and (second.n, second.missing) == (38, 2)
        after_one = [1 - 2 * m["won"][0] for m in told.values() if m["won"]]
        assert len(after_one) == 39 and first.value == pytest.approx(np.mean(after_one))
        assert answer.figure("trailed").n == 38
        retired = next(g for g in past.games if g.early == "retired")
        walked = next(g for g in past.games if g.early == "walkover")
        assert (retired.reached, walked.reached) == (1.0, 0.0) and not retired.whole
        assert retired.to_dict()["final"] is None and sum(retired.to_dict()["stopped_at"]) == 1
        fields = [final_margin, points, winning_margin, lead_changes, ties, comeback, trailed]
        for game in (retired, walked):
            alone = replace(past, games=(game,))
            assert [alone.values(f) for f in fields] == [[None]] * len(fields)
            assert alone.values(came_back("end 1S")) == [None]
        only = replace(past, games=(retired,))
        assert only.values(lead("end 1S")) == [1 - 2 * told["m05"]["won"][0]]
        assert only.values(lead("end 2S")) == [None] and only.values(winner) != [None]
        assert replace(past, games=(walked,)).values(lead("end 1S")) == [None]


def test_snapshots_of_a_match_are_taken_point_by_point(tmp_path):
    text, sets, *_ = play(random.Random(3))
    actions = tennis_points(text, MATCH, first="home", keys=True)
    with Ledger(tmp_path / "tennis.sqlite") as db:
        intake = Intake(db, _scope(), "feed")
        for n, count in enumerate((10, 10, 37, len(actions))):
            taken = intake.take("m1", actions[:count], received=T + n * STEP)
            assert taken.withdrawn == 0
        # The source then says the third point went the other way: everything after it
        # is the same list of points, and the rules read a different match.
        other = SIDES[1 - SIDES.index(actions[2].side)]
        fixed = [*actions[:2], _edit(actions[2], side=other), *actions[3:]]
        took = intake.take("m1", fixed, received=T + 9 * STEP)
        assert (took.corrected, took.inserted, took.moved, took.withdrawn) == (1, 0, 0, 0)
        stored = [Action.of(f) for f in db.view(_scope()).changes(T + 9 * STEP, kind="action")]
        before = reduce(TENNIS_RULES, stored, cutoff=T + 3 * STEP)
        assert before.periods == tuple(sets) and before.phase == "final"
        after = reduce(TENNIS_RULES, stored, strict=False)
        assert [a.side for a in current(stored)][2] == other
        assert after.applied + after.skipped == len(actions)
