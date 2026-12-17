"""Research held to an order: every way round it is tried, on invented games only."""

import json
import math
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from statseye.core import Fact, Scope, stamp
from statseye.engine import study as module
from statseye.engine.benchmark import Case, Row, Sampled, Span
from statseye.engine.chain import Chain, read
from statseye.engine.future import Unsupported
from statseye.engine.manifest import Manifest
from statseye.engine.study import (
    EARLIEST,
    Dataset,
    Decision,
    Endpoint,
    Entry,
    Feature,
    Plan,
    Register,
    Unit,
    admission,
    compare,
    demo,
    invented,
    main,
    wins_before,
)
from statseye.ledger import Ledger

SCOPE = Scope("basketball", "invented", "2030")
LATER = datetime(2031, 1, 1, tzinfo=UTC)


class Clock:
    def __init__(self, at=LATER):
        self.at = at

    def __call__(self):
        self.at += timedelta(minutes=1)
        return self.at


@pytest.fixture(scope="module")
def world():
    view, units, truth = invented()
    return view, units, truth, Dataset.build("games", view, units, [wins_before(0), wins_before(1)])


def planned(data, name="s", **how):
    body = dict(
        name=name, question="Is it better?", dataset=data.id,
        endpoints=(Endpoint("win", "new", "old"),), left_out="Counted.", not_shown="Much.",
    )  # fmt: skip
    return Plan(**{**body, **how})


NEW, OLD = Entry("new", "a candidate", "1"), Entry("old", "one chance for all", "1")


def entered(register, data, truth, name="s", published=None, **how):
    plan = planned(data, name, **how)
    register.seal(plan, data, published=published)
    register.enter(name, NEW, truth)
    register.enter(name, OLD, dict.fromkeys(truth, 0.57))
    return plan


# What was known.


def test_a_feature_sees_what_the_ledger_says_had_arrived(world):
    view, units, _, data = world
    for n in (0, 70, 313, 599):
        unit = data.units[n]
        team = data.sides[n][0]
        before = [
            f.data["score"] for f in view.at(unit.cutoff, kind="result") if team in f.data["score"]
        ]
        cell = data.rows[n][0]
        assert cell.records == len(before) + 1
        if len(before) < 3:
            assert cell.value is None and "fewer than 3" in cell.why
        else:
            assert cell.value == sum(s[team] == max(s.values()) for s in before) / len(before)
            assert cell.latest <= unit.cutoff
    assert not data.late() and not data.again(view)
    assert data.missing()["wins-first"] == {
        "fewer than 3 results had arrived": sum(r[0].value is None for r in data.rows)
    }


def test_what_comes_after_a_cutoff_changes_nothing_and_what_came_before_does():
    """Corrections, withdrawals and late news, against the ledger's own reading at each cutoff."""
    view, units, _ = invented(weeks=6)
    data = Dataset.build("g", view, units, [wins_before(0)])
    last = data.units[-1]
    ledger, n = view.ledger, data.units.index(last)
    team = data.sides[n][0]
    game = next(f for f in view.at(last.cutoff, kind="result") if team in f.data["score"])
    other = next(t for t in game.data["score"] if t != team)
    won = game.data["score"][team] > game.data["score"][other]
    turned = {team: 90 if won else 110, other: 100}
    said = dict(scope=SCOPE, event_id=game.event_id, source="invented", kind="result")
    ledger.append([Fact(revision=2, value={"score": turned}, received_at=last.cutoff + timedelta(seconds=1),
                        **said)])  # fmt: skip
    assert not data.again(ledger.view(SCOPE))
    ledger.append([Fact(revision=3, value={"score": turned}, received_at=last.cutoff, **said)])
    now = ledger.view(SCOPE)
    assert data.again(now) == [f"wins-first of {last.event}"]
    assert not data.again(ledger.view(SCOPE, watermark=view.watermark))
    ledger.append([Fact(revision=4, value=None, withdrawn=True, received_at=last.cutoff, **said)])
    cell = Dataset.build("g", ledger.view(SCOPE), [last], [wins_before(0)]).rows[0][0]
    assert cell.records == data.rows[n][0].records - 1
    made = Dataset.build("g", ledger.view(SCOPE), units, [wins_before(0)])
    known = module._Known(ledger.view(SCOPE), {"result", "schedule"}, last.cutoff)
    for unit in made.units[::7]:
        held = known.at(unit.cutoff)
        for kind in held:
            assert set(held[kind]) == set(ledger.view(SCOPE).at(unit.cutoff, kind=kind))


