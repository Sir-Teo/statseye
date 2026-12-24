"""A season gone by behind a clock: nothing later gets past it, and what was said stays said."""

import http.client
import json
import os
import re
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")

from statseye import Fact, Ledger
from statseye.core import canonical, instant, stamp
from statseye.engine.future import EventKey, Unsupported
from statseye.engine.identity import Identity, Ref
from statseye.engine.season import server as web
from statseye.engine.season import travel as module
from statseye.engine.season.__main__ import main
from statseye.engine.season.application import Application
from statseye.engine.season.places import exhibit, league
from statseye.engine.season.server import PAGES, Server, respond
from statseye.engine.season.snapshot import Result
from statseye.engine.season.timeline import Records, Source
from statseye.engine.season.travel import (
    FREE,
    NEVER,
    OWN,
    Ahead,
    Clock,
    Journal,
    Timed,
    Traveller,
    ahead,
    clocked,
    openings,
    picks,
    questions,
    returns,
    rounds,
    settled,
    standing,
    warnings,
)
from statseye.engine.season.views import VIEWS

DRAWS = 200
DAY = datetime(2026, 12, 19, 20, 0, tzinfo=timezone(timedelta(hours=-5)))


@pytest.fixture(scope="module")
def four(tmp_path_factory):
    return league(tmp_path_factory.mktemp("four") / "four.sqlite")


@pytest.fixture(scope="module")
def soccer(tmp_path_factory):
    return exhibit(tmp_path_factory.mktemp("soccer") / "soccer.sqlite", "soccer")


class Wall:
    """A clock on the wall that is moved by hand."""

    def __init__(self):
        self.now = DAY

    def __call__(self):
        return self.now


def travel(place, at=None, *, team=None, what=None, remembers="no", **how):
    """Somebody on a season, with a round begun where a day is given."""
    how.setdefault("warm", False)
    app = Traveller([place], **how)
    if at is not None:
        app.act({"do": "begin", "at": at})
        rules = place.records.competition
        app.act({"do": "choose", "team": team or rules.ids[0], "remembers": remembers,
                 "what": what or questions(rules)[0]["what"]})  # fmt: skip
    return app


def noons(place, *days):
    """Noon some days after a season begins, by its own clock."""
    rules = place.records.competition
    first = min(f.starts for f in place.read(place.start).season.fixtures if f.starts)
    zone = Clock(first, rules.zone).zone
    return [stamp(module._noon(first.astimezone(zone).date() + timedelta(days=d), zone))
            for d in days]  # fmt: skip


def seen(app, view="travel", **more):
    s = app.select({"draws": DRAWS})
    return app.answer(view, s, **more)["data"]


def say(app, chance=0.5, **more):
    return app.act({"do": "estimate", "chance": chance, "change": "a defeat", **more})["data"]


def refused(text, call, *given, **how):
    with pytest.raises((Unsupported, ValueError, KeyError)) as why:
        call(*given, **how)
    assert text in str(why.value), str(why.value)
    return str(why.value)


# The clock.


def test_nothing_is_read_past_the_clock(four):
    (at, later) = (instant(x) for x in noons(four, 6, 9))
    clock = Clock(at, "America/New_York")
    records = Timed(four.open(), clock)
    season = records.read(at).season
    assert season.cutoff == at and season.settled
    free = four.open()
    far = free.read(later).season
    assert len(far.settled) > len(season.settled)
    for call in (
        lambda: records.read(later),
        lambda: records.read(at + timedelta(microseconds=1)),
        lambda: records.results(season, far),
        lambda: records.between(at, later),
        lambda: records.arrived(None, (later, records.watermarks())),
    ):
        with pytest.raises(Ahead, match=r"the clock here stands at noon on \w+ \d+, 2026"):
            call()
    # Nor where the later season is brought along, and nothing in between has to be read for it.
    word = free.results(season, far)[0]
    clock.now = word.at - timedelta(microseconds=1)
    (before, after) = (free.read(x).season for x in (clock.now, word.at))
    assert free.results(before, after)
    with pytest.raises(Ahead):
        records.results(before, after)
    clock.now = later
    assert records.read(later).season.id == far.id
    assert records.results(season, far) and records.between(at, later)
    clock.now = at
    with pytest.raises(Ahead):
        records.read(later)


def until(place, cutoff, path):
    """The same competition with nothing on record that came after a moment, anywhere in it."""
    records = place.open()
    (source,) = records.sources
    with Ledger(path) as ledger:
        held = source.ledger.view(source.scope, mode=source.mode)
        ledger.append(list(held.changes(cutoff)), provenance={})

    def opens():
        mine = place.open()
        (had,) = mine.sources
        return Records(mine.competition, [Source(
            Ledger(path), had.scope, had.source, stage=had.stage, rules=had.rules, mode=had.mode)])  # fmt: skip

    people = {
        k: tuple(x for x in v if x.known_at <= cutoff)
        if k in ("lines", "reports", "floors") else v
        for k, v in place.people.items()
    }  # fmt: skip
    return replace(place, open=opens, people=people)


def bare(told):
    """An answer without what names the records themselves, which hold less in a copy."""
    if isinstance(told, dict):
        return {k: bare(v) for k, v in told.items() if k not in ("simulation", "before", "season")}
    return [bare(x) for x in told] if isinstance(told, list) else told


def every(app, s, team):
    """Every view that can be asked for, with what it takes."""
    season = app.at(s.cutoff)
    over = [f.id for f in season.fixtures if f.status == "settled"]
    soon = [f.id for f in season.fixtures if f.status == "upcoming"]
    asked = [(v, {}) for v in ("shell", "travel", "reveal", "today", "explore", "simulate",
                               "tournament", "season", "forecast", "final", "predictions",
                               "scenarios", "centre", "edition")]  # fmt: skip
    asked += [(v, {"team": team}) for v in ("team", "trace")]
    asked += [("game", {"id": x}) for x in (*over[-1:], *soon[:1])]
    asked += [("insight", {"of": "moved"}), ("ask", {"question": f"chance of {_first(app, team)}"}),
              ("believe", {"thing": _first(app, team), "chance": "50%"})]  # fmt: skip
    return asked


def _first(app, team):
    rules = next(iter(app.places.values())).records.competition
    what, called = questions(rules)[0]["what"], rules.team(team).name
    called = called if called.isidentifier() else json.dumps(called)
    return f"reaches({called}, {what[8:]})" if what.startswith("reaches ") else (
        f"champion({called})" if what == "champion" else f"finishes({called}, {what})")  # fmt: skip


def answered(app, view, s, more):
    """An answer, or the words it was refused in."""
    try:
        return bare(app.answer(view, s, **more)["data"])
    except (Unsupported, ValueError, KeyError) as why:
        return {"refused": str(why)}


