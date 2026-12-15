"""Stable action identity, and successive snapshots taken into a ledger of their own."""

import gzip
import json
from collections import defaultdict
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_engine_grammar import GAME, SECOND, STEP, T, edit, espn, game, summary
from test_engine_state import GAP, MARKS, Shop, facts, key, tables

from statseye import Ledger
from statseye.core import Fact, instant, parse_json, stamp
from statseye.engine import BASKETBALL, Engine, EventKey, home, total
from statseye.engine.conformance import moments_hold, reading, temporal_invariance
from statseye.engine.grammar import (
    Action,
    Illegal,
    current,
    decision,
    reduce,
    remainder,
    scoreboard,
    timeline,
)
from statseye.engine.intake import CURSOR, WRITER, Intake, Taken, arrange
from statseye.engine.intake import STEP as GAP_BETWEEN
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.translate import espn_basketball
from statseye.ledger import Conflict

ROOT = Path(__file__).resolve().parents[1]
LIVE = ROOT / ".data" / "live"
SCOPE = game()[0].fact("feed").scope
ASK = [home.score >= 8, total]
QUARTERS = (
    [("home", 2, 700), ("away", 3, 650), ("home", 1, 300)],
    [("away", 2, 500), ("home", 3, 20)],
    [("home", 2, 600), ("away", 2, 100)],
    [("away", 3, 119), ("home", 2, 40), ("home", 1, 3)],
)


def rows_of(periods=QUARTERS):
    """A game as a source lists it: plays with names of their own, in order."""
    rows = []
    for n, scores in enumerate(periods, 1):
        rows.append(dict(id=f"s{n}", kind="period_start", period=n))
        for j, (side, points, clock) in enumerate(scores):
            rows.append(
                dict(id=f"{n}x{j}", kind="score", period=n, side=side, points=points, clock=clock)
            )
        rows.append(dict(id=f"e{n}", kind="period_end", period=n, clock=0))
    rows.append(dict(id="end", kind="end", period=len(periods)))
    return rows


def shown(event, rows, *, keyed=True, **more):
    """One snapshot's rows as actions, in the order given."""
    return [
        Action(
            event=event,
            sequence=10 * (i + 1),
            key=row["id"] if keyed else None,
            **{k: v for k, v in row.items() if k != "id"},
            **more,
        )
        for i, row in enumerate(rows)
    ]


def by_position(event, snapshots):
    """The same snapshots stored without names: place ``i`` rewritten at every snapshot.

    This path knows nothing of keys, reconciliation or stable places. It
    is how an independent reader would store what each snapshot showed.
    """
    stored, before = [], 0
    for k, (at, rows) in enumerate(snapshots, 1):
        for action in shown(event, rows, keyed=False, revision=k, available_at=at):
            stored.append(action.fact("feed"))
        for i in range(len(rows), before):
            gone = Action(
                event=event,
                sequence=10 * (i + 1),
                kind="play",
                revision=k,
                available_at=at,
                withdrawn=True,
            )
            stored.append(gone.fact("feed"))
        before = len(rows)
    return stored


def plain(state):
    """A state without the number of its last action, which a renumbering may change."""
    return replace(state, sequence=0)


def bare(actions):
    """Actions as content alone: no place, name, revision, time or basis."""
    return [
        replace(
            a,
            sequence=0,
            key=None,
            revision=1,
            available_at=None,
            effective_at=None,
            basis="recorded",
        )
        for a in actions
    ]


def test_an_action_is_known_by_its_key_and_ordered_by_its_place():
    rows = rows_of()
    actions = shown(GAME, rows, available_at=T)
    assert [a.name for a in actions[:3]] == ["s1", "1x0", "1x1"] and actions[0].key == "s1"
    assert actions[0].id == "key:s1"
    assert (game()[0].id, game()[0].name, game()[0].key) == ("00000010", "10", None)
    # A keyed action files its fact under the key and keeps its place in the content.
    fact = actions[1].fact("feed")
    assert (fact.subject, fact.data["sequence"]) == ("key:1x0", 20)
    assert Action.of(fact) == actions[1]
    assert "sequence" not in game()[1].fact("feed").data
    assert Action.of(game()[1].fact("feed")) == game()[1]
    gone = edit(actions[1], revision=2, withdrawn=True).fact("feed")
    assert (Action.of(gone).key, Action.of(gone).withdrawn) == ("1x0", True)
    # A source's numeric name is never taken for a sequence number, withdrawn or not.
    numbered = edit(actions[1], key="00000020", sequence=30)
    assert numbered.id == "key:00000020" != edit(actions[1], key=None).id
    for stored in (numbered, edit(numbered, revision=2, withdrawn=True)):
        assert Action.of(stored.fact("feed")).key == "00000020"

    def filed(subject, **value):
        return Fact(
            scope=SCOPE,
            event_id="g1",
            source="feed",
            kind="action",
            subject=subject,
            revision=1,
            value={"kind": "play", **value},
            received_at=T,
        )

    with pytest.raises(ValueError, match="neither a key nor a sequence number"):
        Action.of(filed("x"))
    with pytest.raises(ValueError, match="keyed action 'x' has no sequence"):
        Action.of(filed("key:x"))
    with pytest.raises(ValueError, match="carries no other"):
        Action.of(filed("00000010", sequence=20))
    with pytest.raises(ValueError, match="invalid identifier"):
        edit(actions[0], key=" s1")
    # A correction follows the key, wherever it puts the action.
    later = T + STEP
    moved = edit(actions[2], sequence=35, points=2, revision=2, available_at=later)
    held = current([*actions, moved])
    assert [a.name for a in held[:5]] == ["s1", "1x0", "1x1", "1x2", "e1"]
    assert held[2].points == 2 and held[2].sequence == 35
    swapped = edit(actions[2], sequence=15, revision=2, available_at=later)
    assert [a.name for a in current([*actions, swapped])[:4]] == ["s1", "1x1", "1x0", "1x2"]
    assert [a.name for a in current([*actions, swapped], cutoff=T)[:3]] == ["s1", "1x0", "1x1"]
    # Withdrawing a key removes that action, not whatever now stands at its old place.
    out = edit(actions[2], revision=3, withdrawn=True, available_at=later + STEP)
    assert reduce(BASKETBALL_RULES, [*actions, moved, out]).away == 7
    assert reduce(BASKETBALL_RULES, [*actions, moved, out], cutoff=later).away == 9
    with pytest.raises(ValueError, match="#1x1 has two versions of revision 2"):
        current([*actions, moved, swapped])


