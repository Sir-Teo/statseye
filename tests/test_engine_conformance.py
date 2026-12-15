"""Conformance: later information never changes a bounded reading, and growth equals rebuild."""

from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

pytest.importorskip("numpy")
from hypothesis import given, settings
from hypothesis import strategies as st
from test_engine_adapters import FINALS, KICKOFF, LEAD, RULES, fixtures, soccer_fact
from test_forecasts import END, data, features, season

from statseye import Fact, Ledger, Scope
from statseye.core import instant, stamp
from statseye.engine import (
    BASKETBALL,
    SOCCER,
    Engine,
    FinishLive,
    GameState,
    NBAPregame,
    OnlineOutcome,
    Unsupported,
    adapters,
    home,
    result,
    total,
)
from statseye.engine.api import Game
from statseye.engine.conformance import (
    batch_replay,
    differences,
    incremental_replay,
    reading,
    temporal_invariance,
)
from statseye.engine.sports import decisions, reached
from statseye.finish import Finish

SCOPES = {season: Scope("soccer", "demo", season) for season in ("2025", "2026")}
STARTS = {"2025": KICKOFF - timedelta(days=364), "2026": KICKOFF}
CLUBS = ["ajax", "boca", "celtic", "derby"]
FAR = KICKOFF + timedelta(days=400)
HALF = SOCCER.checkpoint("halftime")
READ = dict(key="demo", moments=("pregame", "halftime"), questions=[result, home.wins()])
MINUTE = timedelta(minutes=1)


def fact(scope, event, kind, at, value, revision=1, **kw):
    return Fact(
        scope=scope,
        event_id=event,
        source="league",
        kind=kind,
        revision=revision,
        received_at=at,
        value=value,
        withdrawn=value is None,
        **kw,
    )


@st.composite
def match(draw, scope, event, base, week):
    """One match as the feed might report it, with the faults a real feed has."""
    sides = list(draw(st.permutations(CLUBS)))[:2]
    # Usually a week apart. Sometimes two matches share a start, so different
    # events carry identical timestamps.
    tip = base + timedelta(days=7 * draw(st.sampled_from([week, week, week, 0])))
    start = tip
    rows = [
        fact(
            scope,
            event,
            "schedule",
            tip - timedelta(days=3),
            {"status": "scheduled", "starts_at": stamp(tip), "participants": sides},
        )
    ]
    moved = draw(st.sampled_from([None, 45, 10]))
    # The decision 30 minutes before the first start stands unless the move came earlier.
    deadlines = [] if moved == 45 else [tip - LEAD]
    if moved:
        # Rescheduled before its pregame decision, or after it.
        start = tip + timedelta(days=1)
        deadlines.append(start - LEAD)
        rows.append(
            fact(
                scope,
                event,
                "schedule",
                tip - moved * MINUTE,
                {"status": "scheduled", "starts_at": stamp(start), "participants": sides},
                revision=2,
            )
        )
    half = draw(st.tuples(st.integers(0, 2), st.integers(0, 2)))
    added = draw(st.tuples(st.integers(0, 2), st.integers(0, 2)))
    final = (half[0] + added[0], half[1] + added[1])
    board = [(1200, (0, 0), 21), (2700, half, 47), (3000, half, 67), (3900, final, 82)]
    # Missing observations: any update may be absent, the halftime one included.
    shown = [row for row in board if draw(st.integers(0, 3))]
    void = draw(st.one_of(st.none(), st.none(), st.integers(0, len(shown))))
    times = [minute for _, _, minute in shown]
    if len(times) > 1 and draw(st.booleans()):
        # Out-of-order receipt: a higher revision arrives before a lower one.
        i = draw(st.integers(0, len(times) - 2))
        times[i], times[i + 1] = times[i + 1], times[i]
    revision = 0
    for i, ((elapsed, score, _), minute) in enumerate(zip(shown, times, strict=True)):
        if void == i:
            revision += 1
            rows.append(
                fact(scope, event, "game_state", start + (minute - 1) * MINUTE, None, revision)
            )
        revision += 1
        value = {"elapsed": elapsed, "score": dict(zip(sides, score, strict=True))}
        rows.append(fact(scope, event, "game_state", start + minute * MINUTE, value, revision))
    if void is not None and void == len(shown):
        rows.append(fact(scope, event, "game_state", start + 90 * MINUTE, None, revision + 1))
    release = None
    if draw(st.integers(0, 3)):
        done = start + timedelta(hours=2)
        points = dict(zip(sides, final, strict=True))
        rows.append(fact(scope, event, "result", done, {"points": points}, effective_at=start))
        release = (half[0] - half[1], added[0], added[1])
        late = draw(st.sampled_from([None, "corrected", "withdrawn", "both"]))
        if late in ("corrected", "both"):
            swapped = {"points": dict(zip(sides, final[::-1], strict=True))}
            after = done + timedelta(days=draw(st.integers(1, 20)))
            rows.append(fact(scope, event, "result", after, swapped, 2, effective_at=start))
        if late in ("withdrawn", "both"):
            after = done + timedelta(days=draw(st.integers(21, 30)))
            rows.append(fact(scope, event, "result", after, None, 3, effective_at=start))
    return rows, release, deadlines


