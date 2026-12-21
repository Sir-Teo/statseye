"""Research held to an order: every way round it is tried, on invented games only."""

import json
import math
import random
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from statseye.core import Fact, Scope, instant, stamp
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
    Support,
    Unit,
    admission,
    compare,
    demo,
    evidence,
    invented,
    main,
    sealed_case,
    supported,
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
    register.enter(name, NEW, truth, supported(data, truth))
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


def told_again(view, changed, *, later=()):
    """The same records in another ledger, with some told another way, and perhaps more after."""
    ledger = Ledger(":memory:")
    facts = [changed(f) or Fact.from_dict(f.to_dict()) for f in view.changes(LATER)]
    ledger.append(facts, provenance={"simulated": True})
    if later:
        ledger.append(later, provenance={"simulated": True})
    return ledger.view(SCOPE)


def again(fact, value=None, **how):
    body = dict(scope=fact.scope, event_id=fact.event_id, source=fact.source, kind=fact.kind,
                revision=fact.revision, value=value or fact.data, received_at=fact.received_at)  # fmt: skip
    return Fact(**{**body, **how})


@pytest.mark.parametrize("early", [timedelta(days=-3), timedelta(minutes=-1), timedelta(0)])
def test_how_a_game_went_is_kept_back_until_it_has_begun_whatever_its_time_says(early, tmp_path):
    """Its own game first of all, and any other that is still to come."""
    view, units, _ = invented(weeks=6)
    data = Dataset.build("g", view, units, [wins_before(0, 1), wins_before(1, 1)])
    for which in (0, 37, 119):
        unit = data.units[which]
        bad = told_again(view, lambda f: again(f, received_at=unit.cutoff + early)  # noqa: B023
                         if f.kind == "result" and f.event_id == unit.event else None)  # noqa: B023  # fmt: skip
        made = Dataset.build("g", bad, units, data.features)
        assert made.impossible == (f"result of {unit.event}",)
        # Nothing up to its start is any other than if the time had been right.
        for n, u in enumerate(data.units):
            if u.cutoff <= data.starts[which]:
                assert made.rows[n] == data.rows[n], (unit, u)
        with pytest.raises(ValueError, match="knows the future"):
            Register(tmp_path).seal(planned(made, units=100, clusters=5), made)


def seen(reader, event):
    return len(reader.facts("result"))


def relisted(fact, source, **told):
    """The same game as another source lists it."""
    return again(fact, value={**fact.data, **told}, source=source)


@pytest.mark.parametrize("source", ["a-local", "z-local"])
@pytest.mark.parametrize("hours", [-4, 4])
def test_a_game_whose_sources_differ_on_it_is_no_unit(source, hours):
    """Whichever comes first by name, and whichever start is the earlier."""
    view, units, _ = invented(weeks=2)
    unit = units[3]
    (listed,) = (f for f in view.at(unit.cutoff, kind="schedule") if f.event_id == unit.event)
    one, two = listed.data["participants"]
    feature = Feature("seen", "results so far", ("result",), seen)
    good = Dataset.build("g", view, units, [feature])
    starts = unit.cutoff + timedelta(hours=hours)
    for what, told in (
        ("starts", {"starts_at": stamp(starts)}),
        ("sides", {"participants": [two, one]}),
        ("status", {"status": "postponed"}),
    ):
        other = relisted(listed, source, **told)
        with pytest.raises(ValueError, match=f"sources of {unit.event} differ on its {what} at"):
            Dataset.build("g", told_again(view, lambda f: None, later=[other]), units, [feature])
        # It is no matter once it is put right or taken back by the cutoff, and is if after it.
        right = again(other, value=dict(listed.data), revision=2)
        gone = Fact(scope=SCOPE, event_id=unit.event, source=source, kind="schedule", revision=2,
                    value=None, withdrawn=True, received_at=other.received_at)  # fmt: skip
        for settled in (right, gone):
            made = told_again(view, lambda f: None, later=[other, settled])
            assert Dataset.build("g", made, units, [feature]).rows == good.rows
        late = again(right, received_at=unit.cutoff + timedelta(seconds=1))
        with pytest.raises(ValueError, match="differ on"):
            Dataset.build("g", told_again(view, lambda f: None, later=[other, late]), units,
                          [feature])  # fmt: skip
    # Two that agree are as good as one.
    made = Dataset.build("g", told_again(view, lambda f: None, later=[relisted(listed, source)]),
                         units, [feature])  # fmt: skip
    assert made.rows == good.rows and not made.impossible


def test_another_game_is_to_come_while_any_source_says_so(tmp_path):
    """No unit, so it is not refused. Its outcome is kept back, and nothing is sealed on it."""
    view, units, _ = invented(weeks=6)
    data = Dataset.build("g", view, units, [Feature("seen", "results so far", ("result",), seen)])
    n = next(n for n, u in enumerate(data.units) if data.rows[n][0].value == 40)
    unit, other = data.units[n], data.units[n - 25]
    (listed,) = (f for f in view.at(unit.cutoff, kind="schedule") if f.event_id == other.event)
    stale = relisted(listed, "z-local", starts_at=stamp(unit.cutoff + timedelta(hours=1)))
    made = Dataset.build(
        "g", told_again(view, lambda f: None, later=[stale]), [unit], data.features
    )
    assert made.rows[0][0].value == 39 and made.impossible == (f"result of {other.event}",)
    with pytest.raises(ValueError, match="knows the future"):
        Register(tmp_path).seal(planned(made, units=1, clusters=2), made)


def test_two_games_at_one_cutoff_are_each_settled_by_their_own_sources():
    view, units, _ = invented(weeks=2)
    at = units[3].cutoff
    pair = [units[3], module.Unit(units[4].event, at)]
    feature = Feature("seen", "results so far", ("result",), seen)
    assert len(Dataset.build("g", view, pair, [feature]).rows) == 2
    for unit in pair:
        (listed,) = (f for f in view.at(at, kind="schedule") if f.event_id == unit.event)
        other = relisted(listed, "z-local", starts_at=stamp(at + timedelta(hours=9)))
        bad = told_again(view, lambda f: None, later=[other])
        with pytest.raises(ValueError, match=f"sources of {unit.event} differ"):
            Dataset.build("g", bad, pair, [feature])