def test_a_moved_action_dates_the_scores_it_used_to_stand_under():
    rows = rows_of()
    actions = [edit(a, available_at=T + i * STEP) for i, a in enumerate(shown(GAME, rows))]
    end = actions[-1].available_at
    half = actions[8].available_at
    assert scoreboard(BASKETBALL_RULES, actions, "halftime").at == half
    assert scoreboard(BASKETBALL_RULES, actions, "halftime").state.lead == 1
    # A first-quarter score is moved into the fourth, long after the game.
    moved = edit(actions[2], sequence=175, period=4, clock=100, revision=2, available_at=end + GAP)
    after = scoreboard(BASKETBALL_RULES, [*actions, moved], "halftime")
    assert (after.state.home, after.state.away) == (6, 2)
    # Nothing at or before halftime carries the later time, and the score still does.
    assert after.at == end + GAP
    assert scoreboard(BASKETBALL_RULES, [*actions, moved], "halftime", cutoff=end).state.away == 5
    assert decision(BASKETBALL_RULES, [*actions, moved], "halftime").at == half
    moments_hold(BASKETBALL_RULES, [*actions, moved], MARKS, [half, end, end + GAP, None])
    # Told only the latest version, the reader cannot know where it stood, and says so.
    latest = [a for a in actions if a.key != "1x1"] + [moved]
    assert scoreboard(BASKETBALL_RULES, latest, "halftime").at == end + GAP
    # Without keys a correction cannot move, and a later one leaves halftime's time alone.
    plain_game = game()
    fixed = edit(plain_game[-3], points=2, revision=2, available_at=end + GAP)
    assert scoreboard(BASKETBALL_RULES, [*plain_game, fixed], "halftime").at == half


@st.composite
def moved_histories(draw):
    """A keyed game, then corrections that fix, void, delay and move its scores."""
    periods = []
    for _ in range(4):
        clocks = sorted(draw(st.lists(st.integers(1, 719), max_size=3, unique=True)), reverse=True)
        periods.append(
            [(draw(st.sampled_from(["home", "away"])), draw(st.integers(1, 3)), c) for c in clocks]
        )
    lead = sum(p if side == "home" else -p for scores in periods for side, p, _ in scores)
    if lead == 0:
        periods.append([("home", 2, 100)])
    actions = [
        edit(a, available_at=T + i * STEP) for i, a in enumerate(shown(GAME, rows_of(periods)))
    ]
    end = actions[-1].available_at
    extra = []
    for i, action in enumerate(actions):
        if action.kind != "score":
            continue
        change = draw(st.sampled_from(["keep", "keep", "fix", "void", "late", "move", "move"]))
        after = end + draw(st.integers(1, 40)) * STEP
        if change == "fix":
            extra.append(
                edit(action, points=draw(st.integers(1, 3)), revision=2, available_at=after)
            )
        elif change == "void":
            extra.append(edit(action, revision=2, available_at=after, withdrawn=True))
        elif change == "late":
            actions[i] = edit(action, available_at=after)
        elif change == "move":
            # To just after another action, in that action's period and at its clock.
            to = actions[draw(st.integers(0, len(actions) - 3))]
            moved = edit(
                action,
                sequence=to.sequence + draw(st.integers(1, 9)),
                period=to.period,
                clock=720 if to.clock is None else to.clock,
                revision=2,
                available_at=after,
            )
            extra.append(moved)
            if draw(st.booleans()):
                back = end + draw(st.integers(41, 60)) * STEP
                extra.append(edit(action, revision=3, available_at=back))
    everything = [*actions, *extra]
    everything += draw(st.lists(st.sampled_from(everything), max_size=2))
    return list(draw(st.permutations(everything)))


def showing(everything, moment, cutoff):
    try:
        return scoreboard(BASKETBALL_RULES, everything, moment, cutoff=cutoff)
    except Illegal:
        return None


def teaching(everything, moment, cutoff):
    try:
        return remainder(BASKETBALL_RULES, everything, moment, cutoff=cutoff)
    except Illegal:
        return None


@given(st.data())
@settings(max_examples=150, deadline=None)
def test_moved_actions_never_change_what_was_derived_before_they_moved(data):
    everything = data.draw(moved_histories())
    times = sorted({a.available_at for a in everything})
    cutoff = data.draw(st.sampled_from(times)) + data.draw(st.sampled_from([-1, 0, 1])) * SECOND
    early = [a for a in everything if a.available_at <= cutoff]
    bounded = reduce(BASKETBALL_RULES, everything, cutoff=cutoff, strict=False)
    assert bounded == reduce(BASKETBALL_RULES, early, strict=False)
    # The accepted actions are one per name, and their order is the order of their places.
    accepted = current(everything, cutoff)
    assert len({a.key for a in accepted}) == len(accepted)
    assert [a.sequence for a in accepted] == sorted(a.sequence for a in accepted)
    marks = ["halftime", "end 3Q"]
    for moment in (*marks, "4Q 02:00", "end 4Q"):
        seen = showing(everything, moment, cutoff)
        assert seen == showing(early, moment, None)
        if seen is not None:
            # A score is dated no later than the cutoff, and holds at its own time.
            assert seen.at <= cutoff
            assert showing(everything, moment, seen.at) == seen
        expected = next(
            (m for t in times if t <= cutoff and (m := showing(everything, moment, t))), None
        )
        first = decision(BASKETBALL_RULES, everything, moment, until=cutoff)
        assert first == expected == decision(BASKETBALL_RULES, early, moment)
    # Read in one pass, version by version, what a game teaches is what it teaches from scratch.
    whole = timeline(BASKETBALL_RULES, everything, marks)
    assert [e for e in whole if e[0] <= cutoff] == timeline(BASKETBALL_RULES, early, marks)
    for t in times:
        in_force = next((e[1] for e in reversed(whole) if e[0] <= t), dict.fromkeys(marks))
        assert in_force == {m: teaching(everything, m, t) for m in marks}
    moments_hold(BASKETBALL_RULES, everything, marks, [cutoff, None])