def test_a_feature_reads_only_what_it_says_and_holds_only_plain_values(world):
    view, units, _, _ = world

    def sneaky(reader, event):
        return len(reader.facts("result"))

    with pytest.raises(ValueError, match="reads schedule, and reads result"):
        Dataset.build("x", view, units[:2], [Feature("a", "b", ("schedule",), sneaky)])
    ledger = view.ledger

    def peeking(reader, event):
        return ledger.watermark

    with pytest.raises(ValueError, match="more than plain values"):
        Feature("a", "b", ("schedule",), peeking)

    def handed(reader, event, source=ledger):
        return 1

    with pytest.raises(ValueError, match="more than plain values"):
        Feature("a", "b", ("schedule",), handed)
    for bad in (None, math.nan, math.inf, [1], {"a": 1}):

        def made(reader, event, value=None):
            return bad  # noqa: B023

        feature = Feature("a", "b", ("schedule",), lambda r, e, bad=0: None)
        object.__setattr__(feature, "make", made)
        with pytest.raises(ValueError, match="plain value, or"):
            Dataset.build("x", view, units[:1], [feature])


def test_a_dataset_is_named_by_all_that_went_into_it(world, tmp_path):
    view, units, _, data = world
    build = lambda *a, **k: Dataset.build("games", view, *a, **k).id  # noqa: E731
    both = [wins_before(0), wins_before(1)]
    assert build(units, both) == build(list(reversed(units)), both) == data.id
    (tmp_path / "a").write_text("x")
    archive = Manifest.of("a", tmp_path, ["a"], source="here", covers="nothing")
    others = [
        build(units[1:], both), build(units, both[::-1]), build(units, [wins_before(0, 4), both[1]]),
        build(units, both, archives=[archive]),
        build([(units[0].event, units[0].cutoff - timedelta(hours=1)), *units[1:]], both),
    ]  # fmt: skip
    assert len({data.id, *others}) == 6
    for bad, why in (
        ([units[0], units[0]], "same name"), ([], "has units"),
        ([Unit("nobody", LATER)], "not on the schedule"),
        ([Unit(units[0].event, units[0].cutoff + timedelta(minutes=30))], "not before its start"),
        ([Unit(units[0].event, units[0].cutoff - timedelta(days=90))], "not on the schedule"),
    ):  # fmt: skip
        with pytest.raises(ValueError, match=why):
            build(bad, both)


# The order of things.


def test_the_steps_are_taken_once_and_in_order(world, tmp_path):
    view, _, truth, data = world
    register = Register(tmp_path, clock=Clock())
    with pytest.raises(Unsupported, match="no plan"):
        register.enter("s", NEW, truth)
    plan = planned(data)
    register.seal(plan, data)
    assert register.plan("s") == plan and register.plan("s").id == plan.id
    with pytest.raises(ValueError, match="name of its own"):
        register.seal(replace(plan, alpha=0.1), data)
    with pytest.raises(Unsupported, match="new, old must be entered"):
        register.open("s", view)
    register.enter("s", NEW, truth)
    with pytest.raises(ValueError, match="not entered again"):
        register.enter("s", NEW, truth)
    with pytest.raises(Unsupported, match="^old must be entered"):
        register.open("s", view)
    with pytest.raises(ValueError, match="compares new, old"):
        register.enter("s", Entry("third", "x", "1"), truth)
    with pytest.raises(Unsupported, match="not been opened"):
        admission(register, "s", data)
    register.enter("s", OLD, dict.fromkeys(truth, 0.57))
    found = register.open("s", view)
    assert register.open("s", view) == found and found.verdict == "holds"
    with pytest.raises(Unsupported, match="opened"):
        register.enter("s", OLD, truth)
    assert [x["step"] for x in register.log.lines] == [
        "sealed",
        "entered",
        "entered",
        "opened",
        "found",
    ]
    again = Register(tmp_path, clock=Clock(LATER + timedelta(days=1)))
    assert again.open("s", view) == found and str(again) == str(register)
    register.clock.at = LATER - timedelta(days=1)
    with pytest.raises(ValueError, match="behind the last step"):
        register.seal(planned(data, "t"), data)


