"""Every result as it was told, however seldom anybody looks, and what each telling moved."""

import json
import random
import re
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")

from statseye import Ledger
from statseye.core import Fact, stamp
from statseye.engine.grammar import Action
from statseye.engine.intake import BOARD
from statseye.engine.season import chronicle, server
from statseye.engine.season.application import Application, causes
from statseye.engine.season.places import league
from statseye.engine.season.server import page
from statseye.engine.season.timeline import Projector, Records

GAME, OTHER = "game-04-2", "game-04-1"
"""Two of one evening. The second has its result told the wrong way round at first."""
TEAMS = ("alder-bay", "brinmouth", "corran", "dunmere")


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    return league(tmp_path_factory.mktemp("base") / "base.sqlite")


@pytest.fixture(scope="module")
def facts(place):
    (source,) = place.records.sources
    return list(source.ledger.view(source.scope).changes(place.end))


def altered(place, facts, path, sources=("invented",)):
    """The same place with other records, and perhaps a second source after the first."""
    (source,) = place.records.sources
    with Ledger(path) as ledger:
        ledger.append(facts, provenance={"simulated": True})
    rules = place.records.competition

    def opened():
        return Records(rules, [replace(source, ledger=Ledger(path), source=x) for x in sources])

    return replace(place, open=opened)


def result(like, revision, after, score=None):
    """One more word on a game, some minutes after another. Without a score it is taken back."""
    said = {k: getattr(like, k) for k in ("scope", "event_id", "source", "kind")}
    at = like.received_at + timedelta(minutes=after)
    value = {"withdrawn": True, "value": None} if score is None else {"value": {"score": score}}
    return Fact(**said, revision=revision, received_at=at, **value)


def only(facts, id, kind):
    return [f for f in facts if f.event_id == id and f.kind == kind]


def without(facts, id, kind="result"):
    return [f for f in facts if (f.event_id, f.kind) != (id, kind)]


def words(place, since, until, **how):
    one, two = (place.records.read(t).season for t in (since, until))
    return place.records.results(one, two, **how)


def said(found):
    return [(w.at, w.fixture.id, w.fixture.result) for w in found]


# What was told.


def one_by_one(place, id, since, until):
    """The season read at every moment at which anything came in, and each change of a result."""
    source = place.records.sources[0]
    view = source.ledger.view(source.scope)
    times = sorted({f.available_at for f in view.changes(until) if f.available_at > since})
    given = min((f.available_at for f in view.changes(until, kind="result", event_id=id)
                 if f.available_at > since), default=None)  # fmt: skip
    # One that no source lists has no result.
    known = lambda t: (f := place.records.read(t).season._by_id.get(id)) and f.result  # noqa: E731
    last, found = known(since), []
    rows = [(t, known(t)) for t in times]
    right = dict(rows).get(given)
    for n, (t, r) in enumerate(rows):
        # What the play list says counts if it stays so until the result is there.
        if given and t < given and any(q != right for s, q in rows[n:] if s < given):
            continue
        if r != last:
            found.append((t, id, r))
            last = r
    return found


def board(like, revision, at, home, away):
    return Fact(scope=like.scope, event_id=like.event_id, source=like.source, kind=BOARD,
                revision=revision, received_at=at, value={"home": home, "away": away})  # fmt: skip


def relisted(like, revision, at, status, source=None):
    return Fact(scope=like.scope, event_id=like.event_id, source=source or like.source,
                kind="schedule", revision=revision, received_at=at,
                value={**like.data, "status": status})  # fmt: skip