@given(st.data())
@settings(max_examples=200, deadline=None)
def test_places_stay_where_they_can_and_always_follow_the_new_order(data):
    names = [f"n{i}" for i in range(data.draw(st.integers(0, 14)))]
    places = sorted(
        data.draw(
            st.lists(st.integers(1, 60), unique=True, min_size=len(names), max_size=len(names))
        )
    )
    held = dict(zip(names, places, strict=True))
    kept = data.draw(st.permutations([n for n in names if data.draw(st.booleans())]))
    order = list(kept)
    for extra in range(data.draw(st.integers(0, 5))):
        order.insert(data.draw(st.integers(0, len(order))), f"new{extra}")
    placed = arrange(held, order)
    assert list(placed) == order
    assert all(a < b for a, b in zip(placed.values(), list(placed.values())[1:], strict=False))
    assert all(type(p) is int and p > 0 for p in placed.values())
    # Arranging the result again changes nothing.
    assert arrange(placed, order) == placed
    if list(kept) == sorted(kept, key=names.index) and len(order) == len(kept):
        # Nothing new and nothing moved: every place is kept.
        assert placed == {name: held[name] for name in order}


def test_places_are_kept_through_insertions_moves_and_removals():
    first = arrange({}, ["a", "b", "c", "d"])
    assert first == {n: GAP_BETWEEN * (i + 1) for i, n in enumerate("abcd")}
    # An insertion takes a free place between its neighbours and moves nobody.
    grown = arrange(first, ["a", "b", "x", "c", "d", "e"])
    assert {n: grown[n] for n in "abcd"} == first
    assert first["b"] < grown["x"] < first["c"] and grown["e"] == first["d"] + GAP_BETWEEN
    # A removal moves nobody. One play moved gets one new place.
    assert arrange(grown, ["a", "x", "c", "d", "e"]) == {n: grown[n] for n in "axcde"}
    moved = arrange(grown, ["b", "x", "c", "a", "d", "e"])
    assert [n for n in moved if moved[n] != grown[n]] == ["a"]
    assert grown["c"] < moved["a"] < grown["d"]
    # With no room left between two neighbours everything is renumbered.
    tight = arrange({"a": 5, "b": 6}, ["a", "x", "b"])
    assert tight == {"a": GAP_BETWEEN, "x": 2 * GAP_BETWEEN, "b": 3 * GAP_BETWEEN}
    with pytest.raises(ValueError, match="appears twice"):
        arrange({}, ["a", "a"])


def test_a_snapshot_is_reconciled_into_insertions_corrections_moves_and_withdrawals(tmp_path):
    rows = rows_of()
    clock = iter(T + timedelta(days=30) + n * SECOND for n in range(100))
    with Ledger(tmp_path / "intake.sqlite") as db:
        intake = Intake(db, SCOPE, "feed", clock=lambda: next(clock))
        first = intake.take("g1", shown(GAME, rows[:6]), received=T)
        assert isinstance(first, Taken) and (first.status, first.inserted, first.changed) == (
            "taken",
            6,
            6,
        )
        stored = [Action.of(f) for f in db.view(SCOPE).changes(T, kind="action")]
        assert [(a.key, a.sequence) for a in stored] == [
            (r["id"], GAP_BETWEEN * (i + 1))
            for i, r in sorted(enumerate(rows[:6]), key=lambda pair: pair[1]["id"])
        ]
        assert bare(current(stored)) == bare(shown(GAME, rows[:6]))
        # The same snapshot again changes nothing, at the same time or from an earlier one.
        again = intake.take("g1", shown(GAME, rows[:6]), received=T)
        assert (again.status, again.watermark, again.changed) == ("repeat", first.watermark, 0)
        assert again.digest == first.digest
        # Shown unchanged at a later time, it is recorded as seen then and changes no action.
        seen = intake.take("g1", shown(GAME, rows[:6]), received=T + STEP)
        assert (seen.status, seen.unchanged, seen.changed) == ("taken", 6, 0)
        assert seen.watermark == first.watermark + 1
        # A later snapshot: four more plays, one corrected, two swapped, one dropped.
        second = [dict(r) for r in rows[:10]]
        second[1]["points"] = 3
        second[2], second[3] = second[3], second[2]
        del second[4]
        took = intake.take("g1", shown(GAME, second), received=T + 2 * STEP)
        assert (took.inserted, took.corrected, took.moved, took.withdrawn, took.unchanged) == (
            4,
            1,
            1,
            1,
            3,
        )
        versions = [Action.of(f) for f in db.view(SCOPE).changes(T + GAP, kind="action")]
        assert bare(current(versions)) == bare(shown(GAME, second))
        assert bare(current(versions, cutoff=T + STEP)) == bare(shown(GAME, rows[:6]))
        by_name = defaultdict(list)
        for version in versions:
            by_name[version.key].append(version)
        assert [v.revision for v in by_name["1x0"]] == [1, 2]
        assert [v.withdrawn for v in by_name["e1"]] == [False, True]
        # Only the moved play changed its place.
        assert len(by_name["1x2"]) + len(by_name["1x1"]) == 3
        # The dropped play comes back: a third revision under the same name.
        back = intake.take("g1", shown(GAME, rows[:10]), received=T + 3 * STEP)
        assert (back.inserted, back.corrected + back.moved, back.withdrawn) == (1, 2, 0)
        versions = [Action.of(f) for f in db.view(SCOPE).changes(T + GAP, kind="action")]
        assert [v.revision for v in versions if v.key == "e1"] == [1, 2, 3]
        assert bare(current(versions)) == bare(shown(GAME, rows[:10]))
        # An older snapshot is passed over, and so is a restart from the beginning.
        stale = intake.take("g1", shown(GAME, rows[:6]), received=T + STEP)
        assert (stale.status, stale.changed, stale.watermark) == ("stale", 0, back.watermark)
        fresh = Intake(db, SCOPE, "feed")
        for at, part in ((T, rows[:6]), (T + STEP, rows[:6]), (T + 3 * STEP, rows[:10])):
            assert fresh.take("g1", shown(GAME, part), received=at).status in ("stale", "repeat")
        assert db.watermark == back.watermark
        with pytest.raises(Conflict, match="two different snapshots of g1"):
            fresh.take("g1", shown(GAME, rows[:9]), received=T + 3 * STEP)
        # A page of a longer list withdraws nothing.
        page = intake.take("g1", shown(GAME, rows[:3]), received=T + 4 * STEP, complete=False)
        assert (page.withdrawn, page.unchanged) == (0, 3)
        # Every snapshot taken is on record, with its three times kept apart.
        trail = intake.taken("g1")
        assert [row["received"] for row in trail] == [T + n * STEP for n in range(5)]
        assert trail[2]["withdrawn"] == 1 and trail[0]["digest"] == first.digest
        assert all(row["processed"] > T + timedelta(days=1) for row in trail)
        made = db._db.execute("SELECT provenance FROM batches ORDER BY id").fetchall()
        note = parse_json(made[0][0])
        assert note["writer"] == WRITER and note["received_at"] == stamp(T)
        assert note["processed_at"] == stamp(T + timedelta(days=30))
        stamped = shown(GAME, rows[:11], effective_at=T - GAP)
        intake.take("g1", stamped, received=T + 5 * STEP, provenance={"url": "x"})
        latest = [f for f in db.view(SCOPE).changes(T + GAP) if f.kind == "action"][-1]
        assert (latest.received_at, latest.effective_at, latest.ready_at) == (
            T + 5 * STEP,
            T - GAP,
            None,
        )
        assert latest.basis == "recorded" and latest.available_at == T + 5 * STEP
        assert (
            parse_json(
                db._db.execute(
                    "SELECT provenance FROM batches ORDER BY id DESC LIMIT 1"
                ).fetchone()[0]
            )["url"]
            == "x"
        )
        cursor = [f for f in db.view(SCOPE).changes(T + GAP) if f.kind == CURSOR]
        assert [f.revision for f in cursor] == [1, 2, 3, 4, 5, 6]


