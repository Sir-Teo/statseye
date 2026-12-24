"""One place to predict from: a chance of one's own comes first, it is taken only of what nobody
knows yet, and what it was worth is counted by a rule that does not move."""

import json
import threading
from dataclasses import replace
from datetime import timedelta
from math import isclose

import pytest

pytest.importorskip("numpy")

from test_engine_season_blind import dealer, hides, through
from test_engine_season_edition import _script, relied
from test_engine_season_horizons import _page
from test_engine_season_predictions import STUBS
from test_engine_season_travel import four, moved, noons, post, put_off, refused, soccer, until

from statseye import Fact, Ledger
from statseye.core import canonical, instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import predict as module
from statseye.engine.season import synthetic, trust
from statseye.engine.season.__main__ import main
from statseye.engine.season.application import Application
from statseye.engine.season.places import doubting, exhibit
from statseye.engine.season.predict import DURING, FRESH, KINDS, Calls, Desk, read
from statseye.engine.season.server import Server, respond, shell
from statseye.engine.season.timeline import Records
from statseye.engine.season.travel import Clock, Traveller, clocked
from statseye.engine.season.views import VIEWS

assert four and soccer
DRAWS = 200
DAY = "2026-10-24"  # Noon of it. Two games are on for the evening, and two for two days later.
TONIGHT = "game-03-1"  # Alder Bay and Brinmouth.
OTHER = "game-03-2"  # Dunmere and Corran.
LATER = "game-04-1"  # Dunmere and Alder Bay.


class Wall:
    """A clock on the wall that is moved by hand."""

    def __init__(self, now):
        self.now = instant(now)

    def __call__(self):
        return self.now


def desk(place, now=DAY, **how):
    return Desk([place], now=now, **{"wall": Wall("2026-12-19T20:00:00Z"), **how})


def real(place, **more):
    """The same competition as if it were played somewhere, so that the clock on the wall counts."""
    return replace(place, invented=False, opening=None, **more)


def seen(app, view="predict", **more):
    return app.answer(view, app.select({"draws": DRAWS}), **more)["data"]


def call(app, text, chance=0.6, **more):
    return app.act({"do": "call", "text": text, "chance": chance, **more})


def rows(body):
    return [*body["on"]["rows"], *body["next"]["rows"], *body["season"]["rows"]]


def row(body, id):
    return next(r for r in rows(body) if id in (r.get("game"), r.get("what")))


def off(app, place_=None):
    """Why each thing that was said does not count, or None where it does, in order."""
    place = place_ or next(iter(app.places.values()))
    return [x.first["off"] for x in app.things(place)[0].values() if x.first]


def said(app, s, question):
    """What the page where anything can be asked says of something."""
    (answer,) = app.answer("ask", s, question=f"chance of {question}")["data"]["answers"]
    return answer["rows"][0]


def count(app, kind="before"):
    return next(r for r in module.tally(app) if r["key"] == kind)


# First one's own chance, and then the forecast.


def test_no_forecast_is_told_before_a_chance_or_a_word(four):
    app = desk(four)
    body = seen(app)
    assert len(body["next"]["rows"]) == 2 and len(body["season"]["rows"]) > 2
    assert all(r["told"] is None and r["said"] == [] and r["off"] is None for r in rows(body))
    plain = Application([clocked(four, Clock(instant(noons(four, 4)[0]), "America/New_York"))])
    s = plain.select({"draws": DRAWS, "cutoff": noons(four, 4)[0]})
    figures = [said(plain, s, q)["value"] for q in (
        "beats(alder-bay, next)", "champion(alder-bay)", "reaches(alder-bay, final)")]  # fmt: skip
    text = json.dumps(body)
    assert not any(repr(x) in text for x in figures)
    # A chance of one thing tells the forecast of that thing alone.
    made = call(app, "Alder Bay beats Brinmouth")
    assert made == {"kept": True, "words": "Alder Bay beats Brinmouth", "kind": "before",
                    "chance": 0.6, "why": None,
                    "ask": {"kind": "games", "team": "alder-bay", "games": [TONIGHT], "least": 1}}  # fmt: skip
    body = seen(app)
    assert [r["game"] for r in rows(body) if r["told"] and "game" in r] == [TONIGHT]
    assert row(body, TONIGHT)["told"]["value"] == figures[0]
    assert not any(repr(x) in json.dumps(body) for x in figures[1:])
    # And one that is asked for without a chance is told too, and keeps none.
    assert app.act({"do": "show", "team": "alder-bay", "what": "champion"})["kept"] is False
    last = row(seen(app), "champion")
    assert last["told"]["value"] == figures[1] and last["said"] == []
    assert [m["words"] for m in seen(app)["mine"]] == ["Alder Bay beats Brinmouth"]


def test_it_is_the_forecast_of_the_other_pages_at_that_moment(four):
    app = desk(four)
    call(app, "Alder Bay beats Brinmouth")
    call(app, "Corran wins the title", 0.2)
    body = seen(app, team="corran")
    other = Application([four])
    s = other.select({"draws": DRAWS, "cutoff": noons(four, 4)[0]})
    assert body["now"]["simulation"] == other.world(s).before.id
    for id, question in ((TONIGHT, "beats(alder-bay, next)"), ("champion", "champion(corran)")):
        figure = said(other, s, question)
        told = row(body, id)["told"]
        assert (told["value"], told["error"]) == (figure["value"], figure["error"])


def test_the_forecast_is_told_for_whom_a_chance_was_given(four):
    app = desk(four)
    call(app, "Brinmouth beats Alder Bay", 0.3)
    r = row(seen(app), TONIGHT)
    assert r["ask"]["team"] == "alder-bay" and r["told"]["team"] == "brinmouth"
    home = desk(four)
    call(home, "Alder Bay beats Brinmouth", 0.3)
    assert isclose(r["told"]["value"] + row(seen(home), TONIGHT)["told"]["value"], 1)


def test_it_is_of_now_whatever_else_was_selected(four):
    app = desk(four)
    call(app, "Alder Bay beats Brinmouth")
    now = canonical(seen(app))
    earlier = app.select({"draws": DRAWS, "cutoff": noons(four, 1)[0],
                          "scenario": {"force": {LATER: {"winner": "dunmere"}}}})  # fmt: skip
    assert canonical(app.answer("predict", earlier)["data"]) == now
    other = {"scenario": {"force": {LATER: {"winner": "dunmere"}}}}
    refused("you are in a season that did not happen", app.act,
            {"do": "call", "text": "Corran wins the title", "chance": 0.5, "selection": other})  # fmt: skip
    assert len([s for s in app.calls.steps if s["do"] == "call"]) == 1


# What can be said.


def test_what_is_typed_becomes_something_the_results_settle(four, soccer):
    season = four.read(instant(noons(four, 4)[0])).season
    ends = lambda t, what: {"kind": "season", "team": t, "what": what, "games": []}  # noqa: E731
    wins = lambda t, g: {"kind": "games", "team": t, "games": [g], "least": 1}  # noqa: E731
    for text, want in {
        "Alder Bay beats Brinmouth": wins("alder-bay", TONIGHT),
        "Brinmouth beats Alder Bay": wins("brinmouth", TONIGHT),
        "beats(alder-bay, next)": wins("alder-bay", TONIGHT),
        "beats(alder-bay, dunmere)": wins("alder-bay", LATER),
        'beats(alder-bay, dunmere, "2026-11-02")': wins("alder-bay", "game-07-1"),
        f"beats(dunmere, {LATER})": wins("dunmere", LATER),
        "Corran wins the title": ends("corran", "champion"),
        "playoffs(corran)": ends("corran", "reaches semifinals"),
        "reaches(corran, final)": ends("corran", "reaches final"),
        "first(corran)": ends("corran", "place 1"),
        "seed(corran) <= 2": ends("corran", "place 2"),
        "wins(corran) >= 7": ends("corran", "wins 7"),
        "wins(corran) > 7": ends("corran", "wins 8"),
    }.items():
        assert read(season, text) == want, text
    for text in ("wins(corran) = 7", "wins(corran) <= 7", "seed(corran) = 2", "seed(corran) >= 2",
                 "wins(corran, left) >= 2", "losses(corran) >= 2", "not champion(corran)",
                 "champion(corran) and champion(dunmere)", "meets(corran, dunmere)",
                 "wins(corran) > wins(dunmere)"):  # fmt: skip
        refused("no chance is taken of that here", read, season, text)
    with pytest.raises((Unsupported, ValueError)):
        read(season, "Alder Bay will do well")
    table = soccer.read(instant(noons(soccer, 12)[0])).season
    a = table.competition.ids[0]
    for what in ("champion", "relegated"):
        assert read(table, f"finishes({a}, {what})") == ends(a, what)