def mixed(facts, rng, sources):
    """The records with one game told in every wrong way there is, and when it was played."""
    acts = only(facts, GAME, "action")
    (right,), (listed,) = (only(facts, GAME, k) for k in ("result", "schedule"))
    over = max(f.received_at for f in acts)
    then = lambda: over + timedelta(minutes=rng.randrange(1, 45))  # noqa: E731
    rest = [f for f in facts if f.event_id != GAME] + [listed, *acts]
    for f in rng.sample([f for f in acts if Action.of(f).points], rng.randrange(3)):
        a = Action.of(f)
        late = over + timedelta(minutes=rng.randrange(-2, 30))
        rest.append(replace(a, points=1 + a.points % 3, revision=2, available_at=late)
                    .fact(f.source))  # fmt: skip
    if rng.random() < 0.4:
        end = max(acts, key=lambda f: Action.of(f).sequence)
        gone = {k: getattr(end, k) for k in ("scope", "event_id", "source", "kind", "subject")}
        rest.append(Fact(**gone, revision=2, received_at=over + timedelta(minutes=3),
                         withdrawn=True, value=None))  # fmt: skip
        rest.append(replace(Action.of(end), revision=3,
                            available_at=over + timedelta(minutes=6)).fact(end.source))  # fmt: skip
    score = right.data["score"]
    home, away = (score[t] for t in listed.data["participants"])
    if rng.random() < 0.4:
        for n, at in enumerate(sorted({then() for _ in range(3)})):
            rest.append(board(right, n + 1, at, *rng.choice([(home, away), (away, home)])))
    if rng.random() < 0.3:
        for n, at in enumerate(sorted({then() for _ in range(2)})):
            rest.append(relisted(listed, n + 2, at, ("postponed", "scheduled")[n]))
    elif rng.random() < 0.4:
        for n, at in enumerate(sorted({then() for _ in range(rng.randrange(1, 4))})):
            again = relisted(listed, n + 2, at, "scheduled")
            rest.append(again if n % 2 else replaced(again, withdrawn=True, value=None))
    ways = [score, dict(zip(score, reversed(score.values()), strict=True)), None]
    for source in sources:
        if source != right.source:
            rest.append(relisted(listed, 1, listed.received_at, "scheduled", source))
        for n, at in enumerate(sorted({then() for _ in range(rng.randrange(4))})):
            said = ways[0] if not n else rng.choice(ways)
            rest.append(replaced(result(right, n + 1, 0, said), received_at=at, source=source))
    return rest, sorted(f.received_at for f in acts)[-25], over + timedelta(minutes=50)


def replaced(fact, **how):
    names = ("scope", "event_id", "source", "kind", "revision", "received_at", "withdrawn")
    value = None if fact.withdrawn or how.get("withdrawn") else fact.data
    return Fact(**{**{k: getattr(fact, k) for k in names}, "value": value, **how})


@pytest.mark.parametrize("sources", [("invented",), ("invented", "second"), ("second", "invented")],
                         ids=len)  # fmt: skip
@pytest.mark.parametrize("seed", range(14))
def test_results_are_those_of_a_reading_at_every_moment(place, facts, tmp_path, seed, sources):
    """With a play list corrected, its end taken back, scoreboards, and results told and dropped."""
    rest, since, until = mixed(facts, random.Random(seed), sources)
    made = altered(place, rest, tmp_path / "made.sqlite", sources)
    assert said(words(made, since, until, only=GAME)) == one_by_one(made, GAME, since, until)
    assert [x for x in said(words(made, since, until)) if x[1] == GAME] == one_by_one(
        made, GAME, since, until)  # fmt: skip