@st.composite
def histories(draw):
    """Two seasons that reuse event IDs, in an arbitrary append order with duplicates."""
    facts, releases, deadlines = [], {}, {}
    for name, scope in SCOPES.items():
        for i in range(draw(st.integers(1, 2 if name == "2025" else 4))):
            rows, release, due = draw(match(scope, f"m{i}", STARTS[name], i))
            facts += rows
            deadlines[f"demo {name} m{i}"] = due
            if release:
                releases[name, f"m{i}"] = release
    facts = list(draw(st.permutations(facts)))
    facts += draw(st.lists(st.sampled_from(facts), max_size=3))
    return facts, releases, deadlines


def boundaries(facts):
    """Every instant where a reading can change: an arrival, or a pregame deadline."""
    deadlines = {
        instant(f.data["starts_at"]) - LEAD
        for f in facts
        if f.kind == "schedule" and not f.withdrawn and "starts_at" in f.data
    }
    return sorted({f.available_at for f in facts} | deadlines)


def moments(draw, facts):
    """A cutoff on, just before or just after something that happened."""
    # Latest first: Hypothesis favours the start of a list, and later moments have more
    # decided and released. The far end leaves nothing to arrive afterwards.
    at = draw(st.sampled_from([*reversed(boundaries(facts)), FAR]))
    return at + timedelta(seconds=draw(st.sampled_from([-1, 0, 0, 1])))


def expected(deadlines, cutoff):
    """Each event's pregame decision time at the cutoff, from the generator's own plan."""
    due = {e: [d for d in times if d <= cutoff] for e, times in deadlines.items()}
    return {e: stamp(max(times)) for e, times in due.items() if times}


def learn(finish, facts, releases):
    """Release each finished match to the halftime table when its first result arrived."""
    for f in facts:
        release = releases.get((f.scope.season, f.event_id))
        if f.kind == "result" and f.revision == 1 and release:
            lead, first, second = release
            finish.learn("halftime", [lead], [first], [second], released=f.available_at)


def register(db, finish):
    views = [db.view(scope) for scope in SCOPES.values()]
    ratings = OnlineOutcome.from_ledger(
        SOCCER, views, source="league", lead=LEAD, rules=RULES, until=FAR
    )
    engine = Engine()
    engine.register("demo", SOCCER, [ratings, finish], view=views[1], source="league")
    return engine


class Workshop:
    """Fresh ledgers in one temporary folder, closed together."""

    def __init__(self, releases=None):
        self.releases = releases or {}
        self.folder = TemporaryDirectory()
        self.open = []

    def ledger(self):
        db = Ledger(Path(self.folder.name) / f"{len(self.open)}.sqlite")
        self.open.append(db)
        return db

    def build(self, facts):
        db = self.ledger()
        if facts:
            db.append(facts)
        finish = FinishLive(SOCCER, {"halftime": Finish(6, 2, reflect=False)})
        learn(finish, dict.fromkeys(facts), self.releases)
        return register(db, finish)

    def __enter__(self):
        return self

    def __exit__(self, *error):
        for db in self.open:
            db.close()
        self.folder.cleanup()