def test_a_game_of_a_knockout_is_found_by_who_plays_it(four):
    app = desk(four, now=None)
    assert call(app, "Alder Bay beats Corran", 0.8)["ask"]["games"] == ["1-4-game-2"]
    assert row(seen(app), "1-4-game-2")["told"]["team"] == "alder-bay"


def test_what_is_not_a_step_changes_nothing(four):
    app = desk(four)
    for text, body in (
        ("None is no step here", {}),
        ("'estimate' is no step here", {"do": "estimate", "chance": 0.5}),
        ("call takes no odds", {"do": "call", "text": "Corran wins the title", "odds": 3}),
        ("show takes no chance", {"do": "show", "text": "Corran wins the title", "chance": 0.4}),
        ("say how likely it is", {"do": "call", "text": "Corran wins the title"}),
        ("a chance is from 0 to 100%", {"do": "call", "text": "Corran wins the title", "chance": 2}),
        ("and not both", {"do": "call", "text": "x", "team": "corran", "chance": 0.4}),
        ("say who it is of", {"do": "call", "team": "corran", "chance": 0.4}),
        ("say who it is of", {"do": "call", "what": "champion", "chance": 0.4}),
        ("say who it is of", {"do": "call", "game": TONIGHT, "chance": 0.4}),
        ("no game nowhere is listed", {"do": "call", "team": "corran", "game": "nowhere", "chance": 0.4}),
        ("Corran is not in that game", {"do": "call", "team": "corran", "game": TONIGHT, "chance": 0.4}),
        ("'wins it all' is not asked", {"do": "call", "team": "corran", "what": "wins it all", "chance": 0.4}),
        ("from 1 to 50 things", {"rows": []}),
        ("from 1 to 50 things", {"rows": [{"do": "show", "text": "x"}] * 51}),
        ("several things in one go take no do", {"rows": [{}], "do": "call"}),
        ("all are of one selection", {"rows": [{"do": "show", "text": "x", "selection": {}}]}),
        ("all are of one selection", {"rows": [3]}),
        ("a step is an object", [1]),
    ):  # fmt: skip
        refused(text, app.act, body)
    assert app.calls.steps == []


def test_several_are_kept_or_none(four):
    app = desk(four)
    one = {"do": "call", "text": "Alder Bay beats Brinmouth", "chance": 0.6}
    refused("it is over", app.act,
            {"rows": [one, {"do": "call", "team": "corran", "game": "game-02-1", "chance": 0.5}]})  # fmt: skip
    refused("one thing is said twice", app.act, {"rows": [one, {"do": "show", "text": "Brinmouth beats Alder Bay"}]})  # fmt: skip
    assert app.calls.steps == []
    told = app.act(
        {"rows": [one, {"do": "show", "text": "Corran wins the title"}], "selection": {}}
    )
    assert [r["kept"] for r in told["rows"]] == [True, False]
    assert [s["do"] for s in app.calls.steps] == ["call", "show"]


# Of what nobody here knows yet.


def test_no_chance_is_taken_of_what_is_known(four):
    app = desk(four)
    on = lambda game, team: {"do": "call", "game": game, "team": team, "chance": 0.5}  # noqa: E731
    refused("it is over", app.act, on("game-02-1", "corran"))
    last = desk(four, now=None)
    refused("that has come about already", last.act,
            {"do": "call", "team": "corran", "what": "reaches semifinals", "chance": 0.9})  # fmt: skip
    for r in seen(last)["season"]["rows"]:
        assert (r["closed"] is None) == (r["stands"] == "open")
    end = desk(four, now=stamp(four.end))
    refused(
        "no longer be", end.act, {"do": "call", "team": "corran", "what": "champion", "chance": 0.1}
    )
    body = seen(end)
    assert (
        body["next"]["rows"] == [] and body["next"]["why"] and body["on"]["why"] == "no game is on"
    )
    assert all(r["closed"] and r["told"] is None for r in body["season"]["rows"])


def test_a_game_that_began_since_the_records_were_made_is_no_prediction(four):
    place, wall = real(four), Wall("2026-10-24T22:59:59Z")
    app = desk(place, wall=wall)
    assert {r["game"] for r in seen(app)["next"]["rows"]} == {TONIGHT, OTHER}
    call(app, "Alder Bay beats Brinmouth")
    wall.now += timedelta(seconds=1)
    refused(
        "it has begun since",
        app.act,
        {"do": "call", "game": OTHER, "team": "corran", "chance": 0.5},
    )
    refused("it has begun since", app.act, {"do": "show", "game": OTHER, "team": "corran"})
    body = seen(app)
    assert body["now"]["begun"] == 2 and body["next"]["day"] == "2026-10-26"
    # Somebody's next game is the next that can be predicted.
    assert call(app, "beats(corran, next)")["ask"]["games"] == ["game-04-2"]
    refused("no game that can still be predicted is listed for 2026-10-24", seen, app, day=DAY)
    # How a season ends is open until the last game listed has begun, by the same clock.
    wall.now = instant("2026-11-13T22:59:59Z")
    call(app, "Corran wins the title", 0.2)
    wall.now += timedelta(seconds=1)
    refused("the last game listed has begun", app.act, {"do": "call", "text": "Dunmere wins the title", "chance": 0.2})  # fmt: skip
    body = seen(app, team="dunmere")
    assert body["season"]["why"] and all(r["closed"] for r in body["season"]["rows"])
    # One that is made up is played by nobody's clock.
    made = desk(four, wall=wall)
    call(made, "Dunmere beats Corran")
    now = seen(made)["now"]
    assert (now["begun"], now["today"], now["tomorrow"]) == (0, DAY, "2026-10-25")
    # Today is by the clock on the wall, and by the zone the games are told in.
    wall.now = instant("2026-10-26T03:00:00Z")
    now = seen(desk(place, wall=wall))["now"]
    assert (now["today"], now["tomorrow"], now["old"]) == ("2026-10-25", "2026-10-26", 1)


def test_a_game_that_is_on_takes_records_of_the_last_minutes(four):
    on, at = "Corran beats Alder Bay", "2026-11-18T00:35:00Z"
    place, wall = real(four), Wall(at)
    app = desk(place, now=at, wall=wall)
    # By what was last heard of the game itself, which is a little before the records end.
    heard = {f.id: app.heard(app.places[place.key], f)
             for f in place.read(instant(at)).season.fixtures if f.status == "in_progress"}  # fmt: skip
    assert all(instant(at) - timedelta(minutes=2) < x <= instant(at) for x in heard.values())
    wall.now = heard["1-4-game-2"] + FRESH
    assert call(app, on)["kind"] == DURING
    assert seen(app)["now"]["today"] == "2026-11-17"
    wall.now = max(heard.values()) + FRESH + timedelta(seconds=1)
    other = {"do": "call", "game": "2-3-game-2", "team": "dunmere", "chance": 0.5}
    refused("nothing was heard of it since 7:3", app.act, other)
    body = seen(app)
    assert all(r["closed"] for r in body["on"]["rows"]) and len(body["on"]["rows"]) == 2
    assert body["on"]["rows"][0]["live"]["home"] == 74
    # With nothing on by records that are old, it is said that they are.
    assert "not of this minute" in seen(desk(place, wall=Wall("2026-10-24T17:00:00Z")))["on"]["why"]
    assert seen(desk(place, wall=Wall("2026-10-24T16:10:00Z")))["on"]["why"] == "no game is on"