@pytest.mark.parametrize("how", ["more after the end", "the end taken back, and more", "no end"])
def test_the_end_of_a_play_list_is_found_where_it_came(place, facts, tmp_path, how):
    """Whatever comes in after it, and though nobody else says how the game ended."""
    acts = only(facts, GAME, "action")
    end = max(acts, key=lambda f: Action.of(f).sequence)
    a, over = Action.of(end), end.received_at
    minutes = lambda n: over + timedelta(minutes=n)  # noqa: E731
    more = [replace(a, sequence=a.sequence + n, kind="play", key=None, revision=1,
                    available_at=minutes(5 * n)).fact(end.source) for n in (1, 2)]  # fmt: skip
    gone = {k: getattr(end, k) for k in ("scope", "event_id", "source", "kind", "subject")}
    back = Fact(**gone, revision=2, received_at=minutes(3), withdrawn=True, value=None)
    other = replace(a, kind="play", revision=2, available_at=minutes(3)).fact(end.source)
    extra = {"more after the end": more, "no end": [other],
             "the end taken back, and more": [back, *more]}[how]  # fmt: skip
    made = altered(place, [*without(facts, GAME), *extra], tmp_path / "made.sqlite")
    since, until = over - timedelta(minutes=5), minutes(30)
    found = one_by_one(made, GAME, since, until)
    assert found[0][0] == over and found[0][2] is not None
    if how != "more after the end":
        assert found[1:] == [(minutes(3), GAME, None)]
    assert said(words(made, since, until, only=GAME)) == found


def test_a_game_called_off_after_its_result_has_it_no_more(place, facts, tmp_path):
    """Where nothing new was said of the result itself."""
    (right,), (listed,) = (only(facts, GAME, k) for k in ("result", "schedule"))
    at = right.received_at + timedelta(hours=1)
    made = altered(place, [*facts, relisted(listed, 2, at, "cancelled")], tmp_path / "made.sqlite")
    since, until = right.received_at, at + timedelta(hours=1)
    found = one_by_one(made, GAME, since, until)
    assert found == [(at, GAME, None)] == said(words(made, since, until, only=GAME))
    assert [x for x in said(words(made, since, until)) if x[1] == GAME] == found


def test_there_are_games_in_which_each_of_those_things_happens(place, facts, tmp_path):
    """The end of a play list counts where no result says otherwise, also when it changes."""
    acts = only(facts, GAME, "action")
    (right,) = only(facts, GAME, "result")
    over, rest = max(f.received_at for f in acts), without(facts, GAME)
    last = max((f for f in acts if Action.of(f).points), key=lambda f: Action.of(f).sequence)
    a = Action.of(last)
    late = replace(a, points=1 + a.points % 3, revision=2, available_at=over + timedelta(hours=1))
    since, until = over - timedelta(minutes=5), over + timedelta(hours=2)
    made = altered(place, [*rest, late.fact(last.source)], tmp_path / "a.sqlite")
    found = words(made, since, until, only=GAME)
    assert [w.at for w in found] == [over, over + timedelta(hours=1)]
    assert found[0].fixture.result == place.records.read(place.end).season.fixture(GAME).result
    assert found[1].fixture.result != found[0].fixture.result
    # With a result that agrees with the list it counts from when the list ended.
    (w,) = words(place, since, until, only=GAME)
    assert w.at == over < right.received_at
    # One that does not is the first word on the game, and not a correction of the list.
    (wrong, put_right) = words(
        place, *(only(facts, OTHER, "result")[0].received_at + timedelta(hours=h) for h in (-1, 30)),
        only=OTHER)  # fmt: skip
    one, two = only(facts, OTHER, "result")
    assert (wrong.at, put_right.at) == (one.received_at, two.received_at)
    assert wrong.fixture.result == put_right.fixture.result.turned()


def test_a_stretch_has_what_its_parts_have(place, facts, tmp_path):
    score = only(facts, OTHER, "result")[1].data["score"]
    other = dict(zip(score, reversed(score.values()), strict=True))
    like = only(facts, OTHER, "result")[0]
    told = [
        result(like, n + 1, 15 * n, s) for n, s in enumerate((other, score, None, other, score))
    ]
    # Without a play list, which would say who won while the result is taken back.
    rest = without(without(facts, OTHER), OTHER, "action")
    made = altered(place, [*rest, *told], tmp_path / "made.sqlite")
    start, end = like.received_at - timedelta(hours=1), like.received_at + timedelta(hours=40)
    whole = said(words(made, start, end))
    assert [x[0] for x in whole if x[1] == OTHER] == [f.received_at for f in told]
    assert [r and r.winner for _, id, r in whole if id == OTHER] == [-1, 1, None, -1, 1]
    for step in (timedelta(minutes=7), timedelta(minutes=40), timedelta(hours=11)):
        parts, at = [], start
        while at < end:
            parts += said(words(made, at, min(at + step, end)))
            at += step
        assert parts == whole