def test_a_forecast_is_given_for_every_unit_by_one_that_could_not_know(world, tmp_path):
    _, _, truth, data = world
    register = Register(tmp_path, clock=Clock())
    register.seal(planned(data), data)
    one = next(iter(truth))
    for bad, why in (
        ({k: v for k, v in truth.items() if k != one}, f"1 units .* as {one}"),
        ({**truth, "w99-00": 0.5}, "unknown, as w99-00"),
        ({**truth, one: 1.2}, "no chance"), ({**truth, one: None}, "no chance"),
        ({**truth, one: True}, "no chance"), ({**truth, one: math.nan}, "no chance"),
    ):  # fmt: skip
        with pytest.raises(ValueError, match=why):
            register.enter("s", NEW, bad)
    first = data.units[0].cutoff
    with pytest.raises(ValueError, match="fitted past the first cutoff"):
        register.enter("s", replace(NEW, learned_until=first + timedelta(seconds=1)), truth)
    register.enter("s", replace(NEW, learned_until=first), truth)


def test_opening_is_on_record_before_anything_is_read(world, tmp_path, monkeypatch):
    view, _, truth, data = world
    register = Register(tmp_path, clock=Clock())
    entered(register, data, truth)

    def cut(*_):
        assert read(tmp_path / "register.jsonl")[0][-1]["step"] == "opened"
        raise KeyboardInterrupt

    monkeypatch.setattr(module, "_worked_out", cut)
    with pytest.raises(KeyboardInterrupt):
        register.open("s", view)
    monkeypatch.undo()
    with pytest.raises(Unsupported, match="opened"):
        register.enter("s", NEW, truth)
    # Finished from the records as they were then, though more have come since.
    whole = Register(tmp_path / "whole", clock=Clock())
    entered(whole, data, truth)
    right = whole.open("s", view)
    copy = Ledger(":memory:")
    copy.append([Fact.from_dict(f.to_dict()) for f in view.changes(LATER)],
                provenance={"simulated": True})  # fmt: skip
    game = next(f for f in copy.view(SCOPE).at(LATER, kind="result"))
    copy.append([Fact(scope=SCOPE, event_id=game.event_id, source="invented", kind="result", revision=2,
                      value={"score": {k: 200 - v for k, v in game.data["score"].items()}},
                      received_at=game.received_at)], provenance={"simulated": True})  # fmt: skip
    again = Register(tmp_path, clock=Clock(LATER + timedelta(days=1)))
    assert again.open("s", copy.view(SCOPE)) == right
    assert [x["step"] for x in again.log.lines].count("opened") == 1


# Real games stay closed.


def real(weeks=30):
    """The same invented games in a ledger that does not say so, as a real one would not."""
    view, units, truth = invented(weeks=weeks, first=datetime(2026, 9, 7, 18, tzinfo=UTC))
    ledger = Ledger(":memory:")
    ledger.append([Fact.from_dict(f.to_dict()) for f in view.changes(LATER)])
    return ledger.view(SCOPE), units, truth