def stopped(four, tmp_path, at, copied):
    """The league as a source that told nothing after a moment, read at a later one: what a copy
    made now of a service that stopped then holds."""
    records = four.open()
    (source,) = records.sources
    facts = [f for f in source.ledger.view(source.scope).changes(four.end)
             if f.available_at <= instant(at)]  # fmt: skip
    path = tmp_path / f"stopped-{len(list(tmp_path.iterdir()))}.sqlite"
    with Ledger(path) as ledger:
        ledger.append(facts, provenance={})
    rules = four.read(four.start).season.competition
    opens = lambda: Records(rules, [replace(source, ledger=Ledger(path))])  # noqa: E731
    return real(four, open=opens, end=instant(copied))


def test_records_are_as_old_as_what_they_last_heard(four, tmp_path):
    """A copy made now of a source that stopped is no news of now, whatever time it carries."""
    noon, next_noon = "2026-10-24T16:00:00Z", "2026-10-25T16:00:00Z"
    # Copied a day after the source stopped: two games should have begun, with no word of them.
    old = stopped(four, tmp_path, noon, next_noon)
    body = seen(desk(old, now=None, wall=Wall(next_noon)))
    now = body["now"]
    assert (now["unresolved"], now["begun"]) == (2, 0) and instant(now["heard"]) < instant(noon)
    assert body["on"]["rows"] == [] and body["on"]["why"].startswith("2 games should have begun")
    assert "not known here" in body["on"]["why"]
    assert "2 games should have begun by then" in module.words(body)
    # The same source, heard from until the copy: nothing is on, and that is known.
    whole = stopped(four, tmp_path, next_noon, next_noon)
    body = seen(desk(whole, now=None, wall=Wall(next_noon)))
    assert (body["now"]["unresolved"], body["on"]["why"]) == (0, "no game is on")
    assert body["now"]["heard"] > now["heard"]
    # A day with no game: the source stopped, and no start has passed since. Nothing is missing.
    quiet = stopped(four, tmp_path, noon, "2026-10-24T18:00:00Z")
    body = seen(desk(quiet, now=None, wall=Wall("2026-10-24T18:00:00Z")))
    assert (body["now"]["unresolved"], body["on"]["why"]) == (0, "no game is on")
    assert len(body["next"]["rows"]) == 2
    # Whoever opens the copy later is told of both: what had begun by it, and what has since.
    body = seen(desk(old, now=None, wall=Wall("2026-10-27T03:00:00Z")))
    assert (body["now"]["unresolved"], body["now"]["begun"]) == (2, 2)


def test_a_game_under_way_is_taken_by_what_was_last_heard_of_it(four, tmp_path):
    at, later = "2026-11-18T00:35:00Z", "2026-11-18T00:55:00Z"
    on = {"do": "call", "text": "Corran beats Alder Bay", "chance": 0.5}
    # The source stopped while it was on. A copy made a while later still has it under way.
    late = desk(stopped(four, tmp_path, at, later), now=None, wall=Wall(later))
    refused("nothing was heard of it since 7:3", late.act, on)
    body = seen(late)
    assert len(body["on"]["rows"]) == 2 and all(r["closed"] for r in body["on"]["rows"])
    # Once it tells again, the same game is taken at the same time of day.
    again = stopped(four, tmp_path, later, later)
    game = next(f for f in again.read(instant(later)).season.fixtures if f.status == "in_progress")
    back = desk(again, now=None, wall=Wall(later))
    assert instant(later) - back.heard(back.places[again.key], game) < FRESH
    assert back.act(on)["kind"] == DURING


def test_a_game_put_off_has_not_begun_and_is_not_missing(four, tmp_path):
    place, at, game = moved(four, tmp_path, put_off("postponed", 3))
    after = stamp(game.starts + timedelta(hours=1))
    app = desk(real(place), now=after, wall=Wall(after))
    f = app.places[place.key].read(instant(after)).season.fixture(game.id)
    assert f.status == "postponed"
    body = seen(app)
    assert game.id not in {r["game"] for r in rows(body) if "game" in r}
    # It is not one that should have begun with no word of it, nor one that began since.
    assert (body["now"]["unresolved"], body["now"]["begun"]) == (0, 0)
    assert [r["game"] for r in body["on"]["rows"]] == [TONIGHT]
    refused("it was put off", app.act, {"do": "call", "game": game.id, "team": "corran", "chance": 0.5})  # fmt: skip
    early = desk(real(place), now=at, wall=Wall(after))
    assert early.places[place.key].read(instant(at)).season.fixture(game.id).status == "upcoming"
    assert seen(early)["now"]["begun"] == 2  # By the day it was listed for then, it has.


def test_a_game_without_sides_or_a_day_or_that_is_off_is_not_taken(four, tmp_path):
    place, _, game = moved(four, tmp_path, put_off("cancelled", 60))
    app = desk(place)
    f = place.read(instant(noons(four, 4)[0])).season.fixture(game.id)
    assert f.status == "canceled"
    refused(
        "it was called off", app.act, {"do": "call", "game": f.id, "team": "corran", "chance": 0.5}
    )
    season = four.read(instant(noons(four, 4)[0])).season
    f = season.fixture(TONIGHT)
    closed = lambda **how: app.closed(app.places[four.key], season, replace(f, **how))  # noqa: E731
    assert closed() is None
    assert closed(starts=None) == "no day is set for it"
    assert closed(home=None) == "nobody knows yet who plays in it"
    assert closed(starts=season.cutoff) == "it has begun, and nothing of it is on record here"


# What counts.


def test_a_chance_counts_where_nothing_had_been_told_of_that_day(four):
    app = desk(four)
    call(app, "Alder Bay beats Brinmouth")
    # The forecast of one game says nothing of another, nor of how the season ends for somebody.
    call(app, "Dunmere beats Corran")
    call(app, "Corran wins the title", 0.2)
    # That of one team's season says something of everything else of theirs, and nothing of others.
    call(app, "reaches(corran, final)", 0.4)
    call(app, "Dunmere wins the title", 0.3)
    said = "a forecast of that day had been told before it"
    assert off(app) == [None, None, None, said, None]
    # Pages that hold no forecast can be looked at. Any other may tell one.
    quiet = desk(four)
    for view in module.QUIET:
        try:
            quiet.answer(view, quiet.select({"draws": DRAWS}))
        except Unsupported:
            pass
    call(quiet, "Alder Bay beats Brinmouth")
    quiet.answer("today", quiet.select({"draws": DRAWS}))
    assert row(seen(quiet), OTHER)["off"] == said
    call(quiet, "Dunmere beats Corran")
    assert off(quiet) == [None, said]
    # A chance given again is kept, and the first is the one that counts.
    call(app, "Alder Bay beats Brinmouth", 0.9)
    held = row(seen(app), TONIGHT)
    assert [x["chance"] for x in held["said"]] == [0.6, 0.9] and held["off"] is None
    assert held["said"][1]["off"] == "its forecast had been told before it"