# What it moved.


def steps(place, since, until, draws=400):
    """The pieces between two times, and both seasons."""
    projector = Projector(place.records, place.provider, draws=draws, seed=42)
    one, two = (projector.future(projector.at(t)) for t in (since, until))
    told = place.records.results(one.season, two.season)
    return causes(one, two, place.provider, told), one, two


def adds_up(found, one, two):
    for what in found[0]["by"]:
        for t in TEAMS:
            change = sum(sum(x["by"].get(what, {}).get(t, [0, 0])[:2]) for x in found)
            before, after = (
                chronicle._share(q, chronicle._asked(q, t)[what])[0] for q in (one, two)
            )
            assert change == pytest.approx(after - before, abs=5e-6)


@pytest.mark.parametrize(
    "then, kinds, winners",
    [
        ([1], ["results", "revisions"], [-1, 1]),
        ([1, -1], ["results", "revisions", "revisions"], [-1, 1, -1]),
        ([0, 1], ["results", "revisions", "results"], [-1, None, 1]),
    ],
    ids=["after 15 minutes", "and back to what it was", "taken back in between"],
)
def test_every_correction_is_a_piece_of_its_own(place, facts, tmp_path, then, kinds, winners):
    score = only(facts, OTHER, "result")[1].data["score"]
    other = dict(zip(score, reversed(score.values()), strict=True))
    like = only(facts, OTHER, "result")[0]
    ways = {1: score, -1: other, 0: None}
    told = [like, *(result(like, n + 2, 15 * (n + 1), ways[w]) for n, w in enumerate(then))]
    rest = without(without(facts, OTHER), OTHER, "action")
    made = altered(place, [*rest, *told], tmp_path / "made.sqlite")
    since, until = like.received_at - timedelta(minutes=30), like.received_at + timedelta(hours=10)
    found, one, two = steps(made, since, until)
    mine = [x for x in found if x["fixture"] == OTHER]
    assert [x["kind"] for x in mine] == kinds
    assert [x["winner"] for x in mine] == winners
    assert [x["score"] is None for x in mine] == [w is None for w in winners]
    adds_up(found, one, two)
    # Nobody who comes later changes what the first did.
    early, *_ = steps(made, since, like.received_at + timedelta(minutes=1))
    first = next(x for x in early if x["fixture"] == OTHER)
    assert first == mine[0] and any(first["by"]["champion"].values())
    # Back where it was, nothing is left of the two of them.
    if then == [1, -1]:
        a, b = (x["by"]["champion"] for x in mine[1:])
        assert any(a.values())
        for t in TEAMS:
            gone = sum(a.get(t, [0, 0])[:2]) + sum(b.get(t, [0, 0])[:2])
            assert gone == pytest.approx(0, abs=2e-6)


@pytest.mark.parametrize("minutes", [15, 60 * 24])
def test_the_pages_show_the_first_word_and_what_it_was_worth(place, facts, tmp_path, minutes):
    one, two = only(facts, OTHER, "result")
    late = result(one, 2, minutes, two.data["score"])
    made = altered(place, [*without(facts, OTHER), one, late], tmp_path / "made.sqlite")
    app = Application([made])

    def at(after):
        return app.select({"cutoff": one.received_at + timedelta(minutes=after), "draws": 400})

    for team in TEAMS:
        stakes = [app.answer("game", at(t), id=OTHER, team=team)["data"]["stake"]
                  for t in (1, minutes + 5, minutes + 60 * 30)]  # fmt: skip
        assert {x["told"] for x in stakes} == {-1}
        assert stakes[0]["worth"] == stakes[1]["worth"] == stakes[2]["worth"]
    rows = app.answer("trace", at(minutes + 5), team="dunmere", back=3)["data"]
    mine = [x for x in rows["steps"] if x["fixture"] == OTHER]
    assert [(x["kind"], x["winner"]) for x in mine] == [("results", -1), ("revisions", 1)]
    assert mine[0]["score"] == mine[1]["score"][::-1] and mine[0]["told"] < mine[1]["told"]
    assert rows["left"] == pytest.approx(0, abs=1e-5)