def test_outcomes_of_real_games_are_closed_until_the_review_and_a_decision(tmp_path):
    view, units, truth = real()
    data = Dataset.build("g", view, units, [wins_before(0)])
    assert not data.made_up and EARLIEST == datetime(2027, 4, 12, tzinfo=UTC)
    clock = Clock(EARLIEST - timedelta(minutes=10))
    register = Register(tmp_path, clock=clock)
    for bad in (None, "abc", "A" * 40, "g" * 40):
        with pytest.raises(Unsupported, match="published"):
            register.seal(planned(data), data, published=bad)
    plan = entered(register, data, truth, published="a" * 40)
    yes = Decision("an owner", EARLIEST - timedelta(days=1), "open", plan.id, "a test")
    with pytest.raises(Unsupported, match="stay closed until 2027-04-12"):
        register.open("s", view, decision=yes)
    clock.at = EARLIEST
    for bad, why in (
        (None, "no decision"), (replace(yes, about="x"), "not to open"),
        (replace(yes, allows="admit"), "to admit"),
        (replace(yes, given=EARLIEST + timedelta(days=1)), "dated"),
    ):  # fmt: skip
        with pytest.raises(Unsupported, match=why):
            register.open("s", view, decision=bad)
    assert not register._steps("s", "opened")
    assert register.open("s", view, decision=yes).verdict == "holds"


def test_one_unmarked_batch_makes_games_real(tmp_path):
    view, units, truth = invented(weeks=20)
    data = Dataset.build("g", view, units, [wins_before(0)])
    register = Register(tmp_path, clock=Clock(EARLIEST - timedelta(days=9)))
    entered(register, data, truth)
    view.ledger.append([Fact(scope=SCOPE, event_id="other", source="espn", kind="result", revision=1,
                             value={"score": {}}, received_at=LATER)])  # fmt: skip
    with pytest.raises(Unsupported, match="stay closed"):
        register.open("s", view.ledger.view(SCOPE))
    assert not Dataset.build("g", view.ledger.view(SCOPE), units, [wins_before(0)]).made_up


# What is found.


def test_the_comparison_is_the_textbook_one_and_holds_as_often_as_it_says():
    from scipy import stats

    rng = np.random.default_rng(1)
    one, two = rng.random((2, 12))
    mean, low, high, better = compare(one, two, range(12), level=0.9)
    right = stats.ttest_1samp(one - two, 0).confidence_interval(0.9)
    assert (mean, low, high) == pytest.approx(((one - two).mean(), right.low, right.high))
    assert better == np.mean(one < two)
    # Every unit of a cluster told twice is nothing new.
    assert compare(np.repeat(one, 2), np.repeat(two, 2), np.repeat(range(12), 2), level=0.9)[
        :3
    ] == (pytest.approx((mean, low, high)))
    held = 0
    for _ in range(2000):
        gap = np.repeat(rng.normal(0, 1, 20), 15) + rng.normal(0, 1, 300)
        _, low, high, _ = compare(gap, np.zeros(300), np.repeat(range(20), 15), level=0.95)
        held += low <= 0 <= high
    assert abs(held / 2000 - 0.95) < 4 * math.sqrt(0.95 * 0.05 / 2000)


def test_a_result_is_worked_out_as_the_plan_says(world, tmp_path):
    view, _, truth, data = world
    register = Register(tmp_path, clock=Clock())
    won = {f.event_id: f.data["score"] for f in view.at(LATER, kind="result")}
    y = np.array(
        [
            won[u.event][s[0]] > won[u.event][s[1]]
            for u, s in zip(data.units, data.sides, strict=True)
        ]
    )
    p = np.array([truth[u.event] for u in data.units])
    weeks = [t.isocalendar()[:2] for t in data.starts]
    weeks = [f"{a}-{b:02}" for a, b in weeks]
    ends = (Endpoint("b", "new", "old"), Endpoint("l", "new", "old", "log"))
    entered(register, data, truth, endpoints=ends)
    found = register.open("s", view)
    brier, log = found.endpoints
    right = compare((p - y) ** 2, (0.57 - y) ** 2, weeks, level=0.975)
    assert (brier.difference, brier.low, brier.high, brier.better) == pytest.approx(right)
    assert brier.level == log.level == 0.975 and brier.clusters == 30 and brier.units == 600
    assert log.candidate == pytest.approx(-np.log(np.where(y, p, 1 - p)).mean())
    assert found.verdict == "holds"
    # One of two that does not hold is enough, as is a margin, or too few weeks for it.
    for n, how in enumerate((
        dict(endpoints=(ends[0], replace(ends[1], candidate="old", against="new"))),
        dict(endpoints=(replace(ends[0], margin=0.02),)), dict(share=0.9),
    )):  # fmt: skip
        entered(register, data, truth, f"s{n}", **how)
        assert register.open(f"s{n}", view).verdict == "does not hold", how