def test_an_intake_refuses_what_it_cannot_take_and_any_ledger_not_its_own(tmp_path):
    rows = rows_of()
    with Ledger(tmp_path / "other.sqlite") as other:
        other.append(facts(game()))
        with pytest.raises(ValueError, match="holds a batch .* that no intake wrote"):
            Intake(other, SCOPE, "feed")
    with Ledger(tmp_path / "own.sqlite") as db:
        intake = Intake(db, SCOPE, "feed")
        with pytest.raises(ValueError, match="need keys"):
            intake.take("g1", game(), received=T)
        with pytest.raises(ValueError, match="g1 is not nba 2027 g2"):
            intake.take("g2", shown(GAME, rows), received=T)
        with pytest.raises(ValueError, match="a key appears twice"):
            intake.take("g1", shown(GAME, [rows[0], rows[0]]), received=T)
        with pytest.raises(ValueError, match="Leave out what the source dropped"):
            intake.take("g1", [edit(shown(GAME, rows)[0], withdrawn=True)], received=T)
        with pytest.raises(ValueError, match="expected timestamp"):
            intake.take("g1", shown(GAME, rows), received=None)
        # A refused snapshot leaves nothing behind.
        assert db.watermark == 0
        intake.take("g1", shown(GAME, rows), received=T)
        # Another writer's batch, arriving later, stops the intake before it writes again.
        db.append(facts(game(event=key("zz"))))
        with pytest.raises(ValueError, match="no intake wrote"):
            intake.take("g1", shown(GAME, rows), received=T + STEP)
        assert db.watermark == 2


def test_a_write_that_is_rolled_back_never_counts_as_a_batch_checked(tmp_path):
    rows = rows_of()
    with Ledger(tmp_path / "own.sqlite") as db:
        intake = Intake(db, SCOPE, "feed")
        assert intake.take("g1", shown(GAME, rows[:6]), received=T).watermark == 1
        # The same snapshot again is rolled back: its batch number was never used.
        assert intake.take("g1", shown(GAME, rows[:6]), received=T).status == "repeat"
        assert intake.take("g1", shown(GAME, rows[:5]), received=T - STEP).status == "stale"
        # So is a snapshot refused part way through its write.
        with pytest.raises(ValueError, match="does not say where"):
            intake.take("g1", shown(GAME, rows[8:9]), received=T + STEP, complete=False)
        assert db.watermark == 1
        # Another writer then takes that number. The intake open since before still refuses.
        db.append(facts(game(event=key("zz"))))
        assert db.watermark == 2
        for attempt in range(2):
            with pytest.raises(ValueError, match=r"holds a batch \(2\) that no intake wrote"):
                intake.take("g1", shown(GAME, rows[:7]), received=T + (2 + attempt) * STEP)
        assert db.watermark == 2
        with pytest.raises(ValueError, match="no intake wrote"):
            Intake(db, SCOPE, "feed")
    # Two intakes on one ledger of their own keep taking in turn.
    with Ledger(tmp_path / "pair.sqlite") as db:
        one, two = Intake(db, SCOPE, "feed"), Intake(db, SCOPE, "other")
        for n in range(4):
            taker = (one, two)[n % 2]
            assert taker.take(
                "g1", shown(GAME, rows[: 3 + n]), received=T + n * STEP
            ).watermark == (n + 1)
            assert taker.take("g1", shown(GAME, rows[: 3 + n]), received=T + n * STEP).status == (
                "repeat"
            )


def stored_order(db, until):
    """The event's live actions as the ledger orders them, with their places."""
    stored = [Action.of(f) for f in db.view(SCOPE).changes(until, kind="action")]
    live = current(stored)
    return stored, [a.key for a in live], [a.sequence for a in live]