@given(st.data())
@settings(max_examples=80, deadline=None)
def test_later_information_never_changes_a_bounded_reading(data):
    facts, releases, deadlines = data.draw(histories())
    cutoff = moments(data.draw, facts)
    with Workshop(releases) as shop:
        seen = temporal_invariance(shop.build, facts, cutoff, **READ)
        # One pass over every event finds what a pass per event finds.
        view = shop.open[-1].view(SCOPES["2026"])
        found = decisions(view, HALF, cutoff, source="league", sport=SOCCER)
        for event in {f.event_id for f in facts}:
            alone = reached(view, event, HALF, cutoff, source="league", sport=SOCCER)
            assert found.get(event) == alone
    for record in seen.values():
        for row in record["forecasts"].values():
            assert row is not None and row["as_of"] <= stamp(cutoff)
        assert set(record["scores"]["outcomes"]) <= {"released"}
    # Agreement alone would pass an adapter that never answers. Every match whose
    # deadline has passed must have its pregame forecast, issued at that deadline.
    issued = {event: row["as_of"] for event, row in seen["pregame"]["forecasts"].items()}
    assert issued == expected(deadlines, cutoff)


@given(st.data())
@settings(max_examples=25, deadline=None)
def test_a_grown_engine_reads_like_one_rebuilt_from_scratch(data):
    facts, releases, _ = data.draw(histories())
    cutoffs = [moments(data.draw, facts) for _ in range(data.draw(st.integers(2, 4)))]
    with Workshop(releases) as shop:
        db = shop.ledger()
        finish = FinishLive(SOCCER, {"halftime": Finish(6, 2, reflect=False)})

        def grow(new):
            if new:
                db.append(new)
            learn(finish, dict.fromkeys(new), releases)
            return register(db, finish)

        incremental_replay(grow, shop.build, facts, cutoffs, **READ)


RELEASES = st.lists(
    st.tuples(st.integers(0, 6), st.integers(-2, 2), st.integers(0, 3), st.integers(0, 3)),
    min_size=1,
    max_size=8,
)


STEPS = st.lists(st.one_of(st.just("learn"), st.integers(-1, 7)), max_size=20)


@given(st.permutations(range(8)), RELEASES, STEPS)
@settings(max_examples=150, deadline=None)
def test_in_play_tables_match_a_rebuild_in_any_order(order, releases, steps):
    """Learn and ask in any order. Each answer equals a table built fresh for its cutoff."""
    state = GameState(2700.0, 1, 0)
    grown = FinishLive(SOCCER, {"halftime": Finish(6, 2)})
    todo = [releases[i] for i in order if i < len(releases)]
    learned = []
    # After the scripted steps, learn whatever is left and ask about every hour again.
    for step in [*steps, *["learn"] * len(todo), *range(-1, 8)]:
        if step == "learn":
            if todo:
                learned.append(todo.pop())
                hour, lead, first, second = learned[-1]
                when = KICKOFF + timedelta(hours=hour)
                grown.learn("halftime", [lead], [first], [second], released=when)
            continue
        at = KICKOFF + timedelta(hours=step)
        scratch = FinishLive(SOCCER, {"halftime": Finish(6, 2)})
        for hour, lead, first, second in sorted(learned):
            when = KICKOFF + timedelta(hours=hour)
            if when <= at:
                scratch.learn("halftime", [lead], [first], [second], released=when)
        answers = []
        for model in (grown, scratch):
            try:
                future = model.forecast("m", checkpoint=HALF, state=state, at=at)
                answers.append((future.forecast_id, future.outcome()))
            except Unsupported:
                answers.append(None)
        assert answers[0] == answers[1]
    assert not todo


def test_the_frozen_nba_model_reads_the_same_from_a_cut_archive(ledger):
    for n in (2024, 2025, 2026):
        ledger.append(season(n))
    model, _ = data(ledger)
    rows = features(ledger)
    facts = [f for n in (2024, 2025, 2026) for f in season(n)]
    events = [str(i) for i in range(16)]
    with Workshop() as shop:

        def build(visible):
            db = shop.ledger()
            db.append(visible)
            engine = Engine()
            engine.register("nba", BASKETBALL, [NBAPregame.from_ledger(db, model, until=END)])
            return engine

        for i, offset, decided in ((0, -1, 0), (5, 0, 6), (11, 1, 12), (15, 3600 * 4, 16)):
            at = datetime.fromisoformat(rows[i]["cutoff"]) + timedelta(seconds=offset)
            seen = temporal_invariance(
                build,
                facts,
                at,
                key="nba",
                events=events,
                questions=[home.wins()],
                outcomes={},
            )
            issued = [row for row in seen["pregame"]["forecasts"].values() if row]
            assert len(issued) == decided
            assert seen["pregame"]["scores"]["pending"] == decided