def test_units_with_no_outcome_are_counted_and_too_few_is_no_answer(tmp_path):
    view, units, truth = invented(weeks=16, games=25)
    facts = {f.event_id: f for f in view.at(LATER, kind="result")}
    data = Dataset.build("g", view, units, [wins_before(0)])
    register = Register(tmp_path, clock=Clock())
    entered(register, data, truth)
    names = sorted(facts)
    home, away = facts[names[1]].data["score"]
    said = dict(scope=SCOPE, kind="result", received_at=LATER)
    view.ledger.append([
        Fact(event_id=names[0], source="invented", revision=2, value=None, withdrawn=True, **said),
        Fact(event_id=names[1], source="invented", revision=2, value={"score": {home: 9, away: 9}}, **said),
        Fact(event_id=names[2], source="other", revision=1, **said, value={"score": {
            k: 100 - v for k, v in facts[names[2]].data["score"].items()}}),
        Fact(event_id=names[3], source="invented", revision=2, value={"score": {"x": 1, "y": 2}}, **said),
    ], provenance={"simulated": True})  # fmt: skip
    found = register.open("s", view.ledger.view(SCOPE))
    assert found.body["void"] == {
        "no result is on record": 1, "nobody won": 1, "its sources differ on who won": 1,
        "the result has other sides": 1,
    }  # fmt: skip
    assert found.verdict == "insufficient" and "396 units have an outcome" in found.body["thin"][0]
    assert not found.endpoints and not admission(register, "s", data)[0].passed
    with pytest.raises(Unsupported, match="can never reach"):
        register.seal(planned(data, "more", units=401), data)
    with pytest.raises(Unsupported, match="can never reach"):
        register.seal(planned(data, "more", clusters=17), data)


def test_a_plan_is_sealed_for_its_own_sound_dataset_and_read_from_its_own_records(world, tmp_path):
    view, units, truth, data = world
    register = Register(tmp_path, clock=Clock())
    with pytest.raises(ValueError, match="another dataset"):
        register.seal(planned(data, dataset="x"), data)
    cell, *rest = data.rows[5]
    late = cell._replace(latest=data.units[5].cutoff + timedelta(seconds=1))
    spoiled = replace(data, rows=(*data.rows[:5], (late, *rest), *data.rows[6:]))
    assert spoiled.late() == [f"wins-first of {data.units[5].event}"]
    with pytest.raises(ValueError, match="knows the future"):
        register.seal(planned(spoiled), spoiled)
    entered(register, data, truth)
    with pytest.raises(ValueError, match="another competition"):
        register.open("s", view.ledger.view(Scope("basketball", "invented", "2031")))


def test_the_one_look_is_not_taken_before_the_last_game(world, tmp_path):
    view, _, truth, data = world
    register = Register(tmp_path, clock=Clock(max(data.starts) - timedelta(minutes=10)))
    entered(register, data, truth)
    with pytest.raises(Unsupported, match="has not begun"):
        register.open("s", view)
    assert not register._steps("s", "opened")