@pytest.mark.parametrize("sport", ["four", "soccer"])
@pytest.mark.parametrize("days", [4, 11])
def test_every_answer_is_that_of_a_copy_without_what_came_later(sport, days, request, tmp_path):
    place = request.getfixturevalue(sport)
    (at,) = noons(place, days)
    less = until(place, instant(at), tmp_path / "less.sqlite")
    count = lambda p: p.records.sources[0].ledger._db.execute(  # noqa: E731
        "SELECT count(*) FROM facts").fetchone()[0]  # fmt: skip
    assert 0 < count(less) < count(place)
    team = place.records.competition.ids[1]
    both = [travel(p, at, team=team, wall=lambda: DAY) for p in (place, less)]
    told = 0
    for step in ({"do": "estimate", "chance": 0.4, "change": "a defeat"},
                 {"do": "check", "games": 1, "least": 1}):  # fmt: skip
        one, two = (app.act(step)["data"] for app in both)
        assert canonical(bare(one)) == canonical(bare(two))
    selections = [app.select({"draws": DRAWS}) for app in both]
    assert selections[0] == selections[1]
    for view, more in every(both[0], selections[0], team):
        one, two = (answered(app, view, selections[0], more) for app in both)
        assert canonical(one) == canonical(two), (view, more)
        told += "refused" not in one
    assert told >= 14  # Most of them do answer, or the rest would say little.
    for name in ("season", "chronicle"):
        one, two = (_page(app, selections[0], name, team) for app in both)
        assert one == two, name


def _page(app, s, name, team):
    """A single page's own words, without the names of records."""
    try:
        text = web.page(app, s, name, team)
    except (Unsupported, ValueError) as why:
        return str(why)
    return re.sub(r'"[0-9a-f]{64}"|"watermarks":[^\]]*\]+', "", text)


def test_no_answer_says_how_long_the_season_went_on(four):
    """Nor does a refusal, an address made for a later day, or a day that was never reached."""
    (at,) = noons(four, 4)
    app = travel(four, at)
    say(app)
    ends = [stamp(four.end), four.end.date().isoformat(), f"{four.end:%B} {four.end.day}"]
    said = [json.dumps(seen(app, v)) for v in ("shell", "travel", "reveal", "explore", "today")]
    for later in (four.end, four.end + timedelta(days=3), instant(at) + timedelta(hours=1)):
        said.append(refused("the clock here stands at", app.select, {"cutoff": stamp(later)}))
        status, _, text = respond(app, "/api/today", {"s": json.dumps({"cutoff": stamp(later)})})
        assert status == 422
        said.append(text)
    said.append(json.dumps(app.select({"date": four.end.date().isoformat()}).to_dict()["cutoff"]))
    app.act({"do": "leave"})
    said.append(refused("nothing is on record that far on", app.act,
                        {"do": "begin", "at": stamp(four.end)}))  # fmt: skip
    assert not [(e, t[:80]) for t in said for e in ends if e in t]
    assert seen(travel(four, at), "shell")["end"] == at


def test_no_answer_says_where_the_records_stand(four):
    """They hold what came after the clock too, and their watermarks count it."""
    (at,) = noons(four, 4)
    app = travel(four, at)
    say(app)
    s = app.select({"draws": DRAWS})
    plain = Application([four])
    told = marked = 0
    for view, more in every(app, s, "corran"):
        mine, theirs = (answered(x, view, s, more) for x in (app, plain))
        marked += len(re.findall(r'"watermarks": \[', json.dumps(theirs)))
        text = json.dumps(mine)
        told += text.count('"watermarks"')
        assert text.count('"watermarks"') == text.count('"watermarks": null'), view
    assert told and marked


def test_what_is_planned_for_a_made_up_season_is_not_told(four):
    """It says which results will be told wrong."""
    assert four.planned
    place = clocked(four, Clock(four.start))
    assert place.planned == () and place.end == four.start


def test_names_are_told_once_somebody_has_played(four):
    """Where the names were gathered afterwards, who has one would say who is still to play."""
    late = replace(four, rebuilt="Put together afterwards")
    nobody, some = (travel(late, at) for at in noons(four, 0, 5))
    teams = set(four.records.competition.ids)
    assert set(seen(nobody, "shell")["people"]) <= teams
    met = set(seen(some, "shell")["people"]) - teams
    played = {who for f in four.people["floors"] if f.known_at <= some.clock.now
              for who in f.lineups.players()}  # fmt: skip
    assert met and met <= played
    # A report on somebody who has not played says only there that they will.
    teams_, at = sorted(teams), four.start
    told = SimpleNamespace(participant="somebody", known_at=at, team=teams_[0])
    people = {**four.people, "reports": (told,)}
    for place, has in ((replace(four, people=people), True), (replace(late, people=people), False)):
        place = replace(place, names={**place.names, "somebody": "A. Body"})
        assert ("somebody" in clocked(place, Clock(at)).names) == has