COUNT = Feature("seen", "how many results have arrived", ("result",), seen)


def restless(seed):
    """Games that are listed, put off, taken off and listed again by two sources, some told early."""
    rng = random.Random(seed)
    view, units, _ = invented(weeks=2, games=10, seed=seed)
    facts, later = [], []
    for f in view.changes(LATER):
        if f.kind != "schedule":
            # Some results have a time that cannot be right.
            early = rng.random() < 0.2
            facts.append(again(f, received_at=f.received_at - timedelta(days=4)) if early else f)
            continue
        facts.append(f)
        starts = instant(f.data["starts_at"])
        for source in ("invented", "second"):
            n, at = 1 + (source == "invented"), f.received_at
            while rng.random() < 0.5:
                at += timedelta(hours=rng.randrange(1, 240), minutes=rng.randrange(60))
                gone = rng.random() < 0.4
                told = {"value": None, "withdrawn": True} if gone else {
                    "value": {**f.data, "starts_at": stamp(
                        starts + timedelta(hours=rng.choice([-30, 0, 0, 5, 60])))}}  # fmt: skip
                later.append(Fact(scope=SCOPE, event_id=f.event_id, source=source, revision=n,
                                  kind="schedule", received_at=at, **told))  # fmt: skip
                n += 1
    ledger = Ledger(":memory:")
    ledger.append([*facts, *later], provenance={"simulated": True})
    view = ledger.view(SCOPE)
    good = []
    for u in units:
        try:
            Dataset.build("g", view, [u], [COUNT])
        except ValueError:
            continue  # Its sources differ on it, or nobody listed it by then.
        good.append(u)
    return view, good


@pytest.mark.parametrize("seed", range(8))
def test_a_units_features_hang_on_no_other_unit(seed):
    view, units = restless(seed)
    rng, features = random.Random(seed), [COUNT, wins_before(0, 1), wins_before(1, 1)]
    assert len(units) > 5
    alone = {u: Dataset.build("g", view, [u], features) for u in units}
    batches = [units, units[::2], units[-2:], *(rng.sample(units, 4) for _ in range(3))]
    for batch in batches:
        made = Dataset.build("g", view, batch, features)
        for u, row, starts in zip(made.units, made.rows, made.starts, strict=True):
            assert (row,) == alone[u].rows and (starts,) == alone[u].starts
        assert set(made.impossible) == {x for u in batch for x in alone[u].impossible}


def test_a_game_taken_off_between_two_cutoffs_is_remembered_by_its_last_start():
    """Put off and then taken off, with nobody asking in between, and its result told too early."""
    view, units, _ = invented(weeks=1)
    first, second, third = units[:3]
    (listed,) = (f for f in view.at(first.cutoff, kind="schedule") if f.event_id == third.event)
    late = stamp(second.cutoff + timedelta(days=3))
    put_off = again(listed, value={**listed.data, "starts_at": late}, revision=2,
                    received_at=first.cutoff + timedelta(seconds=5))  # fmt: skip
    gone = Fact(scope=SCOPE, event_id=third.event, source=listed.source, kind="schedule",
                revision=3, value=None, withdrawn=True,
                received_at=first.cutoff + timedelta(seconds=10))  # fmt: skip
    view = told_again(view, lambda f: again(f, received_at=first.cutoff + timedelta(seconds=15))
                      if f.kind == "result" and f.event_id == third.event else None,
                      later=[put_off, gone])  # fmt: skip
    for units in ([second], [first, second]):
        made = Dataset.build("g", view, units, [COUNT])
        assert made.rows[-1][0].value == 0 and made.impossible == (f"result of {third.event}",)


def test_a_result_of_a_game_nobody_listed_is_kept_back():
    view, units, _ = invented(weeks=2)
    unit = units[25]
    stray = Fact(scope=SCOPE, event_id="stray", source="invented", kind="result", revision=1,
                 value={"score": {"team-00": 1, "team-01": 2}},
                 received_at=unit.cutoff - timedelta(days=2))  # fmt: skip
    good = Dataset.build("g", view, [unit], [COUNT])
    made = Dataset.build("g", told_again(view, lambda f: None, later=[stray]), [unit], [COUNT])
    assert made.rows == good.rows and made.impossible == ("result of stray",)


@pytest.mark.parametrize("more", [1, 3])
def test_another_source_that_agrees_is_more_evidence_and_no_more_games(world, more):
    view, units, truth, _ = world
    units, features = units[40:120:7], [wins_before(0), wins_before(1)]
    later = [
        again(f, source=f"other-{n}") for n in range(more) for f in view.changes(LATER)
        if f.kind == "schedule" or f.event_id[-1] in "02468"
    ]  # fmt: skip
    one = Dataset.build("g", view, units, features)
    two = Dataset.build("g", told_again(view, lambda f: None, later=later), units, features)
    assert one.id != two.id and not two.impossible
    for a, b in zip(one.rows, two.rows, strict=True):
        for x, y in zip(a, b, strict=True):
            assert (x.value, x.why) == (y.value, y.why)
            assert y.records > x.records and y.rests_on != x.rests_on
    assert any(0 < c.value < 1 for row in one.rows for c in row)


def test_too_few_games_stay_too_few_however_often_they_are_told():
    view, units, _ = invented(weeks=3)
    data = Dataset.build("g", view, units, [wins_before(0, 4)])
    n = next(n for n, (c,) in enumerate(data.rows) if c.value is None and c.records == 4)
    later = [again(f, source="second") for f in view.changes(LATER) if f.kind == "result"]
    made = Dataset.build("g", told_again(view, lambda f: None, later=later), [data.units[n]],
                         data.features)  # fmt: skip
    (cell,) = made.rows[0]
    assert cell.value is None and cell.why == "fewer than 4 results had arrived"
    assert cell.records == 7