def soccer(facts):
    """The fixed eight-match league, with halftime releases read from its results."""
    releases = {("2026", f"m{i}"): (min(h, 1), h - min(h, 1), a) for i, (h, a) in enumerate(FINALS)}
    return facts, releases


def test_every_decision_boundary_of_the_fixed_league_reads_the_same():
    facts, releases = soccer(list(fixtures()))
    deadlines = [KICKOFF + timedelta(days=7 * i) - LEAD for i in range(len(FINALS))]
    assert set(deadlines) <= set(boundaries(facts))
    with Workshop(releases) as shop:
        for i, deadline in enumerate(deadlines):
            for seconds, count in ((-1, i), (0, i + 1), (1, i + 1)):
                at = deadline + timedelta(seconds=seconds)
                seen = temporal_invariance(shop.build, facts, at, **READ)
                assert len(seen["pregame"]["forecasts"]) == count
                assert len(seen["pregame"]["replay"]) == count
        # Halftime is decided when the feed shows it, 47 minutes after each start.
        for i in range(1, len(FINALS)):
            shown = KICKOFF + timedelta(days=7 * i, minutes=47)
            for seconds, count in ((-1, i - 1), (0, i)):
                seen = temporal_invariance(
                    shop.build, facts, shown + timedelta(seconds=seconds), **READ
                )
                assert len(seen["halftime"]["forecasts"]) == count
                # A match just reaching halftime has no result yet. Earlier ones do.
                graded = count - (seconds == 0)
                scores = seen["halftime"]["scores"]
                assert scores["outcomes"] == ({"released": graded} if graded else {})
                assert scores["pending"] == count - graded


def test_the_checks_catch_a_replay_that_differs_from_single_forecasts(monkeypatch):
    facts, releases = soccer(list(fixtures()))
    cutoff = KICKOFF + timedelta(days=21, minutes=50)
    single, table = Game._at, adapters._Released.at

    def careless(self, checkpoint, at, state, decided=None, **how):
        """Only the replay of many events passes a decision in. Leak there and nowhere else."""
        if decided is None:
            return single(self, checkpoint, at, state, **how)
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(
                adapters._Released, "at", lambda self, cutoff, event=None: table(self, None, event)
            )
            return single(self, checkpoint, at, state, decided, **how)

    with Workshop(releases) as shop:
        honest = batch_replay(shop.build(facts), cutoff=cutoff, **READ)
        assert len(honest["halftime"]["replay"]) == 3
        monkeypatch.setattr(Game, "_at", careless)
        engine = shop.build(facts)
        # Asking about each event alone still looks right, in the cut ledger and the full one.
        alone = [e for e in engine.events("demo", "halftime", until=cutoff)]
        cut = shop.build([f for f in facts if f.available_at <= cutoff])
        assert reading(engine, "demo", cutoff, moments=["halftime"], events=alone) == reading(
            cut, "demo", cutoff, moments=["halftime"], events=alone
        )
        with pytest.raises(AssertionError, match="halftime replay and single forecasts disagree"):
            batch_replay(engine, cutoff=cutoff, **READ)
        with pytest.raises(AssertionError, match="replay and single forecasts disagree"):
            temporal_invariance(shop.build, facts, cutoff, **READ)
        with pytest.raises(ValueError, match="list the events itself"):
            batch_replay(engine, cutoff=cutoff, key="demo", events=alone)


def test_one_shot_iterables_are_read_once_and_shared():
    facts, releases = soccer(list(fixtures()))
    cutoff = KICKOFF + timedelta(days=21, minutes=50)
    with Workshop(releases) as shop:
        listed = temporal_invariance(shop.build, facts, cutoff, **READ)
        lazy = temporal_invariance(
            shop.build,
            iter(facts),
            cutoff,
            key="demo",
            moments=iter(["pregame", "halftime"]),
            questions=iter([result, home.wins()]),
        )
        assert lazy == listed and set(lazy) == {"pregame", "halftime"}
        events = [f"m{i}" for i in range(4)]
        named = temporal_invariance(
            shop.build, facts, cutoff, key="demo", moments=iter(["pregame"]), events=iter(events)
        )
        assert list(named["pregame"]["forecasts"]) == events
        grown = Workshop(releases)
        with grown:
            db = grown.ledger()
            finish = FinishLive(SOCCER, {"halftime": Finish(6, 2, reflect=False)})

            def grow(new):
                db.append(new)
                learn(finish, dict.fromkeys(new), releases)
                return register(db, finish)

            steps = incremental_replay(
                grow,
                grown.build,
                iter(facts),
                iter([cutoff, cutoff + timedelta(days=14)]),
                key="demo",
                moments=iter(["pregame", "halftime"]),
            )
        assert [len(step["halftime"]["forecasts"]) for step in steps] == [3, 5]