def test_the_season_in_full_has_a_correction_of_the_same_day_too(place, facts, tmp_path):
    one, two = only(facts, OTHER, "result")
    late = result(one, 2, 15, two.data["score"])
    made = altered(place, [*without(facts, OTHER), one, late], tmp_path / "made.sqlite")
    app = Application([made])
    s = app.select({"cutoff": one.received_at + timedelta(days=2), "draws": 100})
    body = json.loads(re.search(r'id="data">(.*?)</script>', page(app, s, "chronicle"), re.S)[1])
    (mine,) = [m for m in ([x for x in d["steps"] if x["fixture"] == OTHER]
                           for d in body["steps"]) if m]  # fmt: skip
    assert [(x["kind"], x["winner"]) for x in mine] == [("results", -1), ("revisions", 1)]
    assert [x["at"] for x in mine] == [stamp(one.received_at), stamp(late.received_at)]


def test_a_game_listed_another_way_has_no_new_result(place, facts):
    """Such as by one source more. It is named with what else changed."""
    before = place.records.read(only(facts, OTHER, "result")[1].received_at).season
    f = before.fixture(OTHER)
    moved = replace(f, starts=f.starts + timedelta(hours=1))
    after = replace(before, fixtures=tuple(moved if g.id == OTHER else g for g in before.fixtures))
    news = chronicle._news(before, after, False)
    words, others = chronicle._words(
        *(SimpleNamespace(season=s) for s in (before, after)), news, []
    )
    assert not words and others["schedule"] == {OTHER}
    # A result that nothing says when it was told is put in all the same.
    other = replace(f, result=f.result.turned())
    after = replace(before, fixtures=tuple(other if g.id == OTHER else g for g in before.fixtures))
    news = chronicle._news(before, after, False)
    (word,), _ = chronicle._words(
        *(SimpleNamespace(season=s) for s in (before, after)), news, [])  # fmt: skip
    assert word.fixture == other


def unlisted(facts, *minutes, after):
    """A game's listing taken off and put back by turns, so many minutes after a time."""
    (listed,) = only(facts, GAME, "schedule")
    ways = [{"withdrawn": True, "value": None}, {}]
    return [replaced(listed, revision=n + 2, received_at=after + timedelta(minutes=m), **ways[n % 2])
            for n, m in enumerate(minutes)]  # fmt: skip


def test_a_game_taken_off_the_schedule_and_put_back_is_two_steps(place, facts, tmp_path):
    """For the game, for the league, in one stretch and in two that meet while it is off."""
    (right,) = only(facts, GAME, "result")
    off, back = (right.received_at + timedelta(minutes=m) for m in (5, 10))
    made = altered(place, [*facts, *unlisted(facts, 5, 10, after=right.received_at)],
                   tmp_path / "made.sqlite")  # fmt: skip
    since, until = right.received_at, back + timedelta(seconds=1)
    ended = place.read(since).season.fixture(GAME).result
    both = [(off, False, None), (back, True, ended)]
    shown = lambda found: [(w.at, w.listed, w.fixture.result)  # noqa: E731
                           for w in found if w.fixture.id == GAME]  # fmt: skip
    assert shown(words(made, since, until)) == both == shown(words(made, since, until, only=GAME))
    middle = off + timedelta(minutes=2)
    assert GAME not in made.read(middle).season._by_id
    for how in ({}, {"only": GAME}):
        assert shown(words(made, since, middle, **how)) == both[:1]
        assert shown(words(made, middle, until, **how)) == both[1:]
    found, one, two = steps(made, since, until)
    mine = [x for x in found if x["fixture"] == GAME]
    assert [(x["kind"], x["winner"], x["listed"]) for x in mine] == [
        ("revisions", None, False), ("results", ended.winner, True)]  # fmt: skip
    assert mine[0]["sides"] == list(place.read(since).season.fixture(GAME).sides)
    adds_up(found, one, two)