def test_sources_that_differ_on_who_won_are_not_counted_either_way(world):
    view, units, _, _ = world
    unit, feature = units[100], wins_before(0)
    good = Dataset.build("g", view, [unit], [feature])
    team = good.sides[0][0]
    # One whose first side it is as they are kept, so that a level score is not its win by order.
    prior = next(f for f in view.at(unit.cutoff, kind="result") if team == min(f.data["score"]))
    score = prior.data["score"]
    turned = dict(zip(score, reversed(score.values()), strict=True))
    closer = {t: v + (v == max(score.values())) for t, v in score.items()}
    for said, why in ((turned, f"the sources differ on who won {prior.event_id}"), (closer, "")):
        other = again(prior, source="second", value={"score": said})
        made = Dataset.build("g", told_again(view, lambda f: None, later=[other]), [unit],
                             [feature])  # fmt: skip
        assert made.rows[0][0].why == why
        assert made.rows[0][0].value == (None if why else good.rows[0][0].value)
    # A game that ended level was not won.
    level = told_again(view, lambda f: again(f, value={"score": dict.fromkeys(score, 100)})
                       if f.key == prior.key else None)  # fmt: skip
    wins = good.rows[0][0].value * (good.rows[0][0].records - 1)
    lost = round(wins) - (score[team] == max(score.values()))
    made = Dataset.build("g", level, [unit], [feature]).rows[0][0]
    assert made.value == pytest.approx(lost / (good.rows[0][0].records - 1))


def boxed(score):
    return {"teams": {t: {"pts": x, "reb": 40} for t, x in score.items()}, "players": {}}


FORMS = {
    "teams": boxed,
    "points": lambda score: {"points": score},
    "winner": lambda score: {"winner": max(score, key=score.get)},
}
"""The same result as each source may store it, from one that gives the score."""


@pytest.mark.parametrize("form", FORMS)
def test_a_result_counts_the_same_in_every_form_there_is(world, tmp_path, form):
    view, units, truth, data = world
    same = told_again(view, lambda f: again(f, value=FORMS[form](f.data["score"]))
                      if f.kind == "result" else None)  # fmt: skip
    made = Dataset.build("games", same, units, data.features)
    assert [[c.value for c in row] for row in made.rows] == [
        [c.value for c in row] for row in data.rows]  # fmt: skip
    # They are other records, and who won by a bare name is read with the listing.
    n = 599
    assert made.rows[n][0].rests_on != data.rows[n][0].rests_on
    more = made.rows[n][0].records - data.rows[n][0].records
    assert more == (data.rows[n][0].records - 1 if form == "winner" else 0)
    found = []
    for where, records, d in (("a", view, data), ("b", same, made)):
        register = Register(tmp_path / where, clock=Clock())
        entered(register, d, truth)
        found.append((register, register.open("s", records).body, d))
    (_, one, _), (register, two, _) = found
    assert two["outcomes"] == one["outcomes"] and len(one["outcomes"]) == len(units)
    assert two["void"] == one["void"] == {} and two["endpoints"] == one["endpoints"]
    assert two["margins"] == ({} if form == "winner" else one["margins"])
    # An interval can be judged only where by how much was told.
    case = sealed_case(register, "s", "new", made)
    assert len(case.spans) == (0 if form == "winner" else len(units))
    assert admission(register, "s", made)


@pytest.mark.parametrize("form", FORMS)
def test_sources_are_set_against_each_other_whatever_form_they_use(world, form):
    view, units, _, _ = world
    unit, feature = units[-1], wins_before(0)
    good = Dataset.build("g", view, [unit], [feature])
    (team, _), (right,) = good.sides[0], good.rows[0]
    prior = next(f for f in view.at(unit.cutoff, kind="result") if team in f.data["score"])
    turned = dict(zip(prior.data["score"], reversed(prior.data["score"].values()), strict=True))
    for score, why in ((prior.data["score"], ""), (turned, "the sources differ on who won")):
        other = again(prior, source="second", value=FORMS[form](score))
        made = Dataset.build("g", told_again(view, lambda f: None, later=[other]), [unit],
                             [feature]).rows[0][0]  # fmt: skip
        assert made.why == (why and f"{why} {prior.event_id}")
        assert made.value == (None if why else right.value)
        assert made.records > right.records


@pytest.mark.parametrize(
    "told, why",
    [
        (lambda a, b: {"score": {a: 1, "x": 2}}, "the result has other sides"),
        (lambda a, b: {"score": {a: 1, b: 2, "x": 0}}, "the result has other sides"),
        (lambda a, b: {"winner": "x"}, "the winner is neither side"),
        (lambda a, b: {"score": {a: None, b: None}}, "the result has no score"),
        (lambda a, b: {"teams": {a: {"reb": 1}, b: {"reb": 2}}}, "the result has no score"),
        (lambda a, b: {"score": {a: 1, b: None}, "winner": None}, "the result has no score"),
        (lambda a, b: {"score": {a: 1.5, b: 1}}, "the result has a score that is no whole number"),
        (lambda a, b: {"score": {a: 2, b: 1}, "winner": b},
         "the result names a winner who did not score more"),
        (lambda a, b: {"score": {a: 2, b: 1}, "winner": None},
         "the result names a winner who did not score more"),
        (lambda a, b: {"players": {}}, "a result needs teams, score or winner"),
        (lambda a, b: {"teams": [a, b]}, "the result cannot be read"),
        (lambda a, b: {"score": 5}, "the result cannot be read"),
        (lambda a, b: {"score": {a: 1, b: 2}, "points": {a: 2, b: 1}},
         "the result gives two different scores"),
    ],
)  # fmt: skip
def test_what_cannot_be_read_as_a_result_is_neither_won_nor_drawn(told, why, tmp_path):
    view, units, truth = invented(weeks=16, games=25)
    unit = units[-1]
    (team, _) = Dataset.build("g", view, [unit], [wins_before(0)]).sides[0]
    prior = next(f for f in view.at(unit.cutoff, kind="result") if team in f.data["score"])
    other = next(t for t in prior.data["score"] if t != team)
    bad = told_again(view, lambda f: again(f, value=told(team, other))
                     if f.key == prior.key else None)  # fmt: skip
    made = Dataset.build("g", bad, units, [wins_before(0)])
    (cell,) = made.rows[made.units.index(unit)]
    assert cell.value is None and cell.why == f"{why}, of {prior.event_id}"
    register = Register(tmp_path, clock=Clock())
    entered(register, made, truth)
    assert register.open("s", bad).body["void"] == {why: 1}