def test_a_page_places_what_is_new_among_what_it_leaves_out_or_is_refused(tmp_path):
    rows = rows_of()
    whole = shown(GAME, rows)
    with Ledger(tmp_path / "pages.sqlite") as db:
        intake = Intake(db, SCOPE, "feed")
        intake.take("g1", whole[:2], received=T)
        # The next two plays alone do not say where they go: before, between or after.
        with pytest.raises(ValueError, match="g1: a page does not say where '1x1' goes"):
            intake.take("g1", whole[2:4], received=T + STEP, complete=False)
        assert db.watermark == 1
        # Named as following the last play held, they are placed after it.
        page = intake.take("g1", whole[2:4], received=T + STEP, complete=False, after="1x0")
        assert (page.inserted, page.moved, page.withdrawn) == (2, 0, 0)
        stored, names, places = stored_order(db, T + STEP)
        assert names == [r["id"] for r in rows[:4]]
        assert places == [GAP_BETWEEN * n for n in (1, 2, 3, 4)]
        state = reduce(BASKETBALL_RULES, stored)
        assert (state.home, state.away, state.skipped) == (3, 3, 0)
        # A page that shows the last play held says the same with no other word.
        over = intake.take("g1", whole[3:6], received=T + 2 * STEP, complete=False)
        assert (over.unchanged, over.inserted) == (1, 2)
        # A page of the middle says where its new play goes by the neighbours it shows.
        extra = edit(whole[2], key="late", sequence=25, points=1)
        seen = [whole[1], extra, whole[2]]
        mid = intake.take("g1", seen, received=T + 3 * STEP, complete=False)
        assert (mid.inserted, mid.unchanged, mid.moved) == (1, 2, 0)
        stored, names, places = stored_order(db, T + 3 * STEP)
        assert names == ["s1", "1x0", "late", "1x1", "1x2", "e1", "s2"]
        assert len(set(places)) == len(places) and places == sorted(places)
        assert reduce(BASKETBALL_RULES, stored).away == 4
        # The same page again changes nothing. With another word on its place it is another.
        again = intake.take("g1", seen, received=T + 3 * STEP, complete=False)
        assert again.status == "repeat"
        with pytest.raises(Conflict, match="two different snapshots"):
            intake.take("g1", seen, received=T + 3 * STEP, complete=False, after="s1")
        # Refused: a new play between neighbours that have others between them, one before
        # a neighbour that is not first, one after a neighbour that is not last, a place
        # named for a complete snapshot, and a place named by a play not held or shown.
        new = edit(whole[2], key="new", sequence=15)
        for page, how in (
            ([whole[0], new, whole[3]], {}),
            ([new, whole[3]], {}),
            ([whole[3], edit(new, sequence=45)], {}),
            ([new], {"after": "1x0"}),
        ):
            with pytest.raises(ValueError, match="does not say where 'new' goes"):
                intake.take("g1", page, received=T + 4 * STEP, complete=False, **how)
        with pytest.raises(ValueError, match="after places a page"):
            intake.take("g1", whole, received=T + 4 * STEP, after="s1")
        for name, page in (("nope", [new]), ("s1", [whole[0], new])):
            with pytest.raises(ValueError, match="must be a held action that the page leaves"):
                intake.take("g1", page, received=T + 4 * STEP, complete=False, after=name)
        # A play moved within a page takes a place among the neighbours shown.
        swapped = [whole[1], edit(whole[2], sequence=22), extra]
        moved = intake.take("g1", swapped, received=T + 4 * STEP, complete=False)
        assert (moved.moved, moved.corrected, moved.inserted) == (1, 0, 0)
        assert stored_order(db, T + 4 * STEP)[1][:5] == ["s1", "1x0", "1x1", "late", "1x2"]
        assert intake.taken("g1")[1]["after"] == "1x0" and "after" not in intake.taken("g1")[2]
    # With no free place between two neighbours a page renumbers what it left out as well,
    # and no two plays ever share a place.
    with Ledger(tmp_path / "tight.sqlite") as db:
        intake = Intake(db, SCOPE, "feed")
        intake.take("g1", whole[:5], received=T)
        names = [r["id"] for r in rows[:5]]
        at, follows = T, whole[2]
        for n in range(14):
            at += STEP
            # Each new play goes between the first score and the play that followed it.
            squeezed = edit(whole[2], key=f"in{n}", sequence=25, points=1)
            taken = intake.take("g1", [whole[1], squeezed, follows], received=at, complete=False)
            follows = edit(squeezed, sequence=30)
            names.insert(2, f"in{n}")
            stored, order, places = stored_order(db, at)
            assert order == names and len(set(places)) == len(places)
            assert taken.inserted == 1
        # The renumbering moved more plays than the page showed: those it left out as well.
        assert max(t["moved"] for t in intake.taken("g1")) > 3
        state = reduce(BASKETBALL_RULES, stored)
        assert (state.home, state.away, state.skipped) == (3, 3 + 14, 0)


@given(st.data())
@settings(max_examples=200, deadline=None)
def test_a_page_never_puts_two_actions_in_one_place(data):
    count = data.draw(st.integers(0, 12))
    names = [f"n{i}" for i in range(count)]
    tight = data.draw(st.booleans())
    places = sorted(
        data.draw(
            st.lists(
                st.integers(1, 24 if tight else 4000), unique=True, min_size=count, max_size=count
            )
        )
    )
    held = dict(zip(names, places, strict=True))
    # The source's list now: what is held, with new plays put in anywhere.
    target = list(names)
    for extra in range(data.draw(st.integers(0, 5))):
        target.insert(data.draw(st.integers(0, len(target))), f"new{extra}")
    # A page is a run of that list.
    low = data.draw(st.integers(0, len(target)))
    high = data.draw(st.integers(low, len(target)))
    page = target[low:high]
    before = next((n for n in reversed(target[:low]) if n in held), None)
    after = before if data.draw(st.booleans()) else None
    try:
        placed = arrange(held, page, partial=True, after=after)
    except ValueError as error:
        assert "does not say where" in str(error)
        # Only a page with something new at an edge, next to plays it leaves out, is refused.
        edges = [page[0], page[-1]] if page else []
        assert any(n not in held for n in edges)
        opened = page[0] not in held and after is None and before is not None
        closed = page[-1] not in held and any(n in held for n in target[high:])
        assert opened or closed
        return
    merged = {**held, **placed}
    assert set(placed) >= set(page) and set(merged) == set(held) | set(page)
    assert len(set(merged.values())) == len(merged)
    assert all(type(p) is int and p > 0 for p in merged.values())
    # Every play stands where the source's list has it, the ones left out included.
    line = sorted(merged, key=merged.get)
    assert line == [n for n in target if n in merged]
    if set(placed) == set(page) and set(held) - set(page):
        # Nothing renumbered: what the page left out, and what it showed unchanged, stay.
        # A page that shows everything may renumber it all and still place only its own.
        assert all(placed[n] == held[n] for n in page if n in held)
    # Arranging the same page again changes nothing.
    assert arrange(merged, page, partial=True, after=after) == {n: merged[n] for n in page}