def test_a_forecast_the_page_tells_anew_is_one_that_was_told(four, tmp_path):
    """Whoever asked of a team yesterday is told its forecast of today on opening the page."""
    old = desk(four, folder=tmp_path)
    call(old, "Corran wins the title", 0.2)
    call(old, "Alder Bay beats Brinmouth")
    yesterday = row(seen(old, team="corran"), "champion")["told"]["value"]
    assert [s["do"] for s in old.calls.steps] == ["call", "call", "look"]
    new = desk(four, now="2026-10-25", folder=tmp_path)
    # Before the page is opened nothing of today was told, and a chance of it counts.
    call(new, "wins(corran) >= 4", 0.5)
    page = seen(new, team="corran")
    assert row(page, "champion")["told"]["value"] != yesterday
    told = [s for s in new.calls.steps if s["do"] == "told"]
    # What was said today was told today already, and is not told anew.
    assert [(s["at"], s["kind"], s["ask"]["what"], s["format"]) for s in told] == [
        ("2026-10-25T16:00:00.000000Z", "season", "champion", module.FORMAT)]  # fmt: skip
    # The page that told it says of everything else of theirs that it would not count any more.
    said = "a forecast of that day had been told before it"
    assert row(page, "reaches final")["off"] == said
    call(new, "reaches(corran, final)", 0.4)
    # Another team's is as open as before, and so is a game.
    call(new, "Dunmere wins the title", 0.3)
    call(new, "Dunmere beats Alder Bay")
    assert off(new) == [None, None, None, said, None, None]
    # It is kept once for each moment, however often the page is opened.
    seen(new, team="corran")
    seen(desk(four, now="2026-10-25", folder=tmp_path), team="corran")
    assert sum(s["do"] == "told" for s in new.calls.fresh()) == 1
    # A game's forecast is told anew as well, and spoils nothing but itself.
    assert row(seen(desk(four, now="2026-10-24T20:00:00Z", folder=tmp_path)), TONIGHT)["told"]


def test_what_was_kept_before_the_page_wrote_down_what_it_told_is_marked(four, tmp_path):
    old = desk(four, folder=tmp_path)
    call(old, "Corran wins the title", 0.2)
    new = desk(four, now="2026-10-25", folder=tmp_path)
    call(new, "reaches(corran, final)", 0.4)
    call(new, "Dunmere wins the title", 0.3)
    assert off(new) == [None, None, None]
    # The same steps as an earlier version kept them: no mark of how they were written.
    lines = [json.loads(x) for x in (tmp_path / "calls.jsonl").read_text().splitlines()]
    (tmp_path / "calls.jsonl").write_text("".join(
        canonical({k: v for k, v in s.items() if k not in ("format", "view")}) + "\n" for s in lines))  # fmt: skip
    then = desk(four, now="2026-10-25", folder=tmp_path)
    assert off(then) == [None, module.UNSURE, None]
    said = next(iter(x for x in then.things(then.places[four.key])[0].values()
                     if x.ask.get("what") == "reaches final")).first  # fmt: skip
    assert said["unsure"] is True
    end = desk(four, now=stamp(four.end), folder=tmp_path)
    assert count(end, "season")["left"] == {"open": 0, "aided": 0, "void": 0, "unsure": 1}
    assert count(end, "season")["answers"] == 2
    assert "Not counted: the page told the forecast of that day" in module.words(
        seen(then, team="corran")
    )


def test_the_page_is_written_down_at_the_moment_it_showed(four, tmp_path):
    """It is always of now, whatever was selected, and tells what came of things until then."""
    prior = desk(four, now="2026-10-23", folder=tmp_path)
    call(prior, "Dunmere beats Alder Bay")
    newer = desk(four, now="2026-10-27", folder=tmp_path)
    answer = newer.answer("predict", newer.select({"cutoff": "2026-10-24T16:00:00Z", "draws": DRAWS}))["data"]  # fmt: skip
    assert answer["now"]["at"] == "2026-10-27T16:00:00.000000Z" and answer["mine"][0]["over"]
    look = newer.calls.steps[-1]
    assert (look["do"], look["at"], look["view"]) == ("look", answer["now"]["at"], "predict")
    earlier = desk(four, now="2026-10-25", folder=tmp_path)
    call(earlier, "Dunmere wins the title")
    assert off(earlier)[-1] == "later results had been looked at before it"
    # Any other view is of the moment that was selected, and is written down at that.
    newer.answer("today", newer.select({"cutoff": "2026-10-24T16:00:00Z", "draws": DRAWS}))
    assert newer.calls.steps[-1]["at"] == "2026-10-24T16:00:00.000000Z"


def test_one_game_has_one_chance_wherever_it_is_asked_of(four):
    """Who wins a game is told by the chance it is played with, and not by counting seasons."""
    from statseye.engine.season.views import _odds

    app = desk(four)
    call(app, "Alder Bay beats Brinmouth")
    call(app, "Corran beats Dunmere", 0.4)  # The side away.
    call(app, "Corran wins the title", 0.2)
    s = app.select({"draws": DRAWS})
    world = app.world(s)
    odds = {id: _odds(world.before.plan, world.season.fixture(id)) for id in (TONIGHT, OTHER)}
    body = seen(app, team="corran")
    home, away, title = (
        row(body, TONIGHT)["told"],
        row(body, OTHER)["told"],
        row(body, "champion")["told"],
    )
    assert (home["value"], home["error"], home["how"]) == (odds[TONIGHT]["home"], 0.0, "direct")
    assert (away["value"], away["team"]) == (1 - odds[OTHER]["home"], "corran")
    assert title["how"] == "sampled" and title["error"] > 0
    # The page where anything is asked gives the same, with the count of seasons beside it.
    asked = said(app, s, "beats(alder-bay, brinmouth)")
    assert asked["value"] == home["value"] and asked["how"] == "direct"
    assert abs(asked["sampled"]["value"] - asked["value"]) < 4 * asked["sampled"]["error"]
    assert asked["support"]["word"] == "enough" and "no count" in asked["support"]["why"]
    # With more seasons drawn it is the same figure, where a count of them would not be.
    more = said(app, app.select({"draws": 2 * DRAWS}), "beats(alder-bay, brinmouth)")
    assert more["value"] == asked["value"] and more["sampled"]["value"] != asked["sampled"]["value"]
    # Given something, together with something, or with something put in, it is counted.
    for q in ("beats(alder-bay, brinmouth) given beats(corran, dunmere)",
              "beats(alder-bay, brinmouth) and beats(corran, dunmere)",
              f"beats(alder-bay, brinmouth) if {OTHER} = corran"):  # fmt: skip
        assert said(app, s, q)["how"] == "sampled", q


def test_what_is_said_in_one_go_was_said_before_any_of_it_was_told(four):
    app = desk(four)
    text = ("Corran wins the title", "reaches(corran, final)", "Alder Bay beats Brinmouth")
    app.act({"rows": [{"do": "call", "text": t, "chance": 0.5} for t in text]})
    assert off(app) == [None] * 3
    call(app, "playoffs(corran)", 0.6)
    assert off(app)[-1] == "a forecast of that day had been told before it"
    # Asking to be told, in the same go, does not spoil the others in it.
    other = desk(four)
    other.act(
        {"rows": [{"do": "show", "text": text[0]}, {"do": "call", "text": text[1], "chance": 0.5}]}
    )
    assert off(other) == [None]


def test_every_other_page_is_taken_to_tell_a_forecast():
    assert set(module.QUIET) < set(VIEWS) and {"today", "ask", "insight"}.isdisjoint(module.QUIET)


def test_a_forecast_once_told_of_something_spoils_it_for_good(four, tmp_path):
    app = desk(four, now=noons(four, 3)[0], folder=tmp_path)
    app.act({"do": "show", "text": "Alder Bay beats Brinmouth"})
    app.answer("today", app.select({"draws": DRAWS}))
    # On the next day a forecast of the day before is an old one, but not of what it was itself of.
    app = desk(four, folder=tmp_path)
    call(app, "Alder Bay beats Brinmouth")
    call(app, "Dunmere beats Corran")
    assert off(app) == ["its forecast had been told before it", None]