def test_a_sure_thing_that_did_not_happen_has_no_log_score(world, tmp_path):
    view, _, truth, data = world
    register = Register(tmp_path, clock=Clock())
    register.seal(planned(data, endpoints=(Endpoint("l", "new", "old", "log"),)), data)
    register.enter("s", NEW, dict.fromkeys(truth, 1.0))
    register.enter("s", OLD, truth)
    found = register.open("s", view)
    assert found.verdict == "insufficient" and "has no end" in found.body["thin"][0]


# Whether it may be used.


def whole_case(data, truth, found, seed=0):
    """Joint chances, intervals and sampled chances of the same games, all of them sound."""
    rng, rows, spans = np.random.default_rng(seed), [], []
    won = found.body["outcomes"]
    for u, t, sides in zip(data.units, data.starts, data.sides, strict=True):
        week = module.PERIODS["week"](t)
        said = dict(unit=u.event, whole=u.event, cluster=week, sides=sides, used=u.cutoff,
                    issued=u.cutoff, begins=t, known=t, result_of=u.event, result_sides=sides)  # fmt: skip
        p, coin = truth[u.event], bool(rng.random() < 0.5)
        rows.append(Row("the first side wins", chance=p, happened=won[u.event], **said))
        rows.append(Row("and a coin lands heads", chance=p / 2, happened=won[u.event] and coin,
                        both=(p, 0.5), **said))  # fmt: skip
        spans.append(Span(u.event, week, 0.1, 0.9, 0.8, float(rng.random())))
    sampled = tuple(
        Sampled(k / 400, math.sqrt(k / 400 * (1 - k / 400) / 400), 0.3)
        for k in rng.binomial(400, 0.3, 200).tolist()
    )
    return Case("action", tuple(rows), tuple(spans), sampled)


def gates(*a, **k):
    return {g.name: g for g in admission(*a, **k)}


def test_every_gate_can_fail_and_what_was_not_judged_has_not_passed(world, tmp_path):
    view, _, truth, data = world
    register = Register(tmp_path, clock=Clock())
    entered(register, data, truth)
    found = register.open("s", view)
    case = whole_case(data, truth, found)
    told = gates(register, "s", data, case=case)
    assert [n for n, g in told.items() if not g.passed] == ["real"]
    assert not gates(register, "s", data)["coherence"].passed
    few = replace(case, spans=case.spans[:100])
    thin = gates(register, "s", data, case=few)["coherence"]
    assert "not judged" in thin.why and not thin.passed
    row = case.rows[0]
    for bad, why in (
        (row._replace(chance=row.chance / 2), "another chance"),
        (row._replace(happened=not row.happened), "another outcome"),
        (row._replace(unit="w99-99"), "other units"),
    ):
        spoiled = replace(case, rows=(bad, *case.rows[1:]))
        assert why in gates(register, "s", data, case=spoiled)["coherence"].why
    other = Dataset.build("other", view, data.units, data.features)
    assert not gates(register, "s", other)["time"].passed
    # The same games again are not new ones, though the plan was sealed before they were opened.
    second = Register(tmp_path / "two", clock=Clock())
    for name in ("a", "b"):
        entered(second, data, truth, name)
    second.open("b", view), second.open("a", view)
    assert gates(second, "b", data)["fresh"].passed and not gates(second, "a", data)["fresh"].passed


def test_chances_that_are_too_sure_do_not_pass(world, tmp_path):
    view, _, truth, data = world
    register = Register(tmp_path, clock=Clock())
    register.seal(planned(data), data)
    sure = {k: 1 / (1 + ((1 - p) / p) ** 4) for k, p in truth.items()}
    register.enter("s", NEW, sure)
    register.enter("s", OLD, dict.fromkeys(truth, 0.02))
    assert register.open("s", view).verdict == "holds"
    assert not gates(register, "s", data)["calibration"].passed