@given(st.data())
@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.large_base_example])
def test_a_list_taken_in_pages_is_the_list_taken_whole(data):
    rows = rows_of()
    whole = shown(GAME, rows)
    with Shop() as shop:
        paged, full = Intake(quick(shop), SCOPE, "feed"), Intake(quick(shop), SCOPE, "feed")
        at, known = T, 0
        while known < len(whole):
            at += STEP
            grown = min(len(whole), known + data.draw(st.integers(1, 6)))
            # The source's list has grown. Take the new end of it as a page that reaches
            # back to the last play held, or names it, and now and then an earlier page.
            back = data.draw(st.integers(0, known)) if data.draw(st.booleans()) else known
            if back == known and known and data.draw(st.booleans()):
                how = {"after": whole[known - 1].key}
            else:
                back, how = max(0, min(back, known - 1)), {}
            taken = paged.take("g1", whole[back:grown], received=at, complete=False, **how)
            assert (taken.inserted, taken.moved, taken.corrected) == (grown - known, 0, 0)
            full.take("g1", whole[:grown], received=at)
            known = grown
            for cutoff in (at, T + STEP):
                seen = [
                    [Action.of(f) for f in i.ledger.view(SCOPE).changes(cutoff, kind="action")]
                    for i in (paged, full)
                ]
                assert bare(current(seen[0])) == bare(current(seen[1]))
                states = [reduce(BASKETBALL_RULES, s, strict=False) for s in seen]
                assert plain(states[0]) == plain(states[1]) and states[0].skipped == 0


def test_an_espn_play_list_is_keyed_by_the_source_and_taken_snapshot_by_snapshot(tmp_path):
    plays = [
        espn(4, "Jumpball", 1, "12:00", 0, team="18"),
        espn(9, "Jump Shot", 1, "11:40", 20, team="18", value=2, shot=True),
        espn(7, "Jump Shot", 1, "11:10", 50, team="5", shot=True),
        espn(15, "End Period", 1, "0:00", 700),
        espn(16, "Jump Shot", 2, "11:00", 800, team="5", value=3, shot=True),
        espn(17, "End Period", 2, "0:00", 1500),
    ]
    event = EventKey("basketball", "nba", "2027", "g1")
    keyed = espn_basketball(summary(plays), event, keys=True)
    assert [a.key for a in keyed] == [
        "period_start-1",
        "40184",
        "40189",
        "40187",
        "401815",
        "period_start-2",
        "401816",
        "401817",
    ]
    assert all(a.key is None for a in espn_basketball(summary(plays), event))
    with Ledger(tmp_path / "espn.sqlite") as db:
        intake = Intake(db, SCOPE, "espn")
        assert (
            intake.take(
                "g1", espn_basketball(summary(plays[:3]), event, keys=True), received=T
            ).inserted
            == 4
        )
        # The source rewrites one play, drops another and goes on.
        changed = [dict(p) for p in plays]
        changed[1] = espn(9, "Jump Shot", 1, "11:40", 20, team="18", value=3, shot=True)
        del changed[2]
        took = intake.take(
            "g1", espn_basketball(summary(changed), event, keys=True), received=T + STEP
        )
        assert (took.inserted, took.corrected, took.withdrawn, took.moved) == (4, 1, 1, 0)
        held = [Action.of(f) for f in db.view(SCOPE).changes(T + GAP, kind="action")]
        assert reduce(BASKETBALL_RULES, held).home == 3
        assert reduce(BASKETBALL_RULES, held, cutoff=T).home == 2
        # Each play keeps the source's own time, apart from when it was received.
        assert {a.effective_at for a in current(held)} >= {T + 20 * SECOND, T + 800 * SECOND}
        assert {a.available_at for a in held} == {T, T + STEP}


def unreadable_key(name, subject, revision, at):
    return Fact(
        scope=SCOPE,
        event_id=name,
        source="feed",
        kind="action",
        subject=f"key:{subject}",
        revision=revision,
        value={"kind": "bogus", "sequence": 45},
        received_at=at,
    )