def test_a_game_that_comes_and_goes_between_two_looks_is_told_too(place, facts, tmp_path):
    """Neither look has it on the schedule, and it had a result for a while."""
    (right,) = only(facts, GAME, "result")
    (listed,) = only(facts, GAME, "schedule")
    over = max(f.received_at for f in only(facts, GAME, "action"))
    since, until = over - timedelta(minutes=1), right.received_at + timedelta(hours=1)
    rest = [f for f in facts if f.event_id != GAME]
    rest += [replaced(listed, received_at=since + timedelta(seconds=30)), right,
             *unlisted(facts, 5, after=right.received_at)]  # fmt: skip
    made = altered(place, rest, tmp_path / "made.sqlite")
    assert all(GAME not in made.read(t).season._by_id for t in (since, until))
    found = [w for w in words(made, since, until) if w.fixture.id == GAME]
    assert [(w.at, w.listed) for w in found] == [
        (right.received_at, True), (right.received_at + timedelta(minutes=5), False)]  # fmt: skip


@pytest.mark.parametrize("lacks", ["action", "result"])
def test_a_game_put_back_has_the_result_it_had_before(place, facts, tmp_path, lacks):
    """Known from its result or only from its play list, and off the schedule at the first look."""
    over = only(facts, GAME, "result")[0].received_at
    rest = without(facts, GAME, lacks)
    made = altered(place, [*rest, *unlisted(facts, 5, 10, after=over)], tmp_path / "made.sqlite")
    since, until = over + timedelta(minutes=7), over + timedelta(minutes=30)
    ended = place.read(since).season.fixture(GAME).result
    right = [(over + timedelta(minutes=10), GAME, ended)]
    assert [x for x in said(words(made, since, until)) if x[1] == GAME] == right
    assert said(words(made, since, until, only=GAME)) == right


@pytest.mark.parametrize("sources", [("invented", "second"), ("second", "invented")], ids=len)
def test_one_source_that_lists_a_game_for_a_while_is_heard_for_that_while(
    place, facts, tmp_path, sources
):
    """Another lists it all along and tells nothing of how it ended."""
    over = only(facts, GAME, "result")[0].received_at
    (listed,) = only(facts, GAME, "schedule")
    rest = [*without(facts, GAME), relisted(listed, 1, listed.received_at, "scheduled", "second"),
            *unlisted(facts, 5, 10, 20, after=over)]  # fmt: skip
    made = altered(place, rest, tmp_path / "made.sqlite", sources)
    since, until = over + timedelta(minutes=7), over + timedelta(minutes=30)
    right = one_by_one(made, GAME, since, until)
    assert [(t, r and r.winner) for t, _, r in right] == [
        (over + timedelta(minutes=10), right_winner(place)), (over + timedelta(minutes=20), None)]  # fmt: skip
    assert [x for x in said(words(made, since, until)) if x[1] == GAME] == right
    assert said(words(made, since, until, only=GAME)) == right