def test_a_person_admits_and_only_when_nothing_is_in_the_way(tmp_path, world):
    view, units, truth = real()
    data = Dataset.build("g", view, units, [wins_before(0)])
    register = Register(tmp_path / "r", clock=Clock(EARLIEST))
    plan = entered(register, data, truth, published="0" * 40)
    found = register.open(
        "s", view, decision=Decision("an owner", EARLIEST, "open", plan.id, "a test")
    )
    case = whole_case(data, truth, found)
    yes = Decision("an owner", EARLIEST, "admit", found.id, "a test")
    with pytest.raises(Unsupported, match="coherence"):
        register.admit("s", data, yes)
    with pytest.raises(Unsupported, match="not to admit"):
        register.admit("s", data, replace(yes, about=plan.id), case=case)
    assert register.admit("s", data, yes, case=case)["by"] == "an owner"
    with pytest.raises(ValueError, match="was admitted"):
        register.admit("s", data, yes, case=case)
    # Invented games never are, whatever a person says.
    view, _, truth, data = world
    register = Register(tmp_path / "i", clock=Clock())
    entered(register, data, truth)
    found = register.open("s", view)
    with pytest.raises(Unsupported, match="real: invented games"):
        register.admit("s", data, replace(yes, about=found.id, given=LATER),
                       case=whole_case(data, truth, found))  # fmt: skip


def test_a_decision_is_read_whole_from_a_file(tmp_path):
    path = tmp_path / "decision.json"
    body = {
        "by": "an owner",
        "given": "2027-04-12T09:00:00Z",
        "allows": "open",
        "about": "x",
        "why": "y",
    }
    path.write_text(json.dumps(body))
    assert Decision.read(path).given == EARLIEST + timedelta(hours=9)
    for bad in ({"allows": "all"}, {"by": ""}, {"given": "2027"}, {"more": 1}):
        path.write_text(json.dumps({**body, **bad}))
        with pytest.raises(ValueError):
            Decision.read(path)


def test_a_plan_is_checked(world):
    data = world[3]
    for bad in ({"question": ""}, {"not_shown": ""}, {"endpoints": ()}, {"apart": "game"}, {"alpha": 0},
                {"share": 2}, {"clusters": 1}, {"units": 1.5},
                {"endpoints": (Endpoint("win", "a", "b"), Endpoint("win", "a", "c"))}):  # fmt: skip
        with pytest.raises(ValueError):
            planned(data, **bad)
    for bad in (("e", "a", "a"), ("e", "a", "b", "points"), ("e", "a", "b", "log", -1)):
        with pytest.raises(ValueError):
            Endpoint(*bad)
    made = planned(data)
    assert Plan.read(json.loads(json.dumps(made.to_dict()))) == made


# The log, and the command.


def test_a_chain_shows_changes_and_drops_what_was_cut_short(tmp_path):
    path = tmp_path / "log"
    one = Chain(path)
    one.add({"n": 1}), one.add({"n": 2})
    with path.open("ab") as file:
        file.write(b'{"n":3,')
    assert len(read(path)[0]) == 2
    with pytest.raises(RuntimeError, match="something else wrote"):
        one.add({"n": 3})
    two = Chain(path)
    two.add({"n": 3})
    assert [x["n"] for x in read(path)[0]] == [1, 2, 3]
    whole = path.read_text()
    for spoiled in (whole.replace('"n":2', '"n":5'), "\n".join(whole.splitlines()[1:]) + "\n"):
        path.write_text(spoiled)
        with pytest.raises(ValueError, match="not what was written"):
            read(path)


def test_the_command_goes_the_whole_way(tmp_path, capsys):
    folder = tmp_path / "d"
    assert main(["show", str(folder)]) == 1
    assert main(["demo", str(folder)]) == 0
    out = capsys.readouterr().out
    assert "truth: holds, on invented games" in out and "no  real" in out
    assert main(["demo", str(folder)]) == 2 and main(["show", str(folder)]) == 0
    assert stamp(LATER)[:10] in capsys.readouterr().out
    assert demo(tmp_path / "e")[2].id == demo(tmp_path / "f")[2].id