def test_a_winner_by_name_settles_what_the_score_leaves_open(tmp_path):
    """Level and decided by something else, or with no score that was told."""
    view, units, truth = invented(weeks=16, games=25)
    facts = sorted(view.at(LATER, kind="result"), key=lambda f: f.event_id)
    level, bare = facts[0], facts[1]
    a, b = level.data["score"]
    c, d = bare.data["score"]
    told = {level.key: {"score": {a: 1, b: 1}, "winner": b},
            bare.key: {"score": {c: None, d: None}, "winner": c}}  # fmt: skip
    made = told_again(view, lambda f: again(f, value=told[f.key]) if f.key in told else None)
    data = Dataset.build("g", made, units, [wins_before(0)])
    register = Register(tmp_path, clock=Clock())
    entered(register, data, truth)
    body = register.open("s", made).body
    sides = dict(zip((u.event for u in data.units), data.sides, strict=True))
    assert not body["void"]
    assert body["outcomes"][level.event_id] == (sides[level.event_id][0] == b)
    assert body["outcomes"][bare.event_id] == (sides[bare.event_id][0] == c)
    assert body["margins"][level.event_id] == 0 and bare.event_id not in body["margins"]


def test_a_bare_winner_is_read_with_the_listing_as_it_was_then(world):
    """Who was in the game is taken from what had arrived by the cutoff, and from its own source."""
    view, units, _, _ = world
    unit = units[-1]
    good = Dataset.build("g", view, [unit], [wins_before(0)])
    team = good.sides[0][0]
    prior = next(f for f in view.at(unit.cutoff, kind="result") if team in f.data["score"])
    (listed,) = (f for f in view.at(unit.cutoff, kind="schedule") if f.event_id == prior.event_id)
    bare = again(prior, value=FORMS["winner"](prior.data["score"]))
    swap = lambda f: bare if f.key == prior.key else None  # noqa: E731
    made = Dataset.build("g", told_again(view, swap), [unit], [wins_before(0)]).rows[0][0]
    assert made.value == good.rows[0][0].value
    for minutes, same in ((1, True), (-1, False)):
        moved = again(listed, value={**listed.data, "participants": ["x", "y"]}, revision=2,
                      received_at=unit.cutoff + timedelta(minutes=minutes))  # fmt: skip
        then = Dataset.build("g", told_again(view, swap, later=[moved]), [unit], [wins_before(0)])
        # With other sides by then, nobody can say that the team was in it.
        assert (then.rows[0][0] == made) is same


def test_the_outcome_of_the_game_itself_stops_at_the_feature_too(monkeypatch):
    """Should the schedule ever let it through, as it once did."""
    view, units, _ = invented(weeks=2)
    unit = units[5]
    bad = told_again(view, lambda f: again(f, received_at=unit.cutoff)
                     if f.kind == "result" and f.event_id == unit.event else None)  # fmt: skip
    monkeypatch.setattr(module._Known, "_possible", lambda *_: True)
    monkeypatch.setattr(module._Known, "to_come", lambda *_: False)
    for how in ({}, {"event": unit.event}):

        def look(reader, event, named=bool(how)):
            found = reader.facts("result", **({"event": event} if named else {}))
            return sum(f.event_id == event for f in found)

        made = Dataset.build("g", bad, [unit], [Feature("own", "its own", ("result",), look)])
        assert made.rows[0][0].value == 0 and made.impossible == (f"result of {unit.event}",)


def test_a_later_revision_does_not_undo_a_result_that_was_there_too_early(world, tmp_path):
    view, units, truth, _ = world
    unit, starts = units[7].event, units[7].cutoff + timedelta(minutes=30)
    (right,) = (f for f in view.at(LATER, kind="result") if f.event_id == unit)
    bad = told_again(view, lambda f: again(f, received_at=starts - timedelta(minutes=5))
                     if f.kind == "result" and f.event_id == unit else None,
                     later=[again(right, revision=2)])  # fmt: skip
    data = Dataset.build("g", bad, units, [wins_before(0)])
    register = Register(tmp_path, clock=Clock())
    entered(register, data, truth)
    found = register.open("s", bad)
    assert found.body["void"] == {"its result is dated before it began": 1}
    assert unit not in found.body["outcomes"]


def test_a_game_said_to_be_over_before_its_cutoff_is_no_unit():
    view, units, _ = invented(weeks=2)
    for told in ({"status": "final"}, {"status": "started"}, {"score": {"a": 1}}):
        bad = told_again(view, lambda f: again(f, value={**f.data, **told})  # noqa: B023
                         if f.kind == "schedule" and f.event_id == units[3].event else None)  # fmt: skip
        with pytest.raises(ValueError, match="under way before its cutoff"):
            Dataset.build("g", bad, units, [wins_before(0)])


def test_what_is_known_of_a_game_beforehand_is_named():
    view, units, _ = invented(weeks=2)
    unit = units[5]
    hurt = Fact(scope=SCOPE, event_id=unit.event, source="invented", kind="injuries", revision=1,
                value={"out": 2}, received_at=unit.cutoff - timedelta(hours=1))  # fmt: skip
    view.ledger.append([hurt], provenance={"simulated": True})
    view = view.ledger.view(SCOPE)

    def out(reader, event):
        found = reader.facts("injuries", event=event)
        return sum(f.data["out"] for f in found)

    with pytest.raises(ValueError, match="Name injuries in ahead"):
        Dataset.build("g", view, [unit], [Feature("out", "missing players", ("injuries",), out)])
    named = Feature("out", "missing players", ("injuries",), out, ahead=("injuries",))
    assert Dataset.build("g", view, [unit], [named]).rows[0][0].value == 2
    for kind in ("result", "action", "scoreboard", "injuries"):
        with pytest.raises(ValueError, match="cannot read"):
            Feature("x", "y", ("result", "action", "scoreboard"), out, ahead=(kind,))