def test_a_final_taken_off_the_schedule_is_played_again_from_then_on(place, facts, tmp_path):
    """The season without the game, and not one with a game in it that nobody can play."""
    id = "1-4-game-2"
    (right,), (listed,) = (only(facts, id, k) for k in ("result", "schedule"))
    off = replaced(listed, revision=2, received_at=right.received_at + timedelta(minutes=5),
                   withdrawn=True, value=None)  # fmt: skip
    made = altered(place, [*facts, off], tmp_path / "made.sqlite")
    since, until = (right.received_at + timedelta(minutes=m) for m in (1, 6))
    found, one, two = steps(made, since, until)
    # The other semifinal is under way, and what it did is apart.
    step, _, rest = found
    assert (step["fixture"], step["listed"], "why" in step) == (id, False, False)
    assert any(step["by"].values())
    adds_up(found, one, two)
    assert rest["kind"] == "other"
    # What is left over, such as by other strengths, names it only where it is no step of its own.
    strengths = chronicle.Strengths.learned(one.season, scale=5.0, home=2.0)
    told = made.records.results(one.season, two.season)
    for words_, named in ((told, False), ([], True)):
        *_, left = chronicle._steps(one, two, lambda season: strengths, ["champion"], words_)[
            "steps"
        ]
        assert left["kind"] == "other" and (left["news"].get("taken back") == [id]) is named
    # And the pages have its sides, since they may have no such game.
    app = Application([made])
    s = app.select({"cutoff": until + timedelta(hours=1), "draws": 400})
    rows = app.answer("trace", s, team="corran", back=2)["data"]["steps"]
    (mine,) = (x for x in rows if x["fixture"] == id and not x["listed"])
    assert mine["sides"] == list(place.read(since).season.fixture(id).sides)


@pytest.mark.parametrize("back", [(), (30,)], ids=["for good", "and put back"])
def test_the_pages_tell_of_a_game_no_longer_listed(place, facts, tmp_path, back):
    (right,) = only(facts, GAME, "result")
    made = altered(place, [*facts, *unlisted(facts, 5, *back, after=right.received_at)],
                   tmp_path / "made.sqlite")  # fmt: skip
    app = Application([made])
    s = app.select({"cutoff": right.received_at + timedelta(days=2), "draws": 100})
    body = json.loads(re.search(r'id="data">(.*?)</script>', page(app, s, "chronicle"), re.S)[1])
    game = body["games"][GAME]
    assert [r[2] for r in game["results"]][:2] == [right_winner(place), None]
    assert game.get("gone", False) == (not back)
    if back:
        mine = [x for d in body["steps"] for x in d["steps"] if x["fixture"] == GAME]
        assert [(x["kind"], x["listed"]) for x in mine] == [
            ("results", True), ("revisions", False), ("results", True)]  # fmt: skip
        assert mine[1]["sides"] == [game["home"], game["away"]]
    else:
        # Four teams that owe each other games cannot end a season with one of them missing.
        assert body["projections"][-1]["refused"]
    # It has a page where it is listed, and where it is not it is said to be no game of this season.
    if back:
        assert app.answer("game", s, id=GAME)["data"]["possessions"]
    else:
        with pytest.raises(KeyError, match="no fixture"):
            app.answer("game", s, id=GAME)


def right_winner(place):
    return place.read(place.end).season.fixture(GAME).result.winner


@pytest.mark.parametrize("hours", [2, -1], ids=["two hours before", "after it began"])
def test_a_game_listed_late_has_all_its_pages(place, facts, tmp_path, hours):
    """Such as a playoff game that is set the same afternoon. No noon before it knows of it."""
    id = "1-4-game-2"
    (listing,) = only(facts, id, "schedule")
    starts = place.read(place.end).season.fixture(id).starts
    late = replaced(listing, received_at=starts - timedelta(hours=hours))
    made = altered(place, [late if f is listing else f for f in facts], tmp_path / "made.sqlite")
    for after in (timedelta(hours=6), timedelta(days=1)):
        app = Application([made])
        s = app.select({"cutoff": starts + after, "draws": 200})
        told = app.answer("game", s, id=id, team="corran")["data"]
        assert told["possessions"] and told["stake"]["worth"] is not None
        there = app.answer("outcome", s, id=id, team="corran")["data"]
        assert there["stake"] == told["stake"]