def test_a_day_is_one_by_the_clock_there(four, tmp_path):
    # Ten in the evening there and one in the morning after are two days, though one by UTC.
    for at, then, want in (
        ("2026-10-25T02:30:00Z", "2026-10-25T03:30:00Z", True),
        ("2026-10-25T03:30:00Z", "2026-10-25T05:00:00Z", False),
    ):
        folder = tmp_path / at[11:13]
        first = desk(four, now=at, folder=folder)
        first.answer("today", first.select({"draws": DRAWS}))
        app = desk(four, now=then, folder=folder)
        call(app, "Dunmere beats Alder Bay")
        assert (off(app) == ["a forecast of that day had been told before it"]) is want


def test_what_is_on_goes_by_its_moment(four, tmp_path):
    first = desk(four, now=None, folder=tmp_path)
    first.answer("today", first.select({"draws": DRAWS}))
    late = desk(four, now="2026-11-18T00:36:00Z", folder=tmp_path)
    call(late, "Corran beats Alder Bay")
    assert off(late) == [None]
    again = desk(four, now="2026-11-18T00:36:00Z")
    again.answer("today", again.select({"draws": DRAWS}))
    call(again, "Corran beats Alder Bay")
    assert off(again) == ["a forecast of that day had been told before it"]


def test_nothing_counts_once_later_results_were_looked_at(four, tmp_path):
    seen(desk(four, now=noons(four, 6)[0], folder=tmp_path))  # It told no forecast, and results.
    app = desk(four, folder=tmp_path)
    assert row(seen(app), TONIGHT)["off"] == "later results had been looked at before it"
    call(app, "Alder Bay beats Brinmouth")
    assert off(app) == ["later results had been looked at before it"]


def test_what_was_seen_of_it_in_a_round_is_known_here_from_then_on(four, tmp_path):
    """A season can be played as one gone by and taken for the one that is on, by its records."""
    later, aside = "later results had been looked at before it", "Alder Bay beats Brinmouth"
    wall = Wall("2026-12-18T20:00:00Z")
    app = desk(four, folder=tmp_path, wall=wall)
    call(app, aside)
    wall.now += timedelta(hours=1)
    gone = Traveller([four], folder=tmp_path, warm=False, wall=wall)
    gone.act({"do": "begin", "at": noons(four, 6)[0]})  # It tells the table of that day.
    assert row(seen(app), OTHER)["off"] == later
    call(app, "Dunmere beats Corran")
    call(app, "Corran wins the title", 0.2)
    # What was said before the round was begun stays as it was.
    assert off(app) == off(desk(four, folder=tmp_path)) == [None, later, later]
    # On a day that is further on nothing later had been seen.
    far = desk(four, now=noons(four, 7)[0], folder=tmp_path, wall=wall)
    call(far, "Alder Bay beats Corran")
    assert off(far)[-1] is None


def test_what_a_question_without_a_name_told_is_known_once_the_names_are(four, tmp_path):
    wall = Wall("2026-12-18T20:00:00Z")
    for names, folder in ((True, tmp_path / "told"), (False, tmp_path / "untold")):
        gone = dealer(four, folder=folder, wall=wall)
        through(gone, names=names, kind="season", knew="no")
        b = gone.blinds[0]
        at = stamp(b.at - timedelta(days=1))
        app = desk(four, now=at, folder=folder, wall=wall)
        team, what = b.ask["team"], b.ask["what"]
        app.act({"do": "call", "team": team, "what": what, "chance": 0.4})
        assert (off(app) == ["later results had been looked at before it"]) is names


def test_a_round_that_was_only_begun_was_looked_at(four):
    """Before, a round had to have its question settled to count as seen: somebody could look at
    the table of a later day, begin again on an earlier one, and have that count."""
    for after, want in ((6, False), (4, True)):
        app = Traveller([four], warm=False)
        app.act({"do": "begin", "at": noons(four, after)[0]})
        app.act({"do": "begin", "at": noons(four, 4)[0]})
        app.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
        app.act({"do": "estimate", "chance": 0.5, "change": "a defeat"})
        assert app.round.answers[0]["before_results"] is want
    # Where others had settled theirs, what they saw is theirs.
    app = Traveller([four], warm=False)
    for at, who in ((6, ["Ana", "Ben"]), (4, ["Cy", "Dee"])):
        app.act({"do": "begin", "at": noons(four, at)[0]})
        app.act({"do": "choose", "team": "corran", "what": "champion", "players": who,
                 "remembers": dict.fromkeys(who, "no")})  # fmt: skip
    app.act({"do": "estimate", "player": "Cy", "chance": 0.5, "change": "a defeat"})
    assert app.round.answers[0]["before_results"] is True


# What came.


def test_what_came_is_scored_once_and_by_kind(four, tmp_path):
    app = desk(four, folder=tmp_path)
    app.act({"rows": [
        {"do": "call", "text": "Alder Bay beats Brinmouth", "chance": 0.7},  # 118 to 113.
        {"do": "call", "text": "Corran beats Dunmere", "chance": 0.4},  # 121 to 128.
        {"do": "call", "text": "Alder Bay beats Dunmere", "chance": 0.55},  # 113 to 134, later.
        {"do": "call", "text": "Alder Bay wins the title", "chance": 0.25},  # They did.
    ]})  # fmt: skip
    call(app, "Alder Bay beats Brinmouth", 0.99)
    assert count(app)["left"] == {"open": 3, "aided": 0, "void": 0, "unsure": 0}
    assert count(app)["answers"] == 0
    assert all(m["score"] is None for m in seen(app)["mine"])
    live = desk(four, now=None, folder=tmp_path)
    call(live, "Corran beats Alder Bay", 0.2)  # 123 to 128.
    end = desk(four, now=stamp(four.end), folder=tmp_path)
    before, during, season = (count(end, k) for k in KINDS)
    assert (before["answers"], before["came"]) == (3, 1)
    assert isclose(before["score"], (0.3**2 + 0.4**2 + 0.55**2) / 3)
    assert isclose(before["due"], (0.7 * 0.3 + 0.4 * 0.6 + 0.55 * 0.45) / 3)
    assert isclose(before["said"], 0.7 + 0.4 + 0.55)
    assert sum(x["answers"] for x in before["steps"]) == 3
    assert (during["answers"], during["came"]) == (1, 0) and isclose(during["score"], 0.2**2)
    # How a season ends is one thing that came of it, so it is listed and no mean is made.
    assert (season["answers"], season["came"], season["score"], season["due"]) == (1, 1, None, None)
    mine = {m["words"]: m for m in seen(end)["mine"]}
    assert isclose(mine["Alder Bay wins the title"]["score"], 0.75**2)
    # There is no forecast of what is settled, though one was asked for while it was open.
    last = row(seen(end, team="alder-bay"), "champion")
    assert last["said"] and last["stands"] == "yes" and last["told"] is None
    assert (
        mine["Alder Bay beats Brinmouth"]["over"]
        and mine["Alder Bay beats Brinmouth"]["why"] is None
    )
    assert [list(KINDS)] == [[r["key"] for r in seen(end)["record"]]]


def test_a_chance_that_was_helped_is_kept_and_not_counted(four, tmp_path):
    app = desk(four, folder=tmp_path)
    app.act({"do": "show", "text": "Alder Bay beats Brinmouth"})
    call(app, "Alder Bay beats Brinmouth", 0.9)
    end = desk(four, now=noons(four, 6)[0], folder=tmp_path)
    (mine,) = seen(end)["mine"]
    assert mine["why"] == "its forecast had been told before it" and isclose(mine["score"], 0.01)
    assert count(end)["answers"] == 0 and count(end)["left"]["aided"] == 1