def test_evidence_is_what_the_records_say_and_not_how_many_there_are(world):
    view, units, _, data = world
    same = told_again(view, lambda f: None)
    assert evidence(same) == evidence(view) == data.origin["evidence"]
    assert Dataset.build("games", same, units, data.features).id == data.id
    one = units[0].event
    for changed in (
        lambda f: again(f, value={"score": {k: 2 * v for k, v in f.data["score"].items()}})
        if f.kind == "result" and f.event_id == one else None,
        lambda f: again(f, received_at=f.received_at + timedelta(seconds=1))
        if f.kind == "result" and f.event_id == one else None,
        lambda f: again(f, source="other") if f.event_id == one else None,
    ):  # fmt: skip
        other = told_again(view, changed)
        made = Dataset.build("games", other, units, data.features)
        assert made.id != data.id and evidence(other) != evidence(view)
        assert other.watermark == view.watermark
        # Where a game was used, the value rests on something else, also if it comes out the same.
        assert data.again(other)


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


def test_a_study_goes_on_only_from_the_records_it_was_made_and_opened_with(
    world, tmp_path, monkeypatch
):
    view, _, truth, data = world
    turned = lambda f: (  # noqa: E731
        again(f, value={"score": {k: 200 - v for k, v in f.data["score"].items()}})
        if f.kind == "result" else None
    )  # fmt: skip
    register = Register(tmp_path, clock=Clock())
    entered(register, data, truth)
    with pytest.raises(Unsupported, match="its dataset was made from"):
        register.open("s", told_again(view, turned))
    with pytest.raises(Unsupported, match="its dataset was made from"):
        register.open("s", Ledger(":memory:").view(SCOPE))
    assert not register._steps("s", "opened")
    # The two agree on all the dataset saw, and differ in what came before it was opened.
    last = next(f for f in view.changes(LATER) if f.kind == "result" and f.event_id == "w29-19")
    said = dict(revision=2, received_at=last.received_at + timedelta(hours=1))
    right = told_again(view, lambda f: None, later=[again(last, **said)])
    score = {k: 200 - v for k, v in last.data["score"].items()}
    wrong = told_again(view, lambda f: None, later=[again(last, value={"score": score}, **said)])
    assert right.watermark == wrong.watermark == 2
    with monkeypatch.context() as patch:
        patch.setattr(module, "_worked_out", lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            register.open("s", right)
    for bad in (wrong, view):
        with pytest.raises(Unsupported, match="were opened"):
            register.open("s", bad)
    assert [x["step"] for x in register.log.lines].count("found") == 0
    found = register.open("s", right)
    assert found.body["evidence"] == evidence(right)


def test_a_result_dated_before_its_game_is_no_outcome(world, tmp_path):
    """It came after the cutoff, so the dataset is sound, and still it cannot be true."""
    view, units, truth, _ = world
    unit, starts = units[7].event, units[7].cutoff + timedelta(minutes=30)
    for at, void in (
        (starts - timedelta(minutes=5), 1),
        (starts, 1),
        (starts + timedelta(hours=1), 0),
    ):
        bad = told_again(view, lambda f: again(f, received_at=at)  # noqa: B023
                         if f.kind == "result" and f.event_id == unit else None)  # fmt: skip
        data = Dataset.build("g", bad, units, [wins_before(0)])
        assert not data.impossible
        register = Register(tmp_path / stamp(at)[11:19].replace(":", ""), clock=Clock())
        entered(register, data, truth)
        found = register.open("s", bad)
        assert found.body["void"] == ({"its result is dated before it began": 1} if void else {})
        assert (unit in found.body["outcomes"]) != void


# Real games stay closed.


NBA = Scope("basketball", "nba", "2027")


def real(weeks=30, scope=NBA, year=2026):
    """The same invented games in a ledger that does not say so, as a real one would not."""
    view, units, truth = invented(weeks=weeks, first=datetime(year, 9, 7, 18, tzinfo=UTC))
    ledger = Ledger(":memory:")
    ledger.append([
        replace(Fact.from_dict(f.to_dict()), scope=scope, value=f.data) for f in view.changes(LATER)
    ])  # fmt: skip
    return ledger.view(scope), units, truth


def test_outcomes_of_the_season_e1_is_judged_on_are_closed_until_its_review(tmp_path):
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


@pytest.mark.parametrize("scope, year, held", [
    (NBA, 2026, True),
    (Scope("basketball", "NBA", "2027"), 2026, True),
    (Scope("basketball", "nba", "2026"), 2026, True),  # Its season is misnamed.
    (Scope("basketball", "nba", "2027"), 2025, True),  # Or its games are misdated.
    (Scope("basketball", "nba", "2026"), 2025, False),
    (Scope("baseball", "mlb", "2026"), 2026, False),
])  # fmt: skip
def test_only_that_season_waits_and_every_other_takes_a_plan_and_a_decision(
    tmp_path, scope, year, held
):
    view, units, truth = real(scope=scope, year=year)
    data = Dataset.build("g", view, units, [wins_before(0)])
    assert not data.made_up
    register = Register(tmp_path, clock=Clock(EARLIEST - timedelta(minutes=10)))
    with pytest.raises(Unsupported, match="published"):
        register.seal(planned(data), data)
    plan = entered(register, data, truth, published="a" * 40)
    yes = Decision("an owner", EARLIEST - timedelta(days=1), "open", plan.id, "a test")
    with pytest.raises(Unsupported, match="stay closed until" if held else "no decision"):
        register.open("s", view)
    if held:
        with pytest.raises(Unsupported, match="stay closed until 2027-04-12"):
            register.open("s", view, decision=yes)
        assert not register._steps("s", "opened")
    else:
        assert register.open("s", view, decision=yes).verdict == "holds"


def test_one_unmarked_batch_makes_games_real(tmp_path):
    view, units, truth = invented(weeks=20)
    data = Dataset.build("g", view, units, [wins_before(0)])
    register = Register(tmp_path, clock=Clock(EARLIEST - timedelta(days=9)))
    entered(register, data, truth)
    view.ledger.append([Fact(scope=SCOPE, event_id="other", source="espn", kind="result", revision=1,
                             value={"score": {}}, received_at=LATER)])  # fmt: skip
    with pytest.raises(Unsupported, match="no decision"):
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
    assert found.body["margins"] == {
        u.event: won[u.event][x[0]] - won[u.event][x[1]]
        for u, x in zip(data.units, data.sides, strict=True)
    }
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
    """What ``entered`` enters with its chances, graded here and not by the register."""
    said, won, margin = (
        supported(data, truth, seed=seed),
        found.body["outcomes"],
        found.body["margins"],
    )
    week = {
        u.event: module.PERIODS["week"](t) for u, t in zip(data.units, data.starts, strict=True)
    }
    at = {u.event: n for n, u in enumerate(data.units)}

    def row(question, names, chance, both=None):
        here = [at[n] for n in names]
        sides = sum((data.sides[n] for n in here), ())
        latest = [c.latest for n in here for c in data.rows[n]]
        whole = "+".join(names)
        begins = min(data.starts[n] for n in here)
        known = max(data.starts[n] for n in here) + timedelta(hours=3)
        return Row(question, whole, whole, week[names[0]], sides, chance, all(won[n] for n in names),
                   max(latest), max(data.units[n].cutoff for n in here), begins, known, whole, sides,
                   both=both)  # fmt: skip

    rows = [row("the first side wins", [e], p) for e, p in truth.items()]
    rows += [row("both first sides win", [a, b], p, (truth[a], truth[b])) for a, b, p in said.pairs]
    spans = tuple(
        Span(e, week[e], low, high, share, margin[e]) for e, low, high, share in said.margins
    )
    return Case("action", tuple(rows), spans, tuple(Sampled(*x) for x in said.sampled))


def gates(*a, **k):
    return {g.name: g for g in admission(*a, **k)}


def test_every_gate_can_fail_and_what_was_not_judged_has_not_passed(world, tmp_path):
    view, _, truth, data = world
    register = Register(tmp_path, clock=Clock())
    entered(register, data, truth)
    found = register.open("s", view)
    case = whole_case(data, truth, found)
    for told in (gates(register, "s", data), gates(register, "s", data, case=case)):
        assert [n for n, g in told.items() if not g.passed] == ["real"]
    other = Dataset.build("other", view, data.units, data.features)
    told = gates(register, "s", other)
    assert not any(told[n].passed for n in ("time", "calibration", "coherence"))
    # The same games again are not new ones, though the plan was sealed before they were opened.
    second = Register(tmp_path / "two", clock=Clock())
    for name in ("a", "b"):
        entered(second, data, truth, name)
    second.open("b", view), second.open("a", view)
    assert gates(second, "b", data)["fresh"].passed and not gates(second, "a", data)["fresh"].passed


def test_only_what_was_entered_is_judged_and_too_little_is_not_enough(world, tmp_path):
    view, _, truth, data = world
    whole = supported(data, truth)
    for n, (said, why) in enumerate((
        (None, "without joint chances"),
        (replace(whole, margins=whole.margins[:100]), "intervals were not judged"),
        (replace(whole, pairs=()), "chances of two things were not judged"),
        (replace(whole, sampled=()), "sampled chances were not judged"),
        (replace(whole, pairs=tuple((a, b, p * 0.3) for a, b, p in whole.pairs)), "errors off"),
        (replace(whole, margins=tuple((e, -11, 11, 0.5) for e, *_ in whole.margins)), "for 0.50"),
    )):  # fmt: skip
        register = Register(tmp_path / str(n), clock=Clock())
        register.seal(planned(data), data)
        register.enter("s", NEW, truth, said)
        register.enter("s", OLD, dict.fromkeys(truth, 0.57))
        found = register.open("s", view)
        told = gates(register, "s", data)
        assert not told["coherence"].passed and why in told["coherence"].why, told["coherence"]
        assert told["calibration"].passed
        if said != whole:
            # What was left out cannot be made up for afterwards.
            case = whole_case(data, truth, found)
            assert not gates(register, "s", data, case=case)["coherence"].passed


def test_a_case_is_the_sealed_one_in_every_field(world, tmp_path):
    """Any field of any part, one at a time. Whatever is not what was entered is refused."""
    view, _, truth, data = world
    register = Register(tmp_path, clock=Clock())
    entered(register, data, truth)
    found = register.open("s", view)
    case = whole_case(data, truth, found)
    own = sealed_case(register, "s", "new", data)
    assert set(case.rows) == set(own.rows) and len(case.rows) == len(own.rows)
    assert sorted(case.spans) == sorted(own.spans) and case.sampled == own.sampled
    shuffled = replace(case, rows=case.rows[::-1], spans=case.spans[::-1])
    assert gates(register, "s", data, case=shuffled)["coherence"].passed
    other = {str: "other", float: 0.123, int: 7, bool: None, tuple: ("a", "b"),
             datetime: LATER, type(None): "x"}  # fmt: skip
    for part in ("rows", "spans", "sampled"):
        held = getattr(case, part)
        for at in (0, -1):
            for field in held[at]._fields:
                value = getattr(held[at], field)
                bad = held[at]._replace(**{field: other[type(value)]})
                spoiled = [*held]
                spoiled[at] = bad
                told = gates(register, "s", data, case=replace(case, **{part: tuple(spoiled)}))
                assert not told["coherence"].passed and part in told["coherence"].why, field
        for wrong in (held[1:], (*held, held[0])):
            told = gates(register, "s", data, case=replace(case, **{part: tuple(wrong)}))
            assert not told["coherence"].passed


def test_what_an_entry_says_besides_is_about_its_units(world, tmp_path):
    _, _, truth, data = world
    register = Register(tmp_path, clock=Clock())
    register.seal(planned(data), data)
    a, b = "w00-00", "w00-01"
    for said, why in (
        (Support(pairs=((a, a, 0.5),)), "not two of its units"),
        (Support(pairs=((a, "w01-00", 0.5),)), "not two of its units"),
        (Support(pairs=((a, "x", 0.5),)), "not two of its units"),
        (Support(pairs=((a, "w00-19", 0.5),)), "had begun"),
        (Support(pairs=((a, b, 0.5), (b, a, 0.5))), "same games twice"),
        (Support(margins=(("x", 0, 1, 0.5),)), "none of its units"),
        (Support(margins=((a, 0, 1, 0.5), (a, 0, 2, 0.5))), "same games twice"),
        (Support(margins=((a, 0, math.inf, 0.5),)), "plain numbers"),
        (Support(sampled=((0.5, None, 0.5),)), "plain numbers"),
    ):
        with pytest.raises(ValueError, match=why):
            register.enter("s", NEW, truth, said)
    assert not register._steps("s", "entered")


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
        register.admit("s", data, yes, case=replace(case, spans=()))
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


def earlier(view, units):
    """The last game to forecast, a side of it, one of its games before that, and who else was in it."""
    unit = units[-1]
    team = Dataset.build("g", view, [unit], [wins_before(0)]).sides[0][0]
    prior = next(f for f in view.at(unit.cutoff, kind="result") if team in f.data["score"])
    return unit, team, prior, next(t for t in prior.data["score"] if t != team)


def test_a_listing_that_a_result_was_read_with_is_part_of_the_evidence(world):
    """Also where the result names the side itself, and is refused for what the listing says."""
    view, units, _, _ = world
    unit, team, prior, other = earlier(view, units)

    def counted(value, feature):
        changed = told_again(view, lambda f: again(f, value=value) if f.key == prior.key else None)
        return Dataset.build("g", changed, [unit], [feature]).rows[0][0].records

    good = counted(prior.data, wins_before(0))
    assert counted({"score": {team: 2, "x": 1}}, wins_before(0)) == good + 1
    heard = Feature("heard", "how many results of its first side it finds", ("schedule", "result"),
                    lambda r, e: len(r.facts("result", team=team)))  # fmt: skip
    assert counted({"winner": other}, heard) == counted(prior.data, heard) + 1


def test_each_sources_result_is_read_with_its_own_listing(world):
    """Two that disagree on who was to play do not lend each other their sides."""
    view, units, _, _ = world
    unit, team, prior, _ = earlier(view, units)
    (listed,) = (f for f in view.at(unit.cutoff, kind="schedule") if f.event_id == prior.event_id)
    right = Dataset.build("g", view, [unit], [wins_before(0)]).rows[0][0]
    bare = again(prior, value={"winner": max(prior.data["score"], key=prior.data["score"].get)})
    for source in ("another", "second"):
        apart = again(listed, source=source, value={**listed.data, "participants": ["x", "y"]})
        more = [apart, again(prior, source=source, value={"winner": "x"})]
        made = told_again(view, lambda f: bare if f.key == prior.key else None, later=more)
        (cell,) = Dataset.build("g", made, [unit], [wins_before(0)]).rows[0]
        assert (cell.value, cell.why) == (right.value, "")


def test_the_margin_is_from_whichever_source_tells_it(tmp_path):
    view, units, truth = invented(weeks=16, games=25)
    like = min(view.at(LATER, kind="result"), key=lambda f: f.event_id)
    score = like.data["score"]
    data = Dataset.build("g", view, units, [wins_before(0)])
    bare = again(like, source="another", value={"winner": max(score, key=score.get)},
                 received_at=LATER)  # fmt: skip
    found = []
    for n, later in enumerate(([], [bare])):
        register = Register(tmp_path / str(n), clock=Clock())
        entered(register, data, truth)
        found.append(register.open("s", told_again(view, lambda f: None, later=later)).body)
    assert found[0]["margins"] == found[1]["margins"] and like.event_id in found[1]["margins"]


# Who played the game that is graded.


def graded(tmp_path, listed, told, *, cut=False, after=()):
    """The first unit's game opened with its listings changed after sealing and one result told.

    ``listed`` makes the new listings from the old one and its two sides,
    and ``told`` the result's value. With ``cut`` the opening stops once
    it is on record, ``after`` is added, and it is finished.
    """
    view, units, truth = invented()
    unit = units[0]
    result = next(f for f in view.at(LATER, kind="result") if f.event_id == unit.event)
    ledger = Ledger(":memory:")
    ledger.append([Fact.from_dict(f.to_dict()) for f in view.changes(LATER) if f.key != result.key],
                  provenance={"simulated": True})  # fmt: skip
    data = Dataset.build("g", ledger.view(SCOPE), units, [wins_before(0)])
    register = Register(tmp_path, clock=Clock())
    entered(register, data, truth)
    (old,) = (f for f in ledger.view(SCOPE).at(unit.cutoff, kind="schedule")
              if f.event_id == unit.event)  # fmt: skip
    home, away = data.sides[0]
    assert unit.cutoff + timedelta(minutes=5) < data.starts[0] < result.received_at
    more = listed(old, home, away, unit.cutoff + timedelta(minutes=5))
    ledger.append([*more, again(result, value=told(home, away))], provenance={"simulated": True})
    if cut:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(
                module, "_worked_out", lambda *_: (_ for _ in ()).throw(KeyboardInterrupt)
            )
            with pytest.raises(KeyboardInterrupt):
                register.open("s", ledger.view(SCOPE))
        ledger.append(after(old, home, away, LATER), provenance={"simulated": True})
    body = register.open("s", ledger.view(SCOPE)).body
    return body, unit.event


def lists(*sides, source=None):
    """A listing of the game with these sides, by its own source or another."""
    return lambda old, home, away, at: [again(
        old, source=source or old.source, revision=1 if source else old.revision + 1,
        received_at=at, value={**old.data, "participants": [{"home": home, "away": away}.get(
            s, s) for s in sides]})]  # fmt: skip


def unlisted(old, home, away, at):
    return [Fact(scope=old.scope, event_id=old.event_id, source=old.source, kind="schedule",
                 revision=old.revision + 1, received_at=at, withdrawn=True, value=None)]  # fmt: skip


TOLD = {
    "scored": lambda home, other: {"score": {home: 101, other: 95}},
    "winner only": lambda home, other: {"winner": home},
}


@pytest.mark.parametrize("form", TOLD)
@pytest.mark.parametrize(
    "listed, other, why",
    [
        (lambda *_: [], "away", ""),
        (lists("away", "home"), "away", ""),
        (lists("home", "replacement"), "replacement",
         "it was listed with other sides after it was sealed"),
        (lists("home", "replacement", source="second"), "away",
         "its sources differ on who played it"),
        (unlisted, "away", "a result gives only its winner, and nobody lists whom it beat"),
    ],
    ids=["as sealed", "the other way round", "another opponent", "two sources apart", "unlisted"],
)  # fmt: skip
def test_a_game_is_graded_only_between_the_sides_it_was_sealed_with(
    tmp_path, form, listed, other, why
):
    """Whatever form its result has. A bare winner does not say whom it beat, so a listing must."""
    if listed is unlisted and form == "scored":
        why = ""  # The score names both sides.
    beaten = lambda home, away: TOLD[form](home, {"away": away}.get(other, other))  # noqa: E731
    body, event = graded(tmp_path, listed, beaten)
    if why:
        assert event not in body["outcomes"] and body["void"] == {why: 1}
    else:
        # In the order it was sealed, whatever order it is listed in.
        assert body["outcomes"][event] is True and not body["void"]
        assert body["margins"].get(event) == (6 if form == "scored" else None)


def test_what_is_listed_after_the_outcomes_were_opened_changes_nothing(tmp_path):
    """Opened, cut short, and finished from the records as they were when it was opened."""
    whole, event = graded(tmp_path / "a", lambda *_: [], TOLD["winner only"])
    other = lists("home", "replacement")
    cut, _ = graded(tmp_path / "b", lambda *_: [], TOLD["winner only"], cut=True, after=other)
    assert cut == whole and cut["outcomes"][event] is True


# A game put off with no new time.


def postponed(view, event, at):
    """A game put off with no new time an hour before ``at``, and set again with its old one."""
    (listed,) = (f for f in view.at(at, kind="schedule") if f.event_id == event)
    off = again(listed, revision=listed.revision + 1, received_at=at - timedelta(hours=2),
                value={"status": "postponed", "participants": listed.data["participants"]})  # fmt: skip
    back = again(listed, revision=listed.revision + 2, received_at=at - timedelta(hours=1))
    return [off, back]


def test_a_game_put_off_for_a_while_breaks_no_other(world):
    view, units, _, _ = world
    target, other = units[:2]
    made = told_again(view, lambda f: None, later=postponed(view, other.event, target.cutoff))
    good = Dataset.build("g", view, [target], [wins_before(0)])
    assert Dataset.build("g", made, [target], [wins_before(0)]).rows == good.rows


def test_a_game_with_no_start_has_no_outcome_until_it_has_one_again(world):
    """Before, while and after it was put off. Each unit alone is what it is among the others."""
    view, units, _, _ = world
    unit = units[-1]
    team = Dataset.build("g", view, [unit], [wins_before(0)]).sides[0][0]
    played = max((f for f in view.at(unit.cutoff, kind="result") if team in f.data["score"]),
                 key=lambda f: f.received_at)  # fmt: skip
    then = played.received_at + timedelta(hours=3)
    made = told_again(view, lambda f: None, later=postponed(view, played.event_id, then))
    for minutes, gone in ((-150, False), (-90, True), (0, False)):
        at = then + timedelta(minutes=minutes)
        one = Unit(unit.event, at)
        crowd = [one, *(u for u in units[-30:-1] if u.cutoff > at)]
        alone = Dataset.build("g", made, [one], [wins_before(0)])
        among = Dataset.build("g", made, crowd, [wins_before(0)])
        assert among.rows[among.units.index(one)] == alone.rows[0] and not alone.impossible
        right = Dataset.build("g", view, [one], [wins_before(0)]).rows[0][0]
        cell = alone.rows[0][0]
        # While it has no start, its result is held back and nothing more.
        assert (cell.records < right.records) is gone
        assert (cell == right) is not gone


def test_a_game_to_be_forecast_with_no_start_is_refused_with_why(world):
    view, units, _, _ = world
    target = units[5]
    made = told_again(view, lambda f: None, later=postponed(view, target.event, target.cutoff))
    while_off = Unit(target.event, target.cutoff - timedelta(minutes=90))
    with pytest.raises(ValueError, match=f"{target.event} had no start at .*: it was postponed"):
        Dataset.build("g", made, [while_off], [wins_before(0)])
    assert Dataset.build("g", made, [target], [wins_before(0)]).rows


def test_what_is_said_of_a_game_put_off_is_still_of_a_game_to_come(world):
    """Such as who will miss it. Having no start is no reason to think that it began."""
    view, units, _, _ = world
    target, other = units[:2]
    gap = target.cutoff - timedelta(minutes=90)
    (listed,) = (f for f in view.at(gap, kind="schedule") if f.event_id == other.event)
    out = again(listed, kind="availability", revision=1, received_at=gap - timedelta(minutes=10),
                value={"players": {}})  # fmt: skip
    made = told_again(view, lambda f: None,
                      later=[*postponed(view, other.event, target.cutoff), out])  # fmt: skip
    peek = Feature("peek", "what is said of who plays", ("schedule", "availability"),
                   lambda r, e: len(r.facts("availability")))  # fmt: skip
    for at in (gap, target.cutoff):
        with pytest.raises(ValueError, match=f"availability of {other.event}, which has not begun"):
            Dataset.build("g", made, [Unit(target.event, at)], [peek])