def test_what_a_game_was_worth_is_of_the_day_its_result_first_came(place, facts, tmp_path):
    """Also when it was corrected days after."""
    one, two = only(facts, OTHER, "result")
    late = result(one, 2, 3 * 24 * 60, two.data["score"])
    plain = Application([altered(place, [*without(facts, OTHER), one], tmp_path / "a.sqlite")])
    made = Application([altered(place, [*without(facts, OTHER), one, late], tmp_path / "b.sqlite")])
    told = []
    for app in (plain, made):
        s = app.select({"cutoff": late.received_at + timedelta(days=1), "draws": 400})
        told.append(app.answer("game", s, id=OTHER, team="corran")["data"]["stake"])
    assert told[0] == told[1] and told[0]["told"] == -1


def test_the_last_word_on_a_game_is_put_in_as_it_stands_now(place, facts):
    """In the order they were told, also where one was not among those that were handed in."""
    after = place.records.read(only(facts, OTHER, "result")[1].received_at).season
    over = sorted((f for f in after.fixtures if f.result), key=lambda f: f.known_at)
    one, two = over[0], over[-1]
    blank = {f.id: replace(f, status="upcoming", result=None, known_at=None) for f in (one, two)}
    before = replace(after, fixtures=tuple(blank.get(f.id, f) for f in after.fixtures))
    news = chronicle._news(before, after, False)
    stale = replace(two, starts=two.starts - timedelta(hours=1))
    found, _ = chronicle._words(*(SimpleNamespace(season=s) for s in (before, after)), news,
                                [chronicle.Word(two.known_at, stale)])  # fmt: skip
    assert [w.fixture for w in found] == [one, two]


def test_the_explorer_in_full_follows_a_game_without_its_own_end(place, monkeypatch):
    """The last four finished games, each with the chances there were when it began."""
    app, seen = Application([place]), []
    real = app._beforehand

    def beforehand(where, season, f):
        seen.append((f.id, real(where, season, f)))
        return seen[-1][1]

    monkeypatch.setattr(app, "_beforehand", beforehand)
    used, plays = [], server._plays
    monkeypatch.setattr(server, "_plays", lambda given, season, f: (
        used.append((f.id, given)), plays(given, season, f))[1])  # fmt: skip
    page(app, app.select({"draws": 100}), "explorer")
    assert len(seen) == 4 and [x for x in used if x[0] in dict(seen)] == seen


def test_a_game_without_a_start_is_not_followed_with_its_own_end(place, facts):
    seen = []
    made = replace(place, provider=lambda season: (seen.append(season), place.provider(season))[1])
    app = Application([made])
    season = made.read(only(facts, OTHER, "result")[1].received_at).season
    app._beforehand(made, season, replace(season.fixture(OTHER), starts=None))
    assert seen and all(s.fixture(OTHER).result is None for s in seen)


@pytest.mark.parametrize("more", [0, 1])
def test_a_noon_between_the_play_list_and_the_result_loses_neither(place, facts, tmp_path, more):
    """The game is over by its list when the day is looked at, and its result comes after.

    Also where the result has a point more than the list came to.
    """
    over = max(f.received_at for f in only(facts, GAME, "action"))
    (right,) = only(facts, GAME, "result")
    score = {t: n + more * (t == "corran") for t, n in right.data["score"].items()}
    kept = [*without(facts, GAME), result(right, 1, 0, score)]
    made = altered(place, kept, tmp_path / "made.sqlite")
    app = Application([made])
    s = app.select({"cutoff": right.received_at + timedelta(days=2), "draws": 400})
    real = app._noons

    def noons(place, cutoff):
        day = timedelta(days=1)
        between = over + (right.received_at - over) / 2
        return [t for t in (between - day, between, between + day) if t <= cutoff]

    assert real(made, s.cutoff)
    app._noons = noons
    for shown in (s, app.select({"cutoff": right.received_at, "draws": 400})):
        told = app.answer("game", shown, id=GAME, team="corran")["data"]["stake"]
        assert told["told"] == -1 and told["worth"] != 0