def test_a_game_that_was_called_off_or_had_begun_counts_for_nothing(four, tmp_path):
    off_, _, game = moved(four, tmp_path, put_off("cancelled", 1))
    text = "Corran beats Dunmere"
    app = desk(off_, folder=tmp_path / "off")
    assert call(app, text)["ask"]["games"] == [game.id]
    end = desk(off_, now=noons(four, 6)[0], folder=tmp_path / "off")
    assert count(end)["left"] == {"open": 0, "aided": 0, "void": 1, "unsure": 0}
    assert seen(end)["mine"][0]["why"] == "it was called off" and count(end)["answers"] == 0

    # It was said to begin earlier than was known when the chance was given.
    def sooner(listed, game):
        value = {**listed.data, "starts_at": "2026-10-24T15:00:00.000000Z"}
        told = dict(scope=listed.scope, source=listed.source, basis=listed.basis, event_id=game.id)
        return [Fact(kind="schedule", revision=2, value=value,
                     received_at=game.starts - timedelta(hours=1), **told),
                Fact(kind="result", revision=1, received_at=game.starts + timedelta(hours=3),
                     value={"score": {"corran": 121, "dunmere": 128}}, **told)]  # fmt: skip

    (tmp_path / "early").mkdir()
    early, _, game = moved(four, tmp_path / "early", sooner)
    app = desk(early, folder=tmp_path / "early")
    call(app, text)
    end = desk(early, now=noons(four, 6)[0], folder=tmp_path / "early")
    assert seen(end)["mine"][0]["why"] == "the game had begun"
    assert count(end)["left"]["aided"] == 1 and count(end)["answers"] == 0


def test_by_the_clock_on_the_wall_a_game_can_have_begun_too(four):
    wall = Wall("2026-10-24T22:00:00Z")
    app = desk(real(four), wall=wall)
    call(app, "Alder Bay beats Brinmouth")
    place = app.places[four.key]
    (x,) = app.things(place)[0].values()
    season = place.read(place.end).season
    assert module.came(place, season, x)["why"] is None
    x.said[0]["wall"] = "2026-10-24T23:00:00Z"
    assert module.came(place, season, x)["why"] == "the game had begun"
    assert module.came(desk(four).places[four.key], season, x)["why"] is None


# What is kept.


def test_two_programs_keep_to_one_file(four, tmp_path):
    one, two = (desk(four, folder=tmp_path) for _ in range(2))
    call(one, "Alder Bay beats Brinmouth")
    two.act({"do": "show", "text": "Dunmere beats Corran"})
    call(one, "Dunmere beats Corran", 0.5)
    assert off(one) == off(two) == [None, "its forecast had been told before it"]
    kept = (tmp_path / "calls.jsonl").read_text().splitlines()
    assert [json.loads(x)["n"] for x in kept] == [1, 2, 3] == [s["n"] for s in two.calls.fresh()]
    # Many at once lose nothing.
    each = [desk(four, folder=tmp_path) for _ in range(4)]
    work = [threading.Thread(target=lambda a=a: [a.act({"do": "show", "text": "Corran wins the title"})
                                                 for _ in range(5)]) for a in each]  # fmt: skip
    for t in work:
        t.start()
    for t in work:
        t.join()
    steps = Calls(tmp_path).steps
    assert [s["n"] for s in steps] == list(range(1, 24)) and not (
        tmp_path / "rounds.jsonl"
    ).exists()


def test_a_line_that_was_cut_off_is_said_and_the_rest_is_kept(four, tmp_path):
    call(desk(four, folder=tmp_path), "Alder Bay beats Brinmouth")
    file = tmp_path / "calls.jsonl"
    with file.open("a") as f:
        f.write('{"do":"call","n":2')
    app = desk(four, folder=tmp_path)
    assert seen(app)["cut"] == 1 and len(seen(app)["mine"]) == 1
    call(app, "Dunmere beats Corran")
    assert len(seen(desk(four, folder=tmp_path))["mine"]) == 2
    file.write_text("\n".join(x for x in file.read_text().splitlines() if '"n":1' not in x))
    with pytest.raises(ValueError, match="step 1 is missing"):
        desk(four, folder=tmp_path)


def test_a_look_is_written_down_once(four):
    app = desk(four)
    for _ in range(3):
        seen(app)
        app.answer("today", app.select({"draws": DRAWS}))
    assert [(s["do"], s["forecast"]) for s in app.calls.steps] == [("look", False), ("look", True)]