def test_the_checks_catch_a_table_that_ignores_its_cutoff(monkeypatch):
    facts, releases = soccer(list(fixtures()))
    cutoff = KICKOFF + timedelta(days=21, minutes=50)
    with Workshop(releases) as shop:
        honest = temporal_invariance(shop.build, facts, cutoff, **READ)
        assert len(honest["halftime"]["forecasts"]) == 3
        original = adapters._Released.at
        monkeypatch.setattr(
            adapters._Released, "at", lambda self, cutoff, event=None: original(self, None, event)
        )
        with pytest.raises(AssertionError, match="available after .* changed the reading"):
            temporal_invariance(shop.build, facts, cutoff, **READ)


def test_the_checks_catch_grading_on_a_result_released_later(monkeypatch):
    facts, releases = soccer(list(fixtures()))
    kickoff = KICKOFF + timedelta(days=21)
    with Workshop(releases) as shop:
        original = OnlineOutcome.outcome
        monkeypatch.setattr(
            OnlineOutcome, "outcome", lambda self, event, at=None: original(self, event)
        )
        with pytest.raises(AssertionError, match=r"\['scores'\]"):
            temporal_invariance(shop.build, facts, kickoff, **READ)
        monkeypatch.undo()
        seen = temporal_invariance(shop.build, facts, kickoff, **READ)
        assert seen["pregame"]["scores"]["outcomes"] == {"released": 3}
        assert seen["pregame"]["scores"]["pending"] == 1


def test_the_checks_catch_growth_that_rewrites_history():
    facts, releases = soccer(list(fixtures()))
    cutoffs = [KICKOFF + timedelta(days=7 * i, minutes=50) for i in (2, 4, 6)]
    with Workshop(releases) as shop:
        db = shop.ledger()
        honest = FinishLive(SOCCER, {"halftime": Finish(6, 2, reflect=False)})

        def grow(new, finish=honest, stamped=True):
            db.append(new)
            for f in new:
                release = releases.get((f.scope.season, f.event_id))
                if f.kind == "result" and release:
                    # A table stamped with one early release time forgets when it learned.
                    when = f.available_at if stamped else KICKOFF
                    finish.learn("halftime", *([v] for v in release), released=when)
            return register(db, finish)

        readings = incremental_replay(grow, shop.build, facts, cutoffs, **READ)
        assert [len(r["halftime"]["forecasts"]) for r in readings] == [2, 4, 6]
        assert readings[0]["halftime"]["scores"]["outcomes"] == {"released": 1}
    with Workshop(releases) as shop:
        db = shop.ledger()
        careless = FinishLive(SOCCER, {"halftime": Finish(6, 2, reflect=False)})
        with pytest.raises(AssertionError, match="disagree at|changed history"):
            incremental_replay(
                lambda new: grow(new, careless, stamped=False), shop.build, facts, cutoffs, **READ
            )


def test_differences_name_what_changed():
    first = {"a": [1, {"b": 0.5}], "c": None}
    assert differences(first, {"a": [1, {"b": 0.5}], "c": None}) == []
    assert differences(first, {"a": [1, {"b": 0.25}], "d": 2}) == [
        "reading['a'][1]['b']: 0.5 != 0.25",
        "reading['c'] exists only in the first",
        "reading['d'] exists only in the second",
    ]
    assert differences([1, 2], [1]) == ["reading: [1, 2] != [1]"]
    with Workshop() as shop:
        engine = shop.build(list(fixtures()))
        seen = reading(engine, "demo", FAR, events=["m0", "nobody"], questions=[total >= 2])
        assert seen["pregame"]["forecasts"]["nobody"] is None
        assert seen["pregame"]["forecasts"]["m0"]["answers"] == {
            (total >= 2).label: "unsupported: Unsupported"
        }
        assert soccer_fact("m0", "schedule", KICKOFF, None, 9, withdrawn=True).withdrawn