def test_a_games_actions_from_elsewhere_stop_at_the_clock(four):
    from statseye.engine.season.chronicle import Told, _written

    f = min((x for x in four.people["floors"]), key=lambda x: x.known_at)
    said = Told(tuple(_written(f.actions, f.known_at)), "elsewhere", "1", {})
    times = sorted(a.available_at for a in said.actions)
    place = replace(four, actions=lambda id: said)
    clock = Clock(times[0] - timedelta(seconds=1))
    assert clocked(place, clock).actions("any") is None
    clock = Clock(times[len(times) // 2])
    held = clocked(place, clock).actions("any").actions
    assert 0 < len(held) < len(said.actions)
    assert max(a.available_at for a in held) <= clock.now


# A forecast comes after an answer.


def test_no_forecast_is_shown_before_an_answer_is_given(four):
    at, later = noons(four, 4, 8)
    app = Traveller([four], warm=False)
    shown = [v for v in VIEWS if v not in (*FREE, *OWN)]  # Those have a rule of their own.
    refused("after your own answers of both days", seen, app, "weektold")
    for view in shown:
        refused("" if view in NEVER else "choose a day, a team and a question first",
                app.allows, view, app.select())  # fmt: skip
    app.act({"do": "begin", "at": at})
    for view in shown:
        refused("" if view in NEVER else "choose a day", app.allows, view, app.select())
    app.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
    for view in (*shown, *(f"page/{p}" for p in PAGES)):
        refused("" if view in NEVER else "once you have given a chance of your own",
                app.allows, view, app.select())  # fmt: skip
    # Through the door as well, and not only where the page asks.
    for path in ("/api/today", "/api/reveal", "/api/simulate", "/page/season"):
        status, _, text = respond(app, path, {})
        assert status == 422 and "a chance of your own" in text, path
    # What is told without one has no chance in it.
    for view in FREE:
        text = json.dumps(seen(app, view))
        assert not re.search(r'"(chance|value|probability|odds|simulation)":\s*[0-9"]', text), view
    say(app)
    for view in shown:
        if view not in NEVER:
            app.allows(view, app.select())
    for view in NEVER:
        refused("this is not shown in a season that is travelled", app.allows, view, app.select())
    # Between the two the next one would be as good as told.
    app.act({"do": "advance", "to": later})
    refused("a chance of your own", app.allows, "today", app.select())
    between = app.select({"cutoff": stamp(instant(at) + timedelta(days=1))})
    refused("a chance of your own", app.allows, "today", between)
    app.allows("today", app.select({"cutoff": at}))
    app.act({"do": "skip"})
    app.allows("today", app.select())
    app.allows("today", between)


def test_an_answer_is_a_chance_or_a_range_and_says_what_would_change_it(four):
    (at,) = noons(four, 4)
    app = travel(four, at)
    for given, why in (
        ({}, "give a chance, or"),
        ({"chance": 0.5, "low": 0.1}, "give a chance, or"),
        ({"low": 0.2}, "give a chance, or"),
        ({"low": 0.6, "high": 0.6}, "below its high end"),
        ({"chance": 1.01}, "from 0 to 100%"),
        ({"chance": -0.1}, "from 0 to 100%"),
        ({"chance": True}, "from 0 to 100%"),
        ({"chance": "70%"}, "from 0 to 100%"),
        ({"chance": float("nan")}, "from 0 to 100%"),
        ({"chance": 0.5, "change": None}, "say what would change your mind"),
        ({"chance": 0.5, "change": "  "}, "say what would change your mind"),
        ({"chance": 0.5, "change": "x" * 2001}, "2,000 characters"),
        ({"chance": 0.5, "why": 3}, "2,000 characters"),
    ):
        refused(why, app.act, {"do": "estimate", "change": "a defeat", **given})
    assert len(app.journal.steps) == 2 and app.round.locked
    told = app.act({"do": "estimate", "low": 0.3, "high": 0.55, "change": " nothing "})["data"]
    (a,) = told["round"]["answers"]
    assert (a["chance"], a["low"], a["high"], a["change"]) == (None, 0.3, 0.55, "nothing")
    # Later on it may be left out.
    app.act({"do": "advance", "by": "day"})
    app.act({"do": "estimate", "chance": 0})
    assert app.round.answers[-1]["chance"] == 0


# The steps.


def test_what_was_answered_stays_as_it_was_whatever_the_clock_does(four):
    at, one, two = noons(four, 4, 6, 9)
    app = travel(four, at, wall=Wall())
    say(app, 0.7)
    app.act({"do": "check", "games": 3, "least": 3})
    (check,) = app.round.checks
    first = json.dumps(app.round.answers)
    before = seen(app, "reveal")
    app.act({"do": "advance", "to": one})
    say(app, 0.4, change=None)
    app.act({"do": "advance", "to": two})
    app.act({"do": "skip"})
    app.act({"do": "check", "games": 1, "least": 1})
    assert [c["at"] for c in seen(app, "reveal")["checks"]] == [at, two]
    given = [(a["at"], a["chance"], a["skipped"]) for a in app.round.answers]
    assert given == [(at, 0.7, False), (one, 0.4, False), (two, None, True)]
    assert json.dumps(app.round.answers[:1]) == first
    # Back again, the forecast of then is the forecast of then, and nothing of later is told.
    app.act({"do": "rewind", "to": at})
    assert app.round.now == instant(at) == app.clock.now
    back = seen(app, "reveal")
    assert [x["at"] for x in back["stops"]] == [at] and back["stops"] == before["stops"]
    assert back["checks"] == before["checks"]
    (told,) = seen(app)["checks"]  # The one that was made later is not told.
    assert (told["stands"], told["settled"]) == ("open", None)
    assert [(a["at"], a["chance"], a["skipped"]) for a in app.round.answers] == given
    # An answer given now is marked: the forecast was shown, and the results were known.
    say(app, 0.9)
    last = app.round.answers[-1]
    assert (last["at"], last["before_forecast"], last["before_results"]) == (at, False, False)
    app.allows("today", app.select({"cutoff": at}))
    app.act({"do": "advance", "to": two})
    assert not app.round.locked  # It was shown already, and is not asked for twice.
    app.act({"do": "rewind", "to": at})
    assert [a["before_forecast"] for a in app.round.answers[:3]] == [True] * 3
    assert [a["before_results"] for a in app.round.answers[:3]] == [True] * 3
    # Another go leaves the round before it alone.
    old = app.round
    app.act({"do": "reset"})
    new = app.round
    assert (new.id, new.again, new.opening, new.team) == (old.id + 1, old.id, old.opening, old.team)
    assert (new.remembers, new.answers, new.checks, new.locked) == ("yes", [], [], True)
    assert app.rounds[0].answers == old.answers and app.rounds[0].checks[0] == check
    refused("a chance of your own", app.answer, "today", app.select())
    say(app, 0.6)
    assert not app.round.answers[0]["before_results"]
    # What was said before is told as far as this round has come.
    (gone,) = seen(app)["round"]["before"]
    assert gone["id"] == old.id and [a["n"] for a in gone["answers"]] == [
        a["n"] for a in old.answers if a["at"] == at]  # fmt: skip


def test_a_check_stays_the_games_it_was_made_of(four):
    at, later = noons(four, 4, 16)
    app = travel(four, at, team="corran")
    say(app)
    season = app.at(at)
    due = [f.id for f in ahead(season, "corran")[:3]]
    app.act({"do": "check", "games": 3, "least": 2})
    check = app.round.checks[0]
    assert check["games"] == due and check["at"] == at
    app.act({"do": "advance", "to": later})
    say(app, 0.2)
    assert app.round.checks[0] == check
    # Their next three are others by now.
    assert [f.id for f in ahead(app.at(later), "corran")[:3]] != due
    (told,) = seen(app)["checks"]
    results = [app.at(later).fixture(x).result for x in due]
    homes = [app.at(later).fixture(x).home == "corran" for x in due]
    won = sum((r.winner > 0) == h for r, h in zip(results, homes, strict=True) if r)
    assert told["games"] == due and told["stands"] == ("yes" if won >= 2 else "no")
    (shown,) = seen(app, "reveal")["checks"]
    assert shown["at"] == at and all(json.dumps(x) in shown["chance"]["event"] for x in due)
    # Two of three is any two of them, and likelier than all three.
    assert shown["chance"]["event"].count(" or ") == 2
    asker = module._Asker(app.world(app.select({"draws": DRAWS, "cutoff": at})).future)
    every_ = asker("chance", module.happens(asker, check | {"least": 3}))["value"]
    assert shown["chance"]["value"] > every_
    app.act({"do": "check", "games": 3, "least": 3})
    assert app.round.checks[0] == check and app.round.checks[1]["games"] != due


def test_a_check_says_when_it_was_settled_and_not_when_the_week_was_over(four):
    """A sweep is off after the first defeat. The rest of the games cannot bring it back."""
    season = four.read(four.end).season
    start = four.read(four.start).season
    words = four.open().results(start, season)
    found = 0
    for team in season.competition.ids:
        due = ahead(start, team)[:3]
        check = {"team": team, "games": [f.id for f in due], "least": 3}
        last = {w.fixture.id: w for w in words if w.fixture.id in check["games"]}
        at = settled(check, four.open(), start, season)
        lost = [w for w in sorted(last.values(), key=lambda w: w.at)
                if (w.fixture.result.winner > 0) != (w.fixture.home == team)]  # fmt: skip
        if not lost or any(sum(w.fixture.id == x for w in words) > 1 for x in check["games"]):
            continue
        found += 1
        assert at == stamp(lost[0].at) and standing(check, season) == "no"
        assert at < stamp(max(w.at for w in last.values())) or lost[0] is max(
            last.values(), key=lambda w: w.at)  # fmt: skip
    assert found


def test_a_result_that_is_put_right_moves_when_a_check_was_settled(four):
    """One result names the other side for a day. A check on it stands the other way meanwhile."""
    start, end = four.read(four.start).season, four.read(four.end).season
    twice = {}
    for w in four.open().results(start, end):
        twice.setdefault(w.fixture.id, []).append(w)
    game, (wrong, right) = next((k, v) for k, v in twice.items() if len(v) == 2)
    team = right.fixture.home if right.fixture.result.winner > 0 else right.fixture.away
    check = {"team": team, "games": [game], "least": 1}
    then = four.read(wrong.at).season
    assert standing(check, then) == "no" and settled(check, four.open(), start, then) == stamp(
        wrong.at
    )
    assert standing(check, end) == "yes" and settled(check, four.open(), start, end) == stamp(
        right.at
    )


def test_another_result_is_looked_at_beside_what_happened_and_answers_nothing(four):
    at, later = noons(four, 4, 8)
    app = travel(four, at, team="corran", what="champion")
    say(app)
    app.act({"do": "advance", "to": later})
    say(app, 0.4)
    s = app.select({"draws": DRAWS})
    happened = app.world(s).future.id
    stops = app.answer("reveal", s)["data"]["stops"]
    f = next(f for f in app.at(later).settled if "corran" in f.sides)
    other = f.away if f.result.winner > 0 else f.home
    put = {"force": {f.id: {"winner": other, "rewrite": True}}}
    beside = app.select({"draws": DRAWS, "scenario": put})
    told = app.answer("reveal", beside)["data"]
    assert (
        told["other"]["simulation"] != happened and told["other"]["was"]["simulation"] == happened
    )
    assert told["other"]["value"] != told["other"]["was"]["value"]
    assert told["stops"] == stops  # What was answered about is what happened.
    steps = len(app.journal.steps)
    for step in ({"do": "estimate", "chance": 0.9}, {"do": "advance", "by": "day"},
                 {"do": "check", "games": 1, "least": 1}):  # fmt: skip
        refused("a season that did not happen", app.act, {**step, "selection": beside.to_dict()})
    assert len(app.journal.steps) == steps
    assert app.world(app.select({"draws": DRAWS})).future.id == happened
    assert app.answer("reveal", s)["data"]["other"] is None
    # What is put in is held to the clock too.
    late = next(f for f in four.read(four.end).season.fixtures if f.starts > instant(later)
                and f.stage != "regular")  # fmt: skip
    wrong = app.select({"draws": DRAWS, "scenario": {"force": {late.id: {"winner": late.home}}}})
    assert "refused" in app.answer("reveal", wrong)["data"]["other"]


def test_steps_that_cannot_be_taken_change_nothing(four):
    at, later = noons(four, 4, 6)
    app = Traveller([four], warm=False)
    for step, why in (
        ({"do": "estimate", "chance": 0.5}, "choose a day first"),
        ({"do": "leave"}, "choose a day first"),
        ({"do": "begin"}, "say on which day"),
        ({"do": "begin", "at": 5}, "a moment is written out"),
        ({"do": "begin", "at": "2026-13-45"}, ""),
        ({"do": "begin", "at": "2020-01-01"}, "it begins on"),
        ({"do": "begin", "at": at, "sport": "soccer"}, "is here"),
        ({"do": "dance"}, "is no step"),
    ):
        refused(why, app.act, step)
    with pytest.raises(ValueError, match="a step is an object"):
        app.act([])
    assert app.journal.steps == [] and app.clock.now == four.start
    app.act({"do": "begin", "at": at})
    good = {"do": "choose", "team": "corran", "what": "champion", "remembers": "partly"}
    refused("choose a team first", app.act, {"do": "advance", "by": "day"})
    refused("is not asked of a team here", app.act, {**good, "what": "reaches the moon"})
    refused("whether you remember", app.act, {**good, "remembers": None})
    refused("", app.act, {**good, "team": "nobody"})
    app.act(good)
    refused("the question of this round is settled", app.act, good)
    for step in ({"do": "advance", "by": "day"}, {"do": "check", "games": 1, "least": 1}):
        refused("give your own chance first", app.act, step)
    say(app)
    for step, why in (
        ({"do": "skip"}, "shown already"),
        ({"do": "check", "games": 6, "least": 1}, "1 to 5"),
        ({"do": "check", "games": 2, "least": 3}, "1 to 5"),
        ({"do": "check", "games": 2, "least": 0}, "1 to 5"),
        ({"do": "check", "games": True, "least": 1}, "1 to 5"),
        ({"do": "advance", "by": "year"}, "a game, a day or a week"),
        ({"do": "advance", "to": at}, "not later than it is now"),
        ({"do": "rewind"}, "a moment it stood at before"),
        ({"do": "rewind", "to": later}, "a moment it stood at before"),
    ):
        refused(why, app.act, step)
    assert len(app.journal.steps) == 3
    # A page that has not seen the last step is told to look again.
    refused("in another window", app.act, {"do": "advance", "by": "day", "after": 2})
    app.act({"do": "advance", "by": "day", "after": 3})
    refused("a moment it stood at before", app.act, {"do": "rewind", "to": stamp(app.clock.now)})


def test_the_clock_goes_on_by_a_game_a_day_or_a_week(four):
    (at,) = noons(four, 4)
    app = travel(four, at, team="corran")
    say(app)
    game = ahead(app.at(at), "corran")[0]
    told = app.act({"do": "advance", "by": "game"})["data"]
    now = app.clock.now
    assert app.at(now).fixture(game.id).result is not None
    assert told["round"]["moves"][-1]["why"] == "played"
    # The noon before, it was not known.
    assert four.read(now - timedelta(days=1)).season.fixture(game.id).result is None
    assert any(g["id"] == game.id for g in told["facts"]["since"]["games"])
    say(app)
    local = now.astimezone(app.clock.zone).date()
    app.act({"do": "advance", "by": "day"})
    assert app.clock.now == now + timedelta(days=1)
    app.act({"do": "skip"})
    app.act({"do": "advance", "by": "week"})
    assert app.clock.now.astimezone(app.clock.zone).date() == local + timedelta(days=8)
    assert app.clock.says().startswith("noon on ")  # The clocks were put back in between.
    assert app.clock.now == now + timedelta(days=8, hours=1)


def test_a_day_is_by_the_clock_there_also_when_it_is_put_forward():
    from zoneinfo import ZoneInfo

    zone = ZoneInfo("America/New_York")
    day = datetime(2026, 3, 7).date()
    one, two = (module._noon(day + timedelta(days=n), zone) for n in (0, 1))
    assert (one.hour, two.hour) == (17, 16) and two - one == timedelta(hours=23)
    # A moment can be written by the clock there, and is the same one.
    local = one.astimezone(zone).isoformat()
    assert local.endswith("-05:00") and module._moment(local, zone) == one
    assert module._moment("2026-03-07", zone) == module._moment(stamp(one), zone) == one


def moved(four, tmp_path, change):
    """The league with one game told otherwise: ``change`` gives the new facts of it."""
    records = four.open()
    (source,) = records.sources
    facts = list(source.ledger.view(source.scope).changes(four.end))
    season = four.read(four.start).season
    (at,) = noons(four, 4)
    game = ahead(four.read(instant(at)).season, "corran")[0]
    kept = [f for f in facts if f.event_id != game.id or f.kind == "schedule"]
    listed = next(f for f in kept if f.event_id == game.id)
    path = tmp_path / "moved.sqlite"
    with Ledger(path) as ledger:
        ledger.append([*kept, *change(listed, game)], provenance={})
    opens = lambda: Records(season.competition, [replace(source, ledger=Ledger(path))])  # noqa: E731
    return replace(four, open=opens), at, game


def put_off(status, hours, days=None):
    """A game's listing told again some hours before it was to begin."""

    def change(listed, game):
        starts = game.starts if days is None else game.starts + timedelta(days=days)
        value = {**listed.data, "status": status, "starts_at": stamp(starts)}
        return [Fact(scope=listed.scope, source=listed.source, basis=listed.basis, kind="schedule",
                     event_id=game.id, revision=2, value=value,
                     received_at=game.starts - timedelta(hours=hours))]  # fmt: skip

    return change


def test_going_on_by_a_game_stops_where_the_game_was_put_off(four, tmp_path):
    place, at, game = moved(four, tmp_path, put_off("postponed", 3))
    app = travel(place, at, team="corran")
    say(app)
    told = app.act({"do": "advance", "by": "game"})["data"]
    assert told["round"]["moves"][-1]["why"] == "put off"
    assert app.clock.now < game.starts + timedelta(days=1)
    assert any("put off" in w for w in told["warnings"])
    # It is one of the teams to begin with, by a rule of its own, from the day that is known on.
    season = app.at(app.clock.now)
    assert picks(season)[0]["rule"] == "put_off" and picks(season)[0]["team"] in game.sides
    assert all(p["rule"] != "put_off" for p in picks(app.at(at)))


def test_a_game_with_a_new_date_is_not_waited_for(four, tmp_path):
    place, at, game = moved(four, tmp_path, put_off("scheduled", 3, days=12))
    app = travel(place, at, team="corran")
    say(app)
    told = app.act({"do": "advance", "by": "game"})["data"]
    assert told["round"]["moves"][-1]["why"] == "put off"
    assert app.clock.now < game.starts + timedelta(days=1)
    # Before it was moved it stood on its first date.
    assert app.at(at).fixture(game.id).starts == game.starts


def test_a_game_nobody_tells_of_is_waited_for_some_days(four, tmp_path):
    place, at, game = moved(four, tmp_path, lambda listed, game: [])
    app = travel(place, at, team="corran")
    say(app)
    told = app.act({"do": "advance", "by": "game"})["data"]
    assert told["round"]["moves"][-1]["why"] == "no word"
    assert game.starts + timedelta(days=3) <= app.clock.now <= game.starts + timedelta(days=4)


def test_the_end_is_reached_and_there_is_nothing_after_it(four):
    (at,) = noons(four, 4)
    app = travel(four, at, team="corran", what="champion")
    say(app)
    told = app.act({"do": "advance", "to": stamp(four.end + timedelta(days=30))})["data"]
    assert app.clock.now == four.end and told["clock"]["over"]
    assert seen(app, "reveal")["stops"][-1]["value"] in (0, 1)
    refused("the season is over", app.act, {"do": "advance", "by": "day"})


# Games that nobody lists yet.


def test_games_that_were_only_set_later_are_kept_back_until_they_begin(four):
    (at,) = noons(four, 4)
    start = four.read(instant(at)).season
    added = sorted(start.remaining, key=lambda f: f.starts)[6:8]
    place = replace(four, unset=lambda id: id in {f.id for f in added})
    app = travel(place, at)
    season = app.at(at)
    assert {f.id for f in start.fixtures} - {f.id for f in season.fixtures} == {f.id for f in added}
    short = season.audit().short
    assert sum(short.values()) == 4
    (said, *_) = warnings(season)
    assert "The schedule is not complete" in said and "The forecast leaves them out" in said
    assert seen(app)["warnings"] == [said] and not warnings(start)
    told = say(app)
    assert added[0].id not in json.dumps([told, seen(app, "shell"), seen(app, "reveal")])
    (stop,) = seen(app, "reveal")["stops"]
    assert any("owed and not listed" in x for x in stop["assumes"])
    # Once they have begun the season is the same one, to its very name.
    later = stamp(module._noon((added[-1].starts + timedelta(days=1)).date(),
                               Clock(instant(at), "America/New_York").zone))  # fmt: skip
    app.act({"do": "advance", "to": later})
    app.act({"do": "skip"})
    whole = Application([four])
    cutoff = {"cutoff": later, "draws": DRAWS}
    assert app.world(app.select(cutoff)).future.id == whole.world(whole.select(cutoff)).future.id


def test_the_cups_games_are_known_by_their_numbers():
    from statseye.engine.season.nba import unset

    assert unset("0022501201") and unset("0022301230")
    assert not unset("0022501200") and not unset("0022201230")  # There was no cup before 2023.
    assert not unset("0042500101") and not unset("0062500001")


# Where to begin.


def test_teams_to_begin_with_are_picked_by_what_was_known(four, soccer, tmp_path):
    for n, place in enumerate((four, soccer)):
        (at,) = noons(place, 9)
        less = until(place, instant(at), tmp_path / f"{n}.sqlite")
        one, two = (picks(p.read(instant(at)).season) for p in (place, less))
        assert one == two and len({p["team"] for p in one}) == len(one) >= 3
        assert {p["rule"] for p in one} == {"middle", "busy", "end"}
        season = place.read(instant(at)).season
        assert all(ahead(season, p["team"], 7) for p in one)


def test_days_to_begin_on_go_by_the_schedule_alone(four, soccer, tmp_path):
    for n, place in enumerate((four, soccer)):
        days = openings(place)
        less = until(place, place.start, tmp_path / f"{n}.sqlite")
        assert days == openings(less) and len(days) >= 5
        season = place.read(place.start).season
        last = max(season.day(f) for f in season.regular)
        assert days == sorted(days) and days[-1] <= last.isoformat()
    # None is after what is on record.
    cut = replace(four, end=four.start + timedelta(days=9))
    few = openings(cut)
    assert 0 < len(few) < len(openings(four)) and few[-1] < cut.end.date().isoformat()
    # Every one of them can be begun on.
    app = Traveller([four], warm=False)
    for day in openings(four):
        app.act({"do": "begin", "at": day})
        assert module._noon(datetime.fromisoformat(day).date(), app.clock.zone) == app.clock.now


def test_the_questions_come_from_the_rules(four, soccer):
    asked = questions(four.records.competition)
    assert asked[0]["what"] == f"reaches {four.records.competition.bracket.field}"
    assert "champion" in [q["what"] for q in asked]
    table = questions(soccer.records.competition)
    assert {q["what"] for q in table} >= set(soccer.records.competition.places)
    from statseye.engine.season.nba import nba

    field = questions(nba(2026))[0]
    assert field["what"] == "reaches first_round" and "also by the play-in" in field["note"]


# Another sport, and the records of a season as they came.


def test_the_same_steps_are_taken_in_a_sport_with_draws(soccer):
    at, later = noons(soccer, 20, 48)
    team = soccer.records.competition.ids[2]
    app = travel(soccer, at, team=team)
    say(app, 0.3)
    app.act({"do": "check", "games": 2, "least": 1})
    due = app.round.checks[0]["games"]
    told = seen(app, "reveal")
    parts = told["checks"][0]
    whole = parts["chance"]["value"] * parts["with"]["value"] + (
        1 - parts["chance"]["value"]) * parts["without"]["value"]  # fmt: skip
    assert whole == pytest.approx(told["stops"][0]["value"], abs=1e-9)
    facts = seen(app)["facts"]
    row = next(r for r in facts["table"] if r["team"] == team)
    assert row["points"] is not None and row["won"] + row["drew"] + row["lost"] > 0
    app.act({"do": "advance", "to": later})
    say(app, 0.4)
    (check,) = seen(app)["checks"]
    assert check["games"] == due and check["stands"] in ("yes", "no") and check["settled"]
    assert len(seen(app, "reveal")["stops"]) == 2
    app.act({"do": "rewind", "to": at})
    assert seen(app, "reveal")["stops"] == told["stops"]


def renamed(four, tmp_path, at):
    """The league once a second source lists every game too, under names of its own, from ``at``.

    It comes first, so from then on a game is called what it calls it.
    """
    start, (source,) = four.read(four.start).season, four.records.sources
    why = {"note": "stated in the test"}
    names, theirs = Ledger(tmp_path / "names.sqlite"), Ledger(tmp_path / "theirs.sqlite")
    key = lambda id: EventKey(source.scope.sport, source.scope.competition, source.scope.season, id)  # noqa: E731
    with Identity(names).write(received=four.start - timedelta(days=30), by="test") as w:
        for team in start.competition.ids:
            w.entity("participant", team, form="team")
            for s in (source.source, "rival"):
                w.same(Ref(s, "participant", team), team, evidence=why)
    with Identity(names).write(received=at, by="test") as w:
        for f in start.fixtures:
            mine, other = key(f.id), key(f"r-{f.id}")
            w.same(Ref.event(source.source, mine), Ref.event("rival", other), evidence=why)
    theirs.append([
        Fact(scope=source.scope, event_id=f"r-{f.id}", source="rival", kind="schedule", revision=1,
             basis="recorded", received_at=at, value={
                 "participants": [f.home, f.away], "starts_at": stamp(f.starts),
                 "status": "scheduled"})
        for f in start.fixtures], provenance={})  # fmt: skip
    rival = replace(source, ledger=theirs, source="rival", rules=None, plays=None, actions=None)
    opens = lambda: Records(start.competition, [rival, four.open().sources[0]],  # noqa: E731
                            identity=Identity(names))  # fmt: skip
    return replace(four, open=opens)


def test_a_game_stays_the_same_one_when_another_source_gives_it_another_name(four, tmp_path):
    (at, then, later) = noons(four, 4, 6, 16)
    app = travel(renamed(four, tmp_path, instant(then)), at, team="corran")
    plain = travel(four, at, team="corran")
    for x in (app, plain):
        say(x)
        x.act({"do": "check", "games": 3, "least": 2})
    due = plain.round.checks[0]["games"]
    assert app.round.checks[0]["games"] == due
    # The next game is found again though it is called something else by the time it is over.
    moved = [x.act({"do": "advance", "by": "game"})["data"]["round"]["moves"][-1]
             for x in (app, plain)]  # fmt: skip
    assert moved[0] == moved[1] and moved[0]["why"] == "played"
    for x in (app, plain):
        x.act({"do": "skip"})
        x.act({"do": "advance", "to": later})
        x.act({"do": "skip"})
    season = app.at(later)
    assert all(id not in season._by_id for id in due)
    assert [module.listed(season, id).id for id in due] == [f"r-{id}" for id in due]
    assert module.listed(season, "nothing") is None
    one, two = (seen(x)["checks"][0] for x in (app, plain))
    assert one["games"] == [f"r-{id}" for id in due] and two["games"] == due
    assert (one["stands"], one["settled"]) == (two["stands"], two["settled"])
    assert one["stands"] != "open" and one["settled"]
    # What it was made of is what it was made of, under the names it had then.
    assert app.round.checks[0]["games"] == due
    one, two = (seen(x, "reveal")["checks"][0] for x in (app, plain))
    assert one["chance"]["event"] == two["chance"]["event"]
    assert one["chance"]["value"] == two["chance"]["value"]


def test_the_next_game_is_found_though_it_has_another_name_by_the_time_it_is_over(four, tmp_path):
    (at,) = noons(four, 4)
    game = ahead(four.read(instant(at)).season, "corran")[0]
    app = travel(renamed(four, tmp_path, game.starts - timedelta(hours=1)), at, team="corran")
    say(app)
    move = app.act({"do": "advance", "by": "game"})["data"]["round"]["moves"][-1]
    season = app.at(app.clock.now)
    assert move["why"] == "played" and game.id not in season._by_id
    assert season.fixture(f"r-{game.id}").status == "settled"


def test_a_game_that_was_put_off_can_still_be_won(four):
    season = four.read(four.start).season
    one, two = ahead(season, "corran")[:2]
    check = {"team": "corran", "games": [one.id, two.id], "least": 1}

    def stands(**how):
        put = {one.id: replace(one, **how),
               two.id: replace(two, status="settled", result=Result(1 if two.away == "corran" else -1))}  # fmt: skip
        held = [put.get(f.id, f) for f in season.fixtures]
        return module.standing(check, replace(season, fixtures=tuple(held)))

    assert stands(status="postponed") == "open"
    assert stands(status="canceled") == "no"


def test_a_season_that_is_partly_recorded_says_from_when(four):
    season = four.read(four.start).season
    opens = lambda: Records(season.competition, [  # noqa: E731
        *four.open().sources, *(replace(x, mode="historical") for x in four.open().sources)])  # fmt: skip
    told = module.provenance(replace(four, open=opens), season)
    assert told["mode"] == "both"
    assert told["says"][0].startswith(f"From {four.start:%B %-d, %Y} on, every date")
    assert "from an archive" in told["says"][1]


def test_a_reason_given_for_many_games_is_told_once():
    late = "its start has passed, with nothing heard since"
    some = [f"00{n}: {late}" for n in range(5)]
    assert module._counted("; ".join(some[:3])) == "; ".join(some[:3])
    assert module._counted("; ".join(some)) == f"each of 5 games: {late}"
    assert module._counted("; ".join([*some, "x: its sides differ"])) == (
        f"each of 5 games: {late}; its sides differ")  # fmt: skip
    assert module._counted("a; b; c; d; e") == "a; b; c; d; e"


def test_two_seasons_are_travelled_one_at_a_time(four, soccer):
    app = Traveller([four, soccer], warm=False)
    (one,), (two,) = noons(four, 5), noons(soccer, 20)
    app.act({"do": "begin", "at": one, "sport": "basketball"})
    assert list(app.places) == [four.key]
    old = next(iter(app.places.values()))
    app.act({"do": "begin", "at": two, "sport": "soccer"})
    assert list(app.places) == [soccer.key] and app.clock.now == instant(two)
    # What still reads the first one is held to where its own clock stood.
    assert old.read(instant(one)).season.cutoff == instant(one)
    with pytest.raises(Ahead):
        old.read(instant(one) + timedelta(days=1))
    assert [p["title"] for p in seen(app)["places"]] == [four.title, soccer.title]
    refused("is here", app.select, {"sport": "basketball"})


def test_where_the_dates_and_results_are_from_is_said(four):
    season = four.read(four.start).season
    told = module.provenance(four, season)
    assert told["mode"] == "recorded" and "as it arrived" in told["says"][0]
    # Put together afterwards, it says what that leaves open.
    opens = lambda: Records(season.competition, [  # noqa: E731
        replace(x, mode="historical") for x in four.open().sources])  # fmt: skip
    old = replace(four, open=opens, unset=lambda id: False)
    told = module.provenance(old, season)
    said = " ".join(told["says"])
    assert told["mode"] == "archive" and "twelve hours after its game began" in said
    assert "on its later date from the first" in said and "kept back until it begins" in said


def test_a_correction_is_shown_when_it_came_and_not_before(four):
    """The records as they came: a result that names the other side for a day does so here."""
    start, end = four.read(four.start).season, four.read(four.end).season
    twice = {}
    for w in four.open().results(start, end):
        twice.setdefault(w.fixture.id, []).append(w)
    game, (wrong, right) = next((k, v) for k, v in twice.items() if len(v) == 2)
    team = right.fixture.home
    app = travel(four, stamp(wrong.at - timedelta(hours=20)), team=team)
    say(app)
    app.act({"do": "advance", "to": stamp(wrong.at + timedelta(hours=1))})
    (then,) = [g for g in seen(app)["facts"]["since"]["games"] if g["id"] == game]
    assert then["won"] == wrong.fixture.result.winner
    say(app)
    app.act({"do": "advance", "to": stamp(right.at + timedelta(hours=1))})
    now = [g for g in seen(app)["facts"]["since"]["games"] if g["id"] == game]
    assert [g["won"] for g in now] == [right.fixture.result.winner] == [-then["won"]]


# What is kept.


def test_a_round_goes_on_where_it_was_left(four, tmp_path):
    at, later = noons(four, 4, 7)
    app = travel(four, at, folder=tmp_path, wall=Wall())
    say(app, 0.7)
    app.act({"do": "check", "games": 2, "least": 1})
    app.act({"do": "advance", "to": later})
    again = Traveller([four], folder=tmp_path, warm=False)
    assert again.rounds == app.rounds and again.clock.now == instant(later)
    assert again.round.locked and seen(again) == seen(app)
    say(again, 0.6)
    lines = (tmp_path / "rounds.jsonl").read_text().splitlines()
    assert [json.loads(x)["n"] for x in lines] == list(range(1, 7))
    # A season that is not there is not put in the place of another. The round waits for its own.
    other = Traveller([replace(four, competition="other")], folder=tmp_path, warm=False)
    assert other.round is None and seen(other)["step"] == "begin"
    (gone,) = seen(other)["elsewhere"]
    assert (gone["id"], gone["competition"], gone["files"]) == (1, "four", False)
    assert (tmp_path / "rounds.jsonl").read_text().splitlines() == lines
    assert Traveller([four], folder=tmp_path, warm=False).round == again.round


def test_a_line_that_was_cut_off_is_passed_over_and_said(four, tmp_path):
    (at,) = noons(four, 4)
    app = travel(four, at, folder=tmp_path)
    say(app)
    path = tmp_path / "rounds.jsonl"
    whole = path.read_bytes()
    path.write_bytes(whole + b'{"do":"advance","n":4,"ro')
    again = Traveller([four], folder=tmp_path, warm=False)
    assert again.journal.cut == 1 and len(again.journal.steps) == 3 and seen(again)["cut"] == 1
    again.act({"do": "advance", "by": "day"})
    assert path.read_bytes().startswith(whole)  # Nothing that was there is changed.
    last = Traveller([four], folder=tmp_path, warm=False)
    assert last.rounds == again.rounds and last.journal.cut == 1
    # One that is missing is another matter.
    lines = whole.splitlines(keepends=True)
    path.write_bytes(lines[0] + lines[2])
    with pytest.raises(ValueError, match="step 2 is missing"):
        Journal(tmp_path)


def test_another_round_at_once_is_told_from_one_on_a_later_day(four):
    wall = Wall()
    at, later = noons(four, 4, 6)
    app = travel(four, at, wall=wall)
    assert returns(app.rounds) == {"rounds": 0, "same_day": 0, "later_day": 0, "days": 0}
    say(app)
    wall.now += timedelta(minutes=20)
    app.act({"do": "reset"})
    # Begun and not answered, it is no round that was played.
    assert returns(app.rounds)["rounds"] == 1
    say(app)
    assert returns(app.rounds) == {"rounds": 2, "same_day": 1, "later_day": 0, "days": 1}
    wall.now += timedelta(days=2)
    app.act({"do": "advance", "to": later})
    say(app)  # Going on with one is a day more, and no round more.
    assert returns(app.rounds) == {"rounds": 2, "same_day": 1, "later_day": 0, "days": 2}
    wall.now += timedelta(days=1)
    app.act({"do": "begin", "at": later})
    app.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
    app.act({"do": "skip"})  # Nothing was answered.
    assert returns(app.rounds)["rounds"] == 2
    say(app)
    assert returns(app.rounds) == {"rounds": 3, "same_day": 1, "later_day": 1, "days": 3}
    # One gone on with on another day, and begun again on that day, is begun again at once.
    wall.now += timedelta(days=1)
    app.act({"do": "advance", "by": "day"})
    app.act({"do": "reset"})
    say(app)
    assert returns(app.rounds) == {"rounds": 4, "same_day": 2, "later_day": 1, "days": 4}
    assert seen(app)["played"] == returns(app.rounds)


def test_steps_of_a_kind_that_is_not_known_are_not_guessed_at():
    with pytest.raises(ValueError, match="of no kind that is known"):
        rounds([
            {"n": 1, "do": "begin", "round": 1, "place": ["a", "b"], "at": "2026-01-01T17:00:00Z",
             "wall": "2026-12-19T20:00:00-05:00"},
            {"n": 2, "do": "fly", "round": 1, "wall": "2026-12-19T20:00:00-05:00"},
        ])  # fmt: skip


def test_nothing_is_kept_by_name_where_the_clock_could_go_back(four):
    (at,) = noons(four, 4)
    app = travel(four, at)
    say(app)
    refused("nothing is kept by name", web.keep, app, {
        "kind": "questions", "name": "one", "text": "chance of champion(corran)",
        "selection": {"draws": DRAWS}})  # fmt: skip


# The page and the command.


@pytest.fixture
def served(four):
    (at,) = noons(four, 4)
    with Server(travel(four, at), 0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield server
        server.shutdown()


def post(server, body, path="/api/act", **headers):
    link = http.client.HTTPConnection(*server.server_address, timeout=60)
    link.request("POST", path, json.dumps(body), {"X-StatsEye": "1", **headers})
    answer = link.getresponse()
    return answer.status, json.loads(answer.read())


def test_a_step_is_taken_by_the_page_and_by_nothing_else(served):
    step = {"do": "estimate", "chance": 0.5, "change": "a defeat"}
    assert post(served, step, **{"X-StatsEye": "0"})[0] == 403
    assert post(served, step, path="/api/other")[0] == 403
    assert post(served, step, Host="elsewhere.example")[0] == 403
    assert served.app.round.locked
    status, told = post(served, {"do": "estimate", "chance": 7, "change": "x"})
    assert (status, told) == (422, {"refused": "a chance is from 0 to 100%"})
    status, told = post(served, {"do": "estimate", "chances": 0.5})
    assert (status, told) == (422, {"refused": "estimate takes no chances"})
    status, told = post(served, step)
    assert status == 200 and told["data"]["step"] == "open"


def test_a_season_that_is_not_travelled_takes_no_steps(four):
    app = Application([four])
    refused("no season is being travelled here", web.act, app, {"do": "begin"})
    for view in ("travel", "reveal"):
        refused("no season is being travelled here", app.answer, view, app.select({"draws": DRAWS}))
    assert "travels" not in app.answer("shell", app.select({"draws": DRAWS}))["data"]


def test_the_page_shows_the_clock_wherever_one_is():
    page = web.shell()
    assert '["travel","Travel"]' in page
    assert "The clock stands at ${noon(P.end)}. Nothing after that is shown." in page
    assert "It is not put down to any one of them." in page
    assert 'Do you remember how that ${draw?"tournament":"season"} went for them?' in page
    assert "The seasons are being played out." in page
    assert "2026-02-01" not in page  # What the example was worked out with is for nobody to see.


def test_the_command_wants_a_season(capsys):
    assert main(["travel"]) == 2
    assert main(["travel", "--nba", "2026", "--recorded", "x"]) == 2
    told = capsys.readouterr().err
    assert (
        "give --nba, --recorded, --soccer, --tennis or --sport" in told
        and "one competition" in told
    )


# A real season, from files already here.


DATA = Path(os.environ.get("STATSEYE_DATA", ".data")) / "nba"
WARRIORS = "1610612744"


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    if not (DATA / "schedule-2026.parquet").exists():
        pytest.skip("the local archive is not here")
    return _real(tmp_path_factory.mktemp("real"), DATA, None)


def _real(folder, data, plays):
    from statseye.engine.season import places

    return places.archived(folder / "nba.sqlite", 2026, data=data, plays=plays or [])


def test_golden_states_first_week_of_february(real):
    """The example the clock was built from: 82.2%, 81.0% without a sweep, and 74.2% a week on.

    By the forecast the NBA had then. It is still told to the last digit where it is asked for."""
    from statseye.engine.season import places

    app = Traveller(places.exactly([real]), warm=False)
    app.act({"do": "begin", "at": "2026-02-01"})
    assert app.clock.now == instant("2026-02-01T17:00:00Z")
    app.act({"do": "choose", "team": WARRIORS, "what": "reaches first_round", "remembers": "no"})
    app.act({"do": "estimate", "chance": 0.7, "change": "losing all three"})
    app.act({"do": "check", "games": 3, "least": 3})
    games = ["0022500724", "0022500739", "0022500753"]
    assert app.round.checks[0]["games"] == games
    app.act({"do": "advance", "by": "week"})
    assert app.clock.now == instant("2026-02-08T17:00:00Z")
    refused(
        "a chance of your own", app.answer, "reveal", app.select({"cutoff": "2026-02-05T17:00:00Z"})
    )
    app.act({"do": "estimate", "low": 0.5, "high": 0.7})
    told = app.answer("reveal", app.select())["data"]
    then, now = told["stops"]
    assert (then["with"], then["seasons"], now["with"], now["seasons"]) == (3288, 4000, 2969, 4000)
    assert then["simulation"].startswith("9d1269ca") and now["simulation"].startswith("e7096ab5")
    (check,) = told["checks"]
    assert (check["chance"]["with"], check["without"]["with"], check["without"]["seasons"]) == (
        574, 2774, 3426)  # fmt: skip
    (c,) = app.answer("travel", app.select())["data"]["checks"]
    assert c["stands"] == "no" and c["settled"] == "2026-02-04T15:00:00.000000Z"
    assert [app.at(app.clock.now).fixture(x).result.winner for x in games] == [-1, -1, 1]


@pytest.mark.parametrize("day", ["2025-11-30", "2026-02-01", "2026-04-13"])
def test_a_real_seasons_answers_are_those_of_files_that_end_there(real, day, tmp_path):
    """The archive's own files, with every later result, report and game of the playoffs taken out."""
    import duckdb

    at = module._noon(
        datetime.fromisoformat(day).date(), Clock(real.start, "America/New_York").zone
    )
    for file in DATA.glob("*-2025.parquet"):
        (tmp_path / file.name).symlink_to(file.resolve())
    us = int(at.timestamp() * 1e6)
    with duckdb.connect() as db:
        db.execute(
            "CREATE TABLE s AS SELECT * FROM read_parquet(?)", [str(DATA / "schedule-2026.parquet")]
        )
        db.execute(
            f"CREATE TABLE over AS SELECT game_id FROM s WHERE epoch_us(start_time)+43200000000<={us}"
        )
        db.execute(f"DELETE FROM s WHERE epoch_us(start_time)>{us} AND NOT (game_id LIKE '002%' "
                   "AND substr(game_id, 6)::INT <= 1200)")  # fmt: skip
        db.execute("UPDATE s SET status='scheduled', status_text='', series_text='' "
                   "WHERE game_id NOT IN (SELECT game_id FROM over)")  # fmt: skip
        db.execute(f"COPY s TO '{tmp_path / 'schedule-2026.parquet'}' (FORMAT parquet)")
        for name, only in (("team_game_logs", "game_id IN (SELECT game_id FROM over)"),
                           ("player_game_logs", "game_id IN (SELECT game_id FROM over)"),
                           ("injury_report", f"epoch_us(report_time)<={us}")):  # fmt: skip
            db.execute(f"COPY (SELECT * FROM read_parquet('{DATA / f'{name}-2026.parquet'}') WHERE {only}) "
                       f"TO '{tmp_path / f'{name}-2026.parquet'}' (FORMAT parquet)")  # fmt: skip
    (tmp_path / "made").mkdir()
    less = replace(_real(tmp_path / "made", tmp_path, None), end=real.end)
    both = [travel(p, stamp(at), team=WARRIORS, wall=lambda: DAY) for p in (real, less)]
    for app in both:
        app.act({"do": "skip"})
        if day < "2026-04":
            app.act({"do": "check", "games": 3, "least": 3})
    s = both[0].select({"draws": DRAWS})
    assert s == both[1].select({"draws": DRAWS})
    views = [("shell", {}), ("travel", {}), ("reveal", {}), ("today", {}), ("explore", {}),
             ("tournament", {}), ("team", {"team": WARRIORS})]  # fmt: skip
    for view, more in views:
        one, two = (answered(app, view, s, more) for app in both)
        assert "refused" not in one, (view, one)
        if view == "travel":  # It lists the days to begin on, which end with the schedule.
            one.pop("places"), two.pop("places")
        assert canonical(one) == canonical(two), view
    short = both[0].at(at).audit().short
    assert (sum(short.values()) == 60) == (day == "2025-11-30")


assert UTC  # The times above are told in it.