def test_without_a_folder_nothing_is_written(four, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    call(desk(four), "Alder Bay beats Brinmouth")
    assert list(tmp_path.iterdir()) == []


# Nothing later.


def test_no_view_holds_anything_after_now(four, tmp_path):
    at = instant(noons(four, 4)[0])
    less = until(four, at, tmp_path / "less.sqlite")
    both = [desk(p) for p in (four, replace(less, end=at, opening=None))]
    for app in both:
        call(app, "Alder Bay beats Brinmouth")
        call(app, "Corran wins the title", 0.2)

    def bare(x):
        if isinstance(x, dict):
            return {
                k: bare(v) for k, v in x.items() if k not in ("simulation", "before", "season_id")
            }
        return [bare(v) for v in x] if isinstance(x, list) else x

    one, two = (bare(seen(app)) for app in both)
    assert canonical(one) == canonical(two)
    refused("", both[0].select, {"cutoff": stamp(at + timedelta(seconds=1))})
    assert "1-4-game-1" not in json.dumps(seen(both[0], "shell"))


def test_a_moment_is_one_on_record_and_of_one_competition(four, soccer):
    with pytest.raises(ValueError, match="is on record from"):
        desk(four, now="2027-03-01")
    with pytest.raises(ValueError, match="a moment is given with one competition"):
        Desk([four, soccer], now=DAY)
    assert desk(four, now=None).select().cutoff == four.opening


def test_an_archive_opens_where_nothing_was_missing(four, tmp_path):
    """One that ends with a night whose results are not in is read to the last noon before it."""
    silent, _, game = moved(four, tmp_path, lambda listed, game: [])
    end = instant("2026-10-25T16:30:00Z")
    kept = replace(real(silent), end=end, rebuilt="estimated")
    assert any(f.status == "unresolved" for f in kept.read(end).season.fixtures)
    app = desk(kept, now=None, wall=Wall("2026-10-27T10:00:00Z"))
    assert app.select().cutoff == instant(noons(four, 4)[0])
    assert seen(app)["now"]["refused"] is None and seen(app)["now"]["begun"] == 4
    # With every result in it, it opens at its last noon. And records of this minute at their end.
    whole = desk(replace(real(four), end=end, rebuilt="estimated"), now=None)
    assert whole.select().cutoff == instant("2026-10-25T16:00:00Z")
    assert desk(replace(real(four), end=end), now=None).select().cutoff == end
    # Where no day of that week was complete there is nothing to go back to, and it is said.
    far = instant("2026-11-03T16:30:00Z")
    none = desk(replace(kept, end=far), now=None)
    assert none.select().cutoff == far and seen(none)["now"]["refused"]
    assert seen(none)["now"]["begun"] == 10  # And not the one before, of which nothing was heard.
    # Those of a postseason are counted as well.
    late = desk(real(four), now=noons(four, 28)[0], wall=Wall("2026-11-18T00:00:00Z"))
    assert seen(late)["now"]["begun"] == 2 and seen(late)["next"]["rows"] == []


# Seasons gone by.


@pytest.fixture
def both(four, soccer, tmp_path):
    past = Traveller([soccer], folder=tmp_path, warm=False)
    return desk(four, folder=tmp_path, past=past)


def test_a_season_is_on_or_gone_by_and_not_both(four):
    with pytest.raises(ValueError, match="either on or gone by"):
        desk(four, past=Traveller([four], warm=False))


def ask(app, path, **query):
    status, _, body = respond(app, path, query)
    return status, json.loads(body)


def test_seasons_gone_by_are_asked_under_their_own_address(both, four):
    status, told = ask(both, "/past/api/travel")
    assert status == 200 and told == both.past.answer("travel", both.past.select())
    assert ask(both, "/api/travel")[0] == 422  # Nothing is travelled where it is now.
    assert ask(both, "/past/api/shell")[1]["data"]["desk"] is True
    assert ask(both, "/api/shell")[1]["data"]["gone"] is True
    assert respond(both, "/past", {}) == respond(both, "/past/", {}) == respond(both, "/", {})
    assert ask(both, "/pastime/api/shell")[0] == ask(both, "/pastapi/shell")[0] == 404
    alone = desk(four)
    assert ask(alone, "/past/api/shell") == (404, {"refused": "no season gone by was opened"})
    assert ask(alone, "/api/shell")[1]["data"]["gone"] is False
    assert seen(alone)["past"]["why"] == "no season gone by was opened beside this one"
    assert Traveller([four], warm=False).desk is False


def test_each_side_takes_its_own_steps_over_the_wire(both, soccer):
    with Server(both, 0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        step = {"do": "call", "text": "Alder Bay beats Brinmouth", "chance": 0.6}
        assert post(server, step, **{"X-StatsEye": "0"})[0] == 403
        assert post(server, step)[0] == 200
        assert post(server, step, "/past/api/act")[0] == 422
        begin = {"do": "begin", "at": noons(soccer, 12)[0]}
        assert post(server, begin)[0] == 422
        assert post(server, begin, "/past/api/act")[0] == 200
        both.past = None
        assert post(server, begin, "/past/api/act")[0] == 403
        server.shutdown()
    assert len(seen(both)["mine"]) == 1


def test_the_page_tells_of_a_round_what_the_round_tells(both, soccer):
    past = seen(both)["past"]
    assert past["seasons"] == [soccer.title] and past["round"] is None and past["played"] == 0
    both.past.act({"do": "begin", "at": noons(soccer, 12)[0]})
    assert seen(both)["past"]["round"]["team"] is None
    rules = soccer.records.competition
    both.past.act({"do": "choose", "team": rules.ids[0], "what": "champion", "remembers": "no"})
    r = seen(both)["past"]["round"]
    assert r["team"] == rules.team(rules.ids[0]).name and r["words"] == "wins the title"
    assert r["at"] == stamp(instant(noons(soccer, 12)[0])) and r["step"] == "estimate"


def test_nothing_is_told_of_a_question_without_a_name(four, soccer, tmp_path):
    past = dealer(four, folder=tmp_path)
    app = Desk([soccer], past=past, folder=tmp_path, now=noons(soccer, 12)[0])
    past.act({"do": "deal"})
    body = seen(app)
    assert body["past"] == {"why": None, "hidden": True, "seasons": [], "round": None, "played": 0,
                            "dealt": 0, "record": None}  # fmt: skip
    for text in (json.dumps(body["past"]), module.words(body).split("## Seasons gone by")[1]):
        hides(text, four)
    assert "four" not in json.dumps(body) and "Alder Bay" not in json.dumps(body)
    assert ask(app, "/past/api/shell")[1]["data"]["desk"] is True


def test_what_was_done_in_seasons_gone_by_stands_beside_and_is_not_added(both, soccer):
    call(both, "Alder Bay beats Brinmouth")
    body = seen(both)
    assert body["past"]["record"] == {"answers": 0, "enough": 30, "score": None}
    assert [r["key"] for r in body["record"]] == list(KINDS)


# A fault that was here before: how reliable a game was looked up by the two teams alone.


def test_how_far_ahead_a_game_is_goes_by_the_day_that_was_said():
    season = synthetic.nba_format()
    pairs: dict = {}
    for f in sorted(season.remaining, key=lambda f: (f.starts, f.id)):
        pairs.setdefault(frozenset(f.sides), []).append(f)
    games = next(v for v in pairs.values() if len(v) >= 2 and season.day(v[0]) != season.day(v[1]))
    (a, b), far = games[0].sides, games[1]
    name = lambda t: json.dumps(season.competition.team(t).id)  # noqa: E731
    asked = trust.question(f'chance of beats({name(a)}, {name(b)}, "{season.day(far)}")').to_dict()
    ((_, days),) = trust._reads(asked, season)
    assert isclose(days, (far.starts - season.cutoff) / timedelta(days=1))
    plain = trust.question(f"chance of beats({name(a)}, {name(b)})").to_dict()
    ((_, days),) = trust._reads(plain, season)
    assert isclose(days, (games[0].starts - season.cutoff) / timedelta(days=1))


# The command, the interface and the page.


def test_the_command_says_what_the_interface_gives(four, tmp_path, capsys):
    base = [
        "predict",
        "--sport",
        "basketball",
        "--now",
        DAY,
        "--keep",
        str(tmp_path),
        "--draws",
        str(DRAWS),
    ]
    said = ["--call", "Alder Bay beats Brinmouth", "60%", "--why", "They are at home",
            "--show", "Corran wins the title", "--team", "corran"]  # fmt: skip
    assert main([*base, *said, "--json"]) == 0
    told = json.loads(capsys.readouterr().out)
    app = desk(four, folder=tmp_path)
    mine = app.answer("predict", app.select({"draws": DRAWS}), team="corran")
    told["data"]["now"].pop("wall")
    mine["data"]["now"].pop("wall")
    assert canonical(told) == canonical(json.loads(json.dumps(mine)))
    assert app.calls.steps[0]["why"] == "They are at home"
    assert main([*base, "--list"]) == 0
    out = capsys.readouterr().out
    assert "As known at noon on October 24, 2026. Everything here is made up." in out
    assert "game-03-1: Alder Bay beats Brinmouth: you said 60%; the forecast says" in out
    assert "The rows are never added up" in out and "No season gone by was opened" in out
    assert main([*base[:3], "--now", "2026-10-26", *base[5:], "--list"]) == 0
    assert "| Games, before they began | 1 | 0.160 | 0.240 | 0 | 0 |" in capsys.readouterr().out


def test_the_command_refuses_what_does_not_go_together(tmp_path, capsys):
    for text, args in (
        ("give one of --nba, --recorded, --watch, --auto and --sport", ["--nba", "2027", "--sport", "tennis"]),
        ("--day and --team go with", ["--sport", "basketball", "--day", DAY]),
        ("--why goes with one --call", ["--sport", "basketball", "--why", "x", "--list"]),
        ("a chance of something to come is one number", ["--call", "x", "40% to 60%"]),
        ("either on or gone by", ["--sport", "basketball", "--past-sport", "basketball", "--list"]),
        ("no such game", ["--sport", "basketball", "--now", "2026-11-23", "--call", "Corran beats Dunmere", "50%"]),
    ):  # fmt: skip
        assert main(["predict", *args]) == 2, args
        assert text in capsys.readouterr().err, args


def test_only_this_command_takes_chances_of_what_is_to_come(four):
    plain = Application([four])
    refused("are kept by the command predict", seen, plain)
    assert seen(plain, "shell")["desk"] is False
    travelled = Traveller([four], warm=False)
    refused("", seen, travelled)


def test_a_competition_without_a_season_says_so(four, tmp_path):
    football = exhibit(tmp_path / "football.sqlite", "football")
    app = Desk([four, football])
    s = app.select({"sport": "football", "draws": DRAWS})
    refused("no football competition", app.answer, "predict", s)
    refused("no football competition", app.act,
            {"do": "call", "text": "x", "chance": 0.5, "selection": {"sport": "football"}})  # fmt: skip
    assert len(app.answer("predict", app.select({"draws": DRAWS}))["data"]["record"]) == 3


def drawn(payload, folder, more=""):
    """The page drawn from what the interface gave, on stubs, and what its buttons would send."""
    html = shell()
    i = html.index("const DRAFT=new Map();")
    code = relied(html) + html[i : html.index("// What something that was asked is, in words", i)]
    stubs = STUBS.replace("HERE", '{"sel":{}}').replace("GAMES", "{}")
    stubs = stubs[: stubs.index("const dialogs=")]
    extra = """
const sent=[],INPUT="",pct0=p=>`${Math.round(100*p)}%`,span_=()=>"",bad=t=>t,noon=t=>t,ofDay=t=>t;
const turn=n=>"Q"+n,left=c=>String(c),SHELL={clocked:true,hidden:false},ENV={selection:{competition:"four"}};
const pick=(t,v,l)=>l.map(x=>x[1]).join(" "),location={href:""},read_=f=>parseFloat(f.value)/100,clean=x=>x;
const link=(t,x)=>{nav.push(x);return t},go=x=>nav.push(x),load=()=>nav.push("load");let shown=[];
function button(t,make){shown.push(text({kids:make().flat(9)}));return t}
async function act(b){sent.push(b);return {}}
async function view(){return BODY}
const all=(n,tag,out=[])=>{if(n&&typeof n==="object"){if(n.tag===tag)out.push(n);(n.kids||[]).forEach(k=>all(k,tag,out))}return out};
"""  # fmt: skip
    end = f"""const k={{kids:(await predicting()).flat(9)}};{more}
return JSON.stringify({{text:text(k),shown,nav,sent,drafts:[...DRAFT.keys()],
 fields:all(k,"input").map(x=>x.opts["aria-label"]),buttons:all(k,"button").map(text)}});"""
    told = _script(stubs + extra.replace("BODY", json.dumps(payload)) + code + end, folder)
    for wrong in ("undefined", "NaN", "[object", "null"):
        assert wrong not in told["text"] + " ".join(told["shown"]), wrong
    return told


def test_the_page_takes_a_chance_for_everything_open_and_shows_no_forecast_before(four, tmp_path):
    body = seen(desk(four))
    told = drawn(body, tmp_path)
    open_ = [r for r in rows(body) if not r["closed"]]
    assert len([x for x in told["fields"] if x.startswith("Your chance that")]) == len(open_) == 7
    assert told["buttons"].count("Just tell me") == len(open_)
    assert "The forecast of now" not in " ".join(told["shown"])
    assert "You say" not in told["text"] and "# What you said" not in told["text"]
    assert "No season gone by was opened beside this one." in told["text"]


def test_all_that_was_filled_in_is_sent_in_one_go(four, tmp_path):
    fill = """
DRAFT.set("of another day","45");
const set=(i,v)=>{const f=all(k,"input").filter(x=>i(x.opts["aria-label"]))[0];f.opts.on.input({target:{value:v}})};
set(x=>x.includes("beat <brinmouth>"),"70%");set(x=>x==="What you expect, in words","Corran wins the title");
set(x=>x.startsWith("How likely"),"20");
const keep=all(k,"button").filter(b=>text(b)==="Keep what I filled in")[0];await keep.opts.on.click({target:{}});
const one=all(k,"button").filter(b=>text(b)==="Just tell me")[1];await one.opts.on.click({target:{}});
"""
    app = desk(four)
    told = drawn(seen(app), tmp_path, fill)
    first, second = told["sent"]
    assert first == {"rows": [
        {"do": "call", "game": TONIGHT, "team": "alder-bay", "chance": 0.7},
        {"do": "call", "text": "Corran wins the title", "chance": 0.2, "why": None}]}  # fmt: skip
    assert second == {"do": "show", "game": OTHER, "team": "dunmere"}
    # What is not in sight is neither sent nor lost.
    assert told["drafts"] == ["of another day"]
    for step in told["sent"]:  # What the page sends is taken.
        app.act(step)
    assert off(app) == [None, None]


def test_the_page_tells_what_was_said_what_came_and_why_it_does_not_count(four, tmp_path):
    folder = tmp_path / "kept"
    app = desk(four, folder=folder)
    call(app, "Brinmouth beats Alder Bay", 0.35)
    app.answer("today", app.select({"draws": DRAWS}))
    call(app, "Dunmere beats Corran", 0.5)
    told = drawn(seen(app), tmp_path)
    assert "35.0% for <brinmouth>" in told["text"]
    assert "Not counted: a forecast of that day had been told before it" in told["text"]
    assert any("The forecast of now for <brinmouth>" in x for x in told["shown"])
    end = drawn(seen(desk(four, now=noons(four, 6)[0], folder=folder)), tmp_path)["text"]
    assert "Brinmouth beats Alder Bay" in end and "It did not" in end and "0.122" in end
    assert "When you said so much of a game" in end
    live = drawn(seen(desk(four, now=None)), tmp_path)["text"]
    assert "<corran> beat <alder-bay>" in live and "Q3" in live and "It has come about" in live


def test_the_page_goes_between_now_and_seasons_gone_by(four, soccer, tmp_path):
    past = dealer(four)
    app = Desk([soccer], past=past, now=noons(soccer, 12)[0])
    told = drawn(seen(app), tmp_path)
    assert "Choose a day to begin on" in told["buttons"]
    past.act({"do": "deal"})
    told = drawn(seen(app), tmp_path)
    assert "Go on with it" in told["buttons"] and "Choose a day to begin on" not in told["buttons"]
    heads = lambda p: _page(  # noqa: E731
        f"here.part='x';const P={json.dumps(p)};return JSON.stringify(tabs_(P).flat(9)"
        ".filter(x=>typeof x==='string'))", {}, tmp_path, more=[("function tabs_(", "const ofNow")])  # fmt: skip
    plain = {"desk": False, "gone": False, "travels": False, "watched": False}
    assert "Predict" not in heads(plain) and "Seasons gone by" not in heads(plain)
    both = heads(plain | {"desk": True, "gone": True})
    assert both[0] == "Predict" and both[-1] == "Seasons gone by" and "Travel" not in both
    assert "Seasons gone by" not in heads(plain | {"desk": True})
    there = heads(plain | {"desk": True, "travels": True})
    assert there[0] == "Travel" and there[-1] == "What is on now" and "Predict" not in there
    page = shell()
    (base,) = [x for x in page.splitlines() if x.startswith("const BASE=")]
    for path, want in {"/": "", "/past": "/past", "/past/": "/past", "/pastime": ""}.items():
        stub = f"const location={{pathname:{json.dumps(path)}}};"
        assert _script(stub + base + "\nreturn JSON.stringify(BASE);", tmp_path) == want
    assert '["predict","Predict"]' in page and 'location.href="/past/"' in page
    # Everything the page asks for goes to the side that it stands on.
    assert page.count("fetch(") == page.count("fetch(BASE+") + page.count("fetch(`${BASE}")
    assert "src:`${BASE}/page/" in page


def test_the_page_says_a_game_s_chance_is_over_the_strengths_where_seasons_draw_them(
    four, tmp_path
):
    """Then no two seasons play it with the same chance, and it is not said that they do."""
    for place, says in ((doubting([four])[0], "over all the strengths a season may draw"),
                        (four, "the chance the game is played with in every season")):  # fmt: skip
        app = desk(place)
        call(app, "Brinmouth beats Alder Bay", 0.35)
        told = " ".join(drawn(seen(app), tmp_path)["shown"])
        assert says in told and "The forecast of now for <brinmouth>" in told
        assert ("in every" in told) is (place is four)