def test_an_unreadable_action_is_read_again_once_a_correction_arrives():
    first = shown(key("a0"), rows_of(), available_at=T - 2 * GAP)
    second = shown(key("a1"), rows_of(), available_at=T - GAP)
    tonight = [edit(a, available_at=T + i * STEP) for i, a in enumerate(shown(GAME, rows_of()))]
    half, end = tonight[8].available_at, tonight[-1].available_at
    # The source garbles a second-quarter play of tonight's game, then mends it.
    start = tonight[6].available_at
    bad = unreadable_key("g1", "2x0", 2, start)
    mended = edit(tonight[6], points=3, revision=3, available_at=tonight[11].available_at)
    stored = facts(first, second, tonight)
    with Shop() as shop:
        clean = shop.build([*stored, mended.fact("feed")])
        never = shop.build([*stored, bad])
        healed = shop.build([*stored, bad, mended.fact("feed")])
        event = healed.event("nba", "g1")
        # Before the garbled play, and after the mended one, the game reads as it should.
        assert event.state(as_of=start - SECOND) == clean.event("nba", "g1").state(
            as_of=start - SECOND
        )
        for when in (start, half, mended.available_at - SECOND):
            with pytest.raises(ValueError, match="until a correction to that action arrives"):
                event.state(as_of=when)
        for when in (mended.available_at, end):
            assert event.state(as_of=when) == clean.event("nba", "g1").state(as_of=when)
            assert bare(event.actions(as_of=when)) == bare(
                clean.event("nba", "g1").actions(as_of=when)
            )
        # What arrived while the game could not be read counts from when it could be.
        waited = [a for a in event.actions(as_of=end) if a.key in ("2x1", "e2", "s3", "3x0")]
        assert {a.available_at for a in waited} == {mended.available_at}
        assert event.actions(as_of=end)[1].available_at == tonight[1].available_at
        # Halftime arrived while the game could not be read, so it is first shown when it
        # could be: at the correction, and with the corrected score.
        assert key("g1") not in healed.events("nba", "halftime", until=mended.available_at - SECOND)
        future = event.forecast("halftime")
        assert future.provenance.as_of == mended.available_at
        assert future.provenance.inputs == {"elapsed": 1440.0, "home": 6, "away": 6}
        assert clean.event("nba", "g1").forecast("halftime").provenance.as_of == half
        # Three quarters ended after the correction and is read as in the clean ledger.
        assert event.forecast("end 3Q").forecast_id == (
            clean.event("nba", "g1").forecast("end 3Q").forecast_id
        )
        assert healed.learned("nba") == clean.learned("nba") == {"games": 3, "skipped": {}}
        assert never.learned("nba") == {"games": 2, "skipped": {}}
        assert healed.history("nba").games == clean.history("nba").games
        # While it stood, every reading is the one a ledger without the correction gives.
        for when in (start, half, mended.available_at - SECOND):
            assert reading(healed, "nba", when, moments=MARKS, questions=ASK) == reading(
                never, "nba", when, moments=MARKS, questions=ASK
            )
            temporal_invariance(
                shop.build,
                [*stored, bad, mended.fact("feed")],
                when,
                key="nba",
                moments=MARKS,
                questions=ASK,
            )
        report = healed.audit("nba")
        assert report.flagged("unread") == ["g1"]
        assert f"read again from {stamp(mended.available_at)}" in report.findings["unread"]["g1"]
        assert "read again" not in healed.audit("nba", until=half).findings["unread"]["g1"]
        assert "read again" not in never.audit("nba").findings["unread"]["g1"]
        assert healed.history("nba", until=half).origin[0]["unread"] == ["g1"]
        assert healed.history("nba").origin[0]["unread"] == []
        # A withdrawal of the garbled play mends the game as well.
        dropped = edit(tonight[6], revision=3, withdrawn=True, available_at=end + STEP)
        gone = shop.build([*stored, bad, dropped.fact("feed")])
        assert gone.event("nba", "g1").state(as_of=end + STEP).away == 8
        with pytest.raises(ValueError, match="cannot read"):
            gone.event("nba", "g1").state(as_of=end)


def polled(draw, event, start):
    """One game as a source shows it over time: a list that grows and is rewritten.

    The source may show the same list twice, correct a play in place, swap
    two plays, drop one for a single poll or for good, bring one back, and
    give a play a new name. Polls go on after the game, into later games.
    """
    periods = []
    for _ in range(4):
        clocks = sorted(draw(st.lists(st.integers(1, 719), max_size=3, unique=True)), reverse=True)
        periods.append(
            [(draw(st.sampled_from(["home", "away"])), draw(st.integers(1, 3)), c) for c in clocks]
        )
    lead = sum(p if side == "home" else -p for scores in periods for side, p, _ in scores)
    if lead == 0:
        periods.append([("home", 2, 100)])
    rows = rows_of(periods)
    # How far the list has grown at each poll during play, then polls after the game.
    counts, count = [], 0
    for step in draw(st.lists(st.integers(0, 6), max_size=8)):
        count = min(len(rows), count + step)
        counts.append(count)
    times = list(range(len(counts)))
    if draw(st.booleans()) or not any(counts):
        counts.append(len(rows))
        times.append(len(times))
        for gap in sorted(draw(st.lists(st.integers(1, 60), max_size=3, unique=True))):
            counts.append(len(rows))
            times.append(times[-1] + gap)
    fixed, gone, renamed, swaps = {}, set(), {}, []
    snapshots = []
    for tick, count in zip(times, counts, strict=True):
        if count == 0:
            continue
        missing = None
        change = draw(
            st.sampled_from(["none", "none", "fix", "drop", "back", "name", "swap", "miss"])
        )
        target = draw(st.integers(0, count - 1))
        name = rows[target]["id"]
        if change == "fix" and rows[target]["kind"] == "score":
            fixed[name] = draw(st.integers(1, 3))
        elif change == "drop":
            gone.add(name)
        elif change == "back" and gone:
            gone.discard(draw(st.sampled_from(sorted(gone))))
        elif change == "name":
            renamed[name] = f"{name}-{len(snapshots)}"
        elif change == "swap" and target + 1 < count:
            swaps.append(target)
        elif change == "miss":
            missing = name
        view = [dict(r) for r in rows[:count]]
        for i in swaps:
            if i + 1 < len(view):
                view[i], view[i + 1] = view[i + 1], view[i]
        view = [r for r in view if r["id"] not in gone and r["id"] != missing]
        for r in view:
            if r["id"] in fixed:
                r["points"] = fixed[r["id"]]
            r["id"] = renamed.get(r["id"], r["id"])
        snapshots.append((start + tick * STEP, view))
    return event, snapshots


def told_alike(found):
    """A reading without the names that depend on how its facts are stored."""
    if isinstance(found, dict):
        return {
            k: told_alike(v)
            for k, v in found.items()
            if k not in ("forecast_id", "snapshot_id", "upstream_forecast_id")
        }
    if isinstance(found, (list, tuple)):
        return [told_alike(v) for v in found]
    return found


def quick(shop):
    """A test ledger that does not wait for the disk after every snapshot."""
    db = shop.ledger()
    db._db.execute("PRAGMA synchronous=OFF")
    return db


@given(st.data())
@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.large_base_example])
def test_incremental_intake_equals_rebuilding_everything_known_by_any_cutoff(data):
    feeds = [polled(data.draw, key(f"g{n}"), T + n * GAP) for n in range(3)]
    polls = sorted(
        ((at, event, rows) for event, snapshots in feeds for at, rows in snapshots),
        key=lambda poll: (poll[0], poll[1]),
    )
    times = sorted({at for at, _, _ in polls})
    cutoffs = [
        data.draw(st.sampled_from(times)) + data.draw(st.sampled_from([-1, 0, 1])) * SECOND
        for _ in range(3)
    ] + [times[-1]]
    with Shop() as shop:
        # One ledger, grown a snapshot at a time, with restarts and snapshots offered again.
        grown = quick(shop)
        intake = Intake(grown, SCOPE, "feed")
        for n, (at, event, rows) in enumerate(polls):
            taken = intake.take(event.event_id, shown(event, rows), received=at)
            assert taken.status == "taken"
            again = data.draw(st.integers(0, 5))
            if again == 0:
                intake = Intake(grown, SCOPE, "feed")
            elif again == 1:
                old_at, old_event, old_rows = polls[data.draw(st.integers(0, n))]
                mark = grown.watermark
                repeat = intake.take(
                    old_event.event_id, shown(old_event, old_rows), received=old_at
                )
                assert repeat.status in ("repeat", "stale") and grown.watermark == mark
        whole = shop.register(grown, tables())
        for cutoff in cutoffs:
            known = [(at, event, rows) for at, event, rows in polls if at <= cutoff]
            # Rebuilt from only what was known by then, by the same intake.
            again = quick(shop)
            fresh = Intake(again, SCOPE, "feed")
            for at, event, rows in known:
                fresh.take(event.event_id, shown(event, rows), received=at)
            rebuilt = shop.register(again, tables())
            # Rebuilt by a reader that knows nothing of keys or reconciliation.
            naive = shop.build(
                [
                    fact
                    for event, snapshots in feeds
                    for fact in by_position(event, [s for s in snapshots if s[0] <= cutoff])
                ]
            )
            read = dict(moments=MARKS, questions=ASK)
            seen = reading(whole, "nba", cutoff, **read)
            assert seen == reading(rebuilt, "nba", cutoff, **read)
            # A forecast ID names the stored facts too, so it is the same only for the same
            # way of storing them. What was forecast, when and from what is the same for both.
            assert told_alike(seen) == told_alike(reading(naive, "nba", cutoff, **read))
            for event, snapshots in feeds:
                state = whole.event("nba", event.event_id).state(as_of=cutoff)
                assert plain(state) == plain(naive.event("nba", event.event_id).state(as_of=cutoff))
                # And straight from the last snapshot received by then.
                latest = [rows for at, rows in snapshots if at <= cutoff]
                by_hand = (
                    reduce(BASKETBALL_RULES, shown(event, latest[-1]), strict=False)
                    if latest
                    else BASKETBALL_RULES.initial()
                )
                assert plain(state) == plain(by_hand)
                held = whole.event("nba", event.event_id).actions(as_of=cutoff)
                assert bare(held) == bare(shown(event, latest[-1]) if latest else [])
            told, other = whole.history("nba", until=cutoff), naive.history("nba", until=cutoff)
            assert (told.games, told.unfinished) == (other.games, other.unfinished)
            assert whole.coverage("nba", until=cutoff).moments == (
                naive.coverage("nba", until=cutoff).moments
            )


def recorded():
    """Stored summary responses by game, each with the receipt time its poll recorded."""
    found = defaultdict(list)
    for log in sorted(LIVE.glob("polls-*.jsonl")):
        with log.open() as lines:
            for line in lines:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                for request in row.get("requests", ()) if isinstance(row, dict) else ():
                    url = request.get("url", "")
                    if "summary?event=" in url and "sha256" in request and "received_at" in request:
                        path = LIVE / "raw" / f"{request['sha256']}.gz"
                        if path.exists():
                            found[url.split("event=")[1]].append(
                                (instant(request["received_at"]), path)
                            )
    return {event: sorted(polls) for event, polls in found.items()}


@pytest.mark.skipif(not (LIVE / "raw").is_dir(), reason="locally recorded summary responses")
def test_recorded_snapshots_are_taken_with_the_times_they_were_received(tmp_path):
    """Read the collector's stored responses and poll log. Nothing under ``.data`` is written."""
    games = recorded()
    if not games:
        pytest.skip("no recorded summary responses")
    polls = sorted((at, event, path) for event, found in games.items() for at, path in found)
    translated = {}

    def actions(event, path):
        if path not in translated:
            body = json.loads(gzip.decompress(path.read_bytes()))
            assert len({p["id"] for p in body["plays"]}) == len(body["plays"])
            name = EventKey("basketball", "nba", "2027", event)
            # Keyed for the intake, and by position alone for the independent check.
            translated[path] = (espn_basketball(body, name, keys=True), espn_basketball(body, name))
        return translated[path]

    totals = defaultdict(int)
    with Ledger(tmp_path / "recorded.sqlite") as db:
        intake = Intake(db, SCOPE, "espn")
        latest = {}
        for at, event, path in polls:
            keyed, positional = actions(event, path)
            took = intake.take(event, keyed, received=at, provenance={"sha256": path.stem})
            assert took.status == "taken"
            if event in latest:
                for name in ("inserted", "corrected", "moved", "withdrawn"):
                    totals[name] += getattr(took, name)
                totals["changed"] += bool(took.changed)
            if took.changed:
                # What the ledger holds at that receipt time is what the response showed.
                stored = current(
                    Action.of(f) for f in db.view(SCOPE).changes(at, kind="action", event_id=event)
                )
                assert bare(stored) == bare(positional), (event, at)
            latest[event] = positional
        # The source did correct plays between polls, under the names it first gave them.
        assert totals["changed"] and totals["corrected"]
        mark = db.watermark
        # Offered again from the beginning, after a restart, nothing is written.
        again = Intake(db, SCOPE, "espn")
        for at, event, path in polls:
            assert again.take(event, actions(event, path)[0], received=at).status != "taken"
        assert db.watermark == mark
        # Every receipt time in the ledger is one a poll recorded.
        last = polls[-1][0]
        times = {f.received_at for f in db.view(SCOPE).changes(last)}
        assert times <= {at for at, _, _ in polls} and len(times) > 1
        engine = Engine()
        engine.register(
            "nba",
            BASKETBALL,
            [tables()],
            view=db.view(SCOPE),
            source="espn",
            rules=BASKETBALL_RULES,
        )
        for event, positional in latest.items():
            final = reduce(BASKETBALL_RULES, positional, strict=False)
            assert plain(engine.event("nba", event).state(as_of=last)) == plain(final)
        past = engine.history("nba", until=last)
        assert len(past) + len(past.unfinished) == len(games)
        for told in past.games:
            final = reduce(BASKETBALL_RULES, latest[told.event.event_id], strict=False)
            assert told.final == (final.home, final.away)
