"""One selection for every page: the same answers as the engine, from what was known by then."""

import http.client
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")

from statseye import Ledger
from statseye.core import canonical, instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.grammar import current
from statseye.engine.season import application as module
from statseye.engine.season import server as web
from statseye.engine.season import views
from statseye.engine.season.__main__ import main
from statseye.engine.season.application import Application, Kept, Making, Place
from statseye.engine.season.ask import World as Asked
from statseye.engine.season.ask import ask
from statseye.engine.season.explore import explain
from statseye.engine.season.places import exhibit, invented, league, learned
from statseye.engine.season.server import Server, page, respond
from statseye.engine.season.timeline import Limits, Projector, Records, Source
from statseye.engine.season.views import VIEWS
from statseye.engine.season.workspace import CLEAR
from statseye.engine.units import units

DRAWS = 400
NIGHT = "2026-11-18T00:35:00Z"
"""Two semifinals are on."""
EARLY = "2026-11-03T18:00:00Z"
GAME = "1-4-game-2"


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    return league(tmp_path_factory.mktemp("four") / "four.sqlite")


def test_closing_a_place_releases_its_ledger_and_cached_readings(place):
    opened = []

    def open_records():
        opened.append(place.open())
        return opened[-1]

    local = replace(place, open=open_records)
    local.close()
    assert not opened
    first = local.read(local.start)
    local.close()
    local.close()
    assert len(opened) == 1
    with pytest.raises(sqlite3.ProgrammingError):
        opened[0].watermarks()

    try:
        assert local.read(local.start) is not first
        assert len(opened) == 2
    finally:
        local.close()


@pytest.fixture(scope="module")
def app(place):
    return Application([place])


def at(app, cutoff=NIGHT, **more):
    return app.select({"cutoff": cutoff, "draws": DRAWS, **more})


def title(app, s, view, team="corran"):
    """A team's chance of the title as a view tells it."""
    told = app.answer(view, s, **({} if view in ("today", "explore", "season") else
                                  {"team": team}))["data"]  # fmt: skip
    if view == "today":
        return next(r["now"] for r in told["moved"]["rows"]
                    if (r["team"], r["what"]) == (team, "champion"))  # fmt: skip
    if view == "explore":
        return next(r["chances"]["champion"] for r in told["table"] if r["team"] == team)
    if view == "team":
        return next(c["chance"] for c in told["chances"] if c["what"] == "champion")
    if view == "tournament":
        return told["reach"][team]["champion"]
    if view == "season":
        return told["days"][-1]["chances"][team]["champion"]
    return told["now"]["chance"]


# The same answer everywhere.


@pytest.mark.parametrize("cutoff", [NIGHT, EARLY])
def test_every_view_has_the_chance_the_engine_has(app, place, cutoff):
    """Asked of a projector of its own, of every view, in words and on the single pages."""
    s = at(app, cutoff)
    projector = Projector(place.open(), learned, draws=DRAWS, seed=42)
    made = projector.at(s.cutoff)
    future = projector.future(made)
    events = views._asked(future, "corran")
    right = views._share(future, events["champion"])[0]
    shown = {v: title(app, s, v) for v in
             ("today", "explore", "team", "trace", "simulate", "tournament", "season")}  # fmt: skip
    assert shown == dict.fromkeys(shown, right)
    told = app.answer("ask", s, question="chance of champion(corran)")
    assert told["data"]["answers"][0]["text"] == str(
        ask(Asked(future=future), "chance of champion(corran)")
    )
    assert told["simulation"] == future.id == app.answer("today", s)["simulation"]
    body = data(page(app, s, "season", "corran"))
    assert (body["id"], body["focus"]) == (explain(future, title=place.title, note=place.note,
                                                   focus="corran")["id"], "corran")  # fmt: skip


def data(html):
    return json.loads(re.search(r'id="data">(.*?)</script>', html, re.S).group(1))


def test_the_parts_of_a_chance_add_up_to_it(app):
    for cutoff in (NIGHT, EARLY, "2026-11-11T23:50:00Z"):
        for team in ("alder-bay", "brinmouth", "corran", "dunmere"):
            told = app.answer("trace", at(app, cutoff), team=team)["data"]
            total = told["opening"]["chance"] + sum(x["change"] for x in told["steps"])
            assert abs(total - told["now"]["chance"]) < 1e-9 and abs(told["left"]) < 1e-9
            assert told["start"] and told["back"] is None
    live = {x["fixture"] for x in app.answer("trace", at(app), team="corran")["data"]["steps"]
            if x["kind"] == "live"}  # fmt: skip
    assert live and live <= {GAME, "2-3-game-2"}


def test_what_moved_today_is_set_against_the_days_beginning(app):
    s = at(app)
    moved = app.answer("today", s)["data"]["moved"]
    assert moved["since"] == "2026-11-17T05:00:00.000000Z"  # Midnight in New York.
    began = at(app, moved["since"])
    for row in moved["rows"]:
        assert abs(row["now"] - row["was"] - row["change"]) < 1e-12
        assert abs(sum(x["change"] for x in row["by"]) - row["change"]) < 1e-9
        if row["what"] == "champion":
            assert row["was"] == title(app, began, "simulate", row["team"])


def test_days_with_no_projection_are_passed_over_and_said(place):
    """Here nobody says anything of the chances until some games were played."""

    def later(season):
        if len(season.settled) < 6:
            raise Unsupported("too few games to learn from")
        return learned(season)

    shy = Application([replace(place, provider=later)])
    s = at(shy, EARLY)
    told = shy.answer("trace", s, team="corran")["data"]
    without = [chance is None for _, chance in told["line"]]
    n = without.index(False)
    assert n > 2 and all(without[:n]) and not any(without[n:])
    assert told["opening"]["at"] == told["line"][n][0]
    assert told["steps"] and min(x["from"] for x in told["steps"]) >= told["opening"]["at"]
    total = told["opening"]["chance"] + sum(x["change"] for x in told["steps"])
    assert abs(total - told["now"]["chance"]) < 1e-9
    assert told == shy.answer("trace", s, team="corran")["data"]
    days = shy.answer("season", s)["data"]["days"]
    assert ["refused" in d for d in days] == without
    # What came before there was a projection has nothing to be set against.
    first = min(shy.world(s).season.settled, key=lambda f: f.starts)
    stake = shy.answer("game", s, id=first.id, team="corran")["data"]["stake"]
    assert stake["worth"] is None and stake["why"]


def test_a_chance_can_be_followed_back_some_days_only(app):
    whole = app.answer("trace", at(app), team="corran")["data"]
    some = app.answer("trace", at(app), team="corran", back=5)["data"]
    assert (some["back"], some["start"], len(some["line"])) == (5, False, 7)
    short = Application([replace(app.places["basketball", "four"], back=5)])
    assert short.answer("trace", at(short), team="corran")["data"] == some
    all_ = short.answer("trace", at(short), team="corran", back=0)["data"]
    assert all_["start"] and all_["line"] == whole["line"]
    assert some["steps"] == [x for x in whole["steps"] if x["from"] >= some["opening"]["at"]]
    total = some["opening"]["chance"] + sum(x["change"] for x in some["steps"])
    assert abs(total - whole["now"]["chance"]) < 1e-9
    assert some["opening"]["at"] == some["line"][0][0]
    assert dict(map(tuple, whole["line"]))[some["opening"]["at"]] == some["opening"]["chance"]
    assert app.answer("trace", at(app), team="corran", back=0)["data"] == whole


def test_what_a_game_was_worth_needs_its_own_day_and_no_other(place, monkeypatch):
    fresh, days = Application([place]), []
    real = module.causes
    monkeypatch.setattr(module, "causes", lambda a, b, *rest: days.append(b.season.cutoff) or
                        real(a, b, *rest))  # fmt: skip
    s = at(fresh)
    settled = [f for f in fresh.world(s).season.fixtures if f.status == "settled"]
    stake = fresh.answer("game", s, id=settled[11].id, team="corran")["data"]["stake"]
    assert len(days) == 1
    ((chances, _),) = fresh._days.values()
    assert len(chances) == 2  # That day, and the one before it.
    steps = fresh.answer("trace", s, team="corran")["data"]["steps"]
    step = next(x for x in steps if (x["fixture"], x["kind"]) == (settled[11].id, "results"))
    winner = settled[11].result.winner
    assert abs(stake["worth"] - (step["table"] - step["other"]) * winner) < 1e-12
    assert stake["error"] == step["apart"]


def test_a_settled_games_worth_is_the_home_sides_whoever_won(app):
    """Winning less losing. The home side is never worse off for having won, nor is it all clear."""
    s, won, clear = at(app), Counter(), set()
    for f in app.world(s).season.fixtures:
        if f.status != "settled":
            continue
        told = app.answer("game", s, id=f.id, team=f.home)["data"]["stake"]
        if told["worth"] is None:
            continue
        if told["error"] is not None:
            assert told["clear"] is (
                told["worth"] != 0 and abs(told["worth"]) > CLEAR * told["error"]
            )
            clear.add(told["clear"])
        if abs(told["worth"]) > 0.05:
            assert told["worth"] > 0, f.id
            won[f.result.winner] += 1
    assert clear == {True, False} and won[1] and won[-1]


@pytest.mark.parametrize("since", ["2026-11-17T17:00:00Z", "2026-11-18T00:05:00Z"])
def test_what_a_live_game_did_is_set_against_where_it_stood_before(app, since):
    """Not under way yet, then also with both games already on."""
    one, two = (app.world(at(app, t)).before for t in (since, NIGHT))
    provider, season = two.plan.provider, two.season
    steps = [x for x in module.causes(one, two, provider) if x["kind"] == "live"]
    assert [x["fixture"] for x in steps] == [GAME, "2-3-game-2"]
    laws = {id: one.plan.live.get(id) or provider.law(module._matchup(season, season.fixture(id)))
            for id in two.plan.live}  # fmt: skip
    assert len(one.plan.live) == (2 if since.startswith("2026-11-18") else 0)
    for x in steps:
        was = {}
        for at_last in (False, True):
            if at_last:
                laws = {**laws, x["fixture"]: two.plan.live[x["fixture"]]}
            # Played from nothing, and not brought up to date.
            made = season.simulate(DRAWS, seed=42, provider=provider, live=laws, play=two.plan.play)
            was[at_last] = {t: views._share(made, views._asked(made, t)["champion"])[0]
                            for t in season.competition.ids}  # fmt: skip
        held = x["by"]["champion"]
        for t in season.competition.ids:
            assert abs(was[True][t] - was[False][t] - held.get(t, [0.0])[0]) < 1e-12


# Only what was known.


def test_actions_from_outside_the_records_are_cut_off_too(place):
    """A stored season has its plays in another file, with a time on each or with none."""
    reading = place.read(instant(NIGHT))
    whole = place.read(instant("2026-11-24T12:00:00Z")).versions(GAME)[0]
    dark = SimpleNamespace(versions=lambda id: ((), None), season=reading.season)
    plays = SimpleNamespace(actions=(replace(whole[0], available_at=None), *whole[1:]))
    outside = replace(place, actions=lambda id: plays)
    found = outside.versions(dark, GAME)
    assert found == tuple(a for a in whole[1:] if a.available_at <= reading.season.cutoff)
    assert 0 < len(found) < len(whole) - 1


def test_a_season_read_by_other_watermarks_is_another_season(place, tmp_path):
    """The same cutoff, before and after the rest of the records came in."""
    cutoff, path = instant(NIGHT), tmp_path / "more.sqlite"
    mine = until(place, instant("2026-11-15T12:00:00Z"), path)
    (source,) = place.open().sources
    facts = [x for x in source.ledger.view(source.scope).changes(cutoff)
             if x.available_at > instant("2026-11-15T12:00:00Z")]  # fmt: skip
    (before, who) = mine.records.watermarks()
    less = mine.read(cutoff)
    with Ledger(path) as ledger:
        ledger.append(facts, provenance={})
    assert GAME in {f.id for f in mine.read(cutoff).season.fixtures}
    again = mine.read(cutoff, (before, who))
    assert canonical(again.watermarks) == canonical(less.watermarks)
    assert GAME not in {f.id for x in (less, again) for f in x.season.fixtures}


def test_two_games_share_a_law_only_if_their_numbers_are_the_same(place):
    """The teams are the same on both days, and what is thought of them is not."""
    found = []
    for cutoff in (EARLY, NIGHT):
        season = place.read(instant(cutoff)).season
        matchup = module._matchup(season, season.fixture("game-12-1"))
        mine = learned(season)
        assert mine.law(matchup).wins() == mine.policy(matchup).law().wins()
        found.append(mine.law(matchup).wins())
    assert found[0] != found[1]


def until(place, cutoff, path):
    """The same competition with nothing on record that came after a cutoff."""
    records = place.open()
    (source,) = records.sources
    with Ledger(path) as ledger:
        ledger.append(list(source.ledger.view(source.scope).changes(cutoff)), provenance={})

    def opens():
        mine = place.open()
        (had,) = mine.sources
        return Records(mine.competition, [replace_ledger(had, Ledger(path))])

    return replace(place, open=opens)


def _count(place):
    (source,) = place.records.sources
    return source.ledger._db.execute("SELECT count(*) FROM facts").fetchone()[0]


def replace_ledger(source, ledger):
    return Source(ledger, source.scope, source.source, stage=source.stage, rules=source.rules,
                  mode=source.mode)  # fmt: skip


def bare(told):
    """An answer without what names the records themselves, which hold less here."""
    if isinstance(told, dict):
        return {k: bare(v) for k, v in told.items()
                if k not in ("watermarks", "simulation", "before", "season")}  # fmt: skip
    return [bare(x) for x in told] if isinstance(told, list) else told


@pytest.mark.parametrize("cutoff", [NIGHT, "2026-11-11T23:50:00Z"])
def test_nothing_that_came_later_is_in_any_view(app, place, tmp_path, cutoff):
    s = at(app, cutoff)
    less = Application([until(place, s.cutoff, tmp_path / "less.sqlite")])
    assert less.select(s.to_dict()) == s
    # It does hold less, so the rest of this says something.
    held = [_count(p) for p in (place, less.place(s))]
    assert 0 < held[1] < held[0]
    live = next(iter(app.world(s).before.plan.live))
    asked = [(v, {}) for v in ("shell", "today", "explore", "team", "trace", "simulate", "tournament",
                               "night", "season")]  # fmt: skip
    asked += [("game", {"id": live}), ("possession", {"id": live, "n": 20}),
              ("game", {"id": "game-05-2"}), ("possession", {"id": "game-05-2", "n": 20}),
              ("player", {"who": "corran-3"}),
              ("ask", {"question": "chance of champion(team) for each team"})]  # fmt: skip
    for view, more in asked:
        one, two = (bare(x.answer(view, s, **more)["data"]) for x in (app, less))
        if view == "ask":
            one, two = ([a["text"] for a in x["answers"]] for x in (one, two))
        assert canonical(one) == canonical(two), view


def test_who_was_on_the_floor_is_not_told_of_a_game_that_is_still_on(app):
    during = app.answer("possession", at(app), id=GAME, n=20)["data"]["players"]
    assert during["floor"] is None and "once the game is over" in during["why"]
    after = app.answer("possession", at(app, "2026-11-18T12:00:00Z"), id=GAME, n=20)["data"]
    assert {len(v) for v in after["players"]["floor"].values()} == {5}


# Selecting.


def test_a_selection_is_whole_and_stays_what_it_is(app):
    s = at(app)
    assert app.select(s.to_dict()) == s and app.select(s.to_dict()).id == s.id
    assert app.select(json.loads(json.dumps(s.to_dict()))) == s
    # A day alone is the day when it was over, by the competition's own clock.
    day = app.select({"date": "2026-11-11"})
    assert (day.to_dict()["cutoff"], str(day.date)) == ("2026-11-12T05:00:00.000000Z", "2026-11-11")
    # Midnight ends a day. It does not begin the next.
    assert str(app.select({"cutoff": "2026-11-12T05:00:00Z"}).date) == "2026-11-11"
    # Looking at another day changes nothing that is worked out.
    other = app.select({**s.to_dict(), "date": "2026-11-01"})
    assert app.answer("simulate", other)["simulation"] == app.answer("simulate", s)["simulation"]


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ({"sports": "x"}, "has no sports"),
        ({"sport": "curling"}, "no competition of curling"),
        ({"draws": 0}, "from 1 to"),
        ({"draws": 10**9}, "from 1 to"),
        ({"draws": True}, "from 1 to"),
        ({"seed": -1}, "0 or more"),
        ({"cutoff": "2030-01-01T00:00:00Z"}, "is on record from"),
        ({"cutoff": "2020-01-01T00:00:00Z"}, "is on record from"),
        ({"turned": {"game": GAME, "possession": 3, "way": "home touchdown"}}, "could not have"),
        ({"turned": {"game": GAME, "possession": 9999, "way": "home two"}}, "111 possessions"),
        ({"turned": {"game": "nope", "possession": 1, "way": "home two"}}, "nope"),
    ],
)
def test_a_selection_that_cannot_be_is_refused(app, body, why):
    with pytest.raises((Unsupported, ValueError, KeyError), match=why):
        app.select(body)


# Another possession.


def test_a_possession_put_in_as_it_went_changes_nothing(app, place):
    """To the last bit, wherever what came of it is one of the ways there are."""
    s, same = at(app), 0
    actions = current(place.versions(place.read(s.cutoff), GAME))
    ways = {("score", 2): "two", ("score", 3): "three", ("turnover", 0): "turnover"}
    for unit in units(place.rules, actions).level("possession")[10:60:4]:
        told = app.answer("possession", s, id=GAME, n=unit.number)["data"]
        kind = (told["items"][-1]["kind"], told["items"][-1]["points"])
        assert abs(sum(w["chance"] for w in told["ways"]) - 1) < 1e-9
        if kind not in ways:
            continue
        way = f"{unit.side} {ways[kind]}"
        here = app.select({**s.to_dict(), "turned": {"game": GAME, "possession": unit.number,
                                                     "way": way}})  # fmt: skip
        assert app.select(here.to_dict()) == here and here.cutoff <= s.cutoff
        assert here.to_dict()["cutoff"] == told["at"]
        row = next(w for w in told["ways"] if w["way"] == way)
        world = app.world(here)
        after = app.answer("simulate", here, team=told["team"])["data"]["now"]
        assert (after["chance"], after["was"]) == (row["after"], told["chance"])
        assert world.changed and after["change"] == row["change"]
        same += abs(row["wins"] - told["wins"]["after"]) < 0.02
    assert same >= 6


def test_a_possession_begins_where_the_one_before_it_ended(app):
    s, scored = at(app), 0
    rows = app.answer("game", s, id=GAME)["data"]["possessions"]
    for n in range(20, 60, 3):
        one, two = (app.answer("possession", s, id=GAME, n=k)["data"] for k in (n, n + 1))
        assert [one["ended"][k] for k in ("home", "away")] == [
            two["stood"][k] for k in ("home", "away")
        ]
        points = sum(a["points"] or 0 for a in one["items"])
        assert sum(one["ended"][k] - one["stood"][k] for k in ("home", "away")) == points
        scored += points > 0
    assert scored > 3 and len(rows) > 60


def test_a_possession_does_not_know_of_a_later_correction(app, place):
    """A score before it was changed a quarter of an hour on. It is turned as it stood then."""
    versions = place.versions(place.read(instant(NIGHT)), "game-10-1")
    first, second = (a for a in versions if a.name == "a81")
    assert first.available_at < second.available_at and first.points != second.points
    units_ = units(place.rules, current(versions)).level("possession")
    n = next(u.number for u in units_ if u.first > 81 + 10)
    late = app.answer("possession", at(app), id="game-10-1", n=n)["data"]
    assert late["at"] < stamp(second.available_at)
    then = app.answer("possession", at(app, late["at"]), id="game-10-1", n=n)["data"]
    assert (late["ways"], late["stood"], late["wins"]) == (
        then["ways"], then["stood"], then["wins"]
    )  # fmt: skip


def test_a_possession_is_of_the_moment_it_was_over(app, place):
    """When the last of it was first told, and not when it was told another way or asked about."""
    again = 0
    for cutoff, id in ((NIGHT, GAME), (NIGHT, "game-10-1")):  # A score of the second was changed.
        reading = place.read(at(app, cutoff).cutoff)
        told = {}
        for a in place.versions(reading, id):
            told[a.name] = min(a.available_at, told.get(a.name, a.available_at))
        actions = current(place.versions(reading, id))
        twice = {a.sequence for a in actions if a.available_at != told[a.name]}
        for n, unit in enumerate(units(place.rules, actions).level("possession")):
            held = [a for a in actions if unit.first <= a.sequence <= unit.last]
            changed = any(a.sequence in twice for a in held)
            again += changed
            if n % 20 and not changed:
                continue
            over = app.answer("possession", at(app, cutoff), id=id, n=unit.number)["data"]["at"]
            assert over == stamp(max(told[a.name] for a in held))
    assert again


def test_a_game_says_how_long_nothing_was_heard_of_it(app, place):
    s = at(app)
    for row in app.answer("today", s)["data"]["games"]:
        if row["live"]:
            heard = max(a.available_at for a in place.versions(place.read(s.cutoff), row["id"]))
            assert row["silent"] == (s.cutoff - heard).total_seconds() > 0
            break
    else:
        raise AssertionError("no game was under way")


def test_another_end_of_a_possession_moves_the_season_the_right_way(app):
    """Three points for a side are worth no less to it than losing the ball."""
    told = app.answer("possession", at(app), id=GAME, n=80, team="corran")["data"]
    wins = {w["way"]: w["wins"] for w in told["ways"]}
    assert wins["away three"] < wins["away two"] < wins["away miss"] < wins["away turnover"]
    after = {w["way"]: w["after"] for w in told["ways"]}
    assert after["away three"] <= after["away turnover"]


def test_every_selection_with_a_possession_is_itself_again(app, place):
    """Also in a game that was corrected later, where what came before was told otherwise."""
    s = at(app, "2026-11-15T12:00:00Z")
    reading, checked = place.read(s.cutoff), 0
    for f in [f for f in reading.season.fixtures if f.status == "settled"][::4]:
        actions = current(place.versions(reading, f.id))
        for unit in units(place.rules, actions).level("possession")[5::40]:
            try:
                way = app.answer("possession", s, id=f.id, n=unit.number)["data"]["ways"]
            except Unsupported as why:
                assert "nothing was done" in str(why)
                continue
            if not way:
                continue
            here = app.select({**s.to_dict(), "turned": {"game": f.id, "possession": unit.number,
                                                         "way": way[0]["way"]}})  # fmt: skip
            assert app.select(here.to_dict()) == here
            checked += 1
    assert checked > 8


# What is put in.


def test_a_result_put_in_is_the_engines_scenario(app, place):
    s = at(app, scenario={"force": {GAME: {"winner": "alder-bay"}}})
    world = app.world(s)
    right = world.before.scenario(force={GAME: "alder-bay"})
    for t in ("alder-bay", "corran"):
        event = views._asked(right, t)["champion"]
        assert title(app, s, "simulate", t) == views._share(right, event)[0]
    told = app.answer("simulate", s, team="corran")["data"]["now"]
    assert told["was"] == title(app, at(app), "simulate") and told["change"] < 0
    # What happened is shown as it happened.
    assert title(app, s, "today") == title(app, at(app), "today")
    said = app.answer("ask", s, question="chance of champion(corran)")["data"]["answers"]
    assert [a["of"] for a in said] == ["as it was", "with what was put in"]


def test_a_result_and_a_possession_can_both_be_put_in(app):
    turned = {"game": GAME, "possession": 80, "way": "away three"}
    force = {"force": {"2-3-game-2": {"winner": "dunmere"}}}
    one = app.world(at(app, turned=turned))
    both = app.world(at(app, turned=turned, scenario=force))
    assert both.future.plan.live[GAME].wins() == one.future.plan.live[GAME].wins()
    assert both.future.plan.live[GAME].wins() != both.before.plan.live[GAME].wins()
    right = one.future.scenario(force={"2-3-game-2": "dunmere"})
    for t in ("alder-bay", "corran", "dunmere"):
        event = views._asked(right, t)["champion"]
        assert title(app, both.selection, "simulate", t) == views._share(right, event)[0]


def test_a_question_is_answered_of_what_was_put_in(app):
    s = at(app, scenario={"force": {GAME: {"winner": "alder-bay"}}})
    said = app.answer("ask", s, question="chance of champion(corran)")["data"]["answers"]
    world = app.world(s)
    assert [a["text"] for a in said] == [
        str(ask(Asked(future=f), "chance of champion(corran)")) for f in (world.before, world.after)
    ]
    assert said[0]["text"] != said[1]["text"]


def test_a_question_of_past_games_has_only_those_that_are_over(place, monkeypatch):
    from statseye.engine import analytics

    real, given = analytics.history, []
    monkeypatch.setattr(analytics, "history", lambda rules, games: given.append(games) or
                        real(rules, games))  # fmt: skip
    fresh = Application([place])
    s = at(fresh)
    fresh.answer("ask", s, question="chance of champion(corran)")
    settled = [f for f in fresh.world(s).season.fixtures if f.status == "settled"]
    assert [len(x) for x in given] == [len(settled)]


def test_what_cannot_be_put_in_is_said_and_the_rest_is_shown(app):
    told = app.answer("today", at(app, scenario={"force": {"nope": {"winner": "corran"}}}))
    assert told["clash"] and told["data"]["games"]
    with pytest.raises(Unsupported, match="does not hold here"):
        app.answer("simulate", at(app, scenario={"force": {"nope": {"winner": "corran"}}}))


def test_what_a_game_is_worth_is_marked_when_it_cannot_be_told_from_nothing(app):
    stakes = [g["stake"] for g in app.answer("simulate", at(app), team="corran")["data"]["next"]]
    for x in stakes:
        assert x["clear"] is (x["worth"] != 0 and abs(x["worth"]) > CLEAR * x["error"])
        assert abs(x["won"] - x["lost"] - x["worth"]) < 1e-12


# Kept by name.


def test_questions_and_scenarios_are_kept_and_set_side_by_side(place, tmp_path):
    one = Application([place], folder=tmp_path)
    s = at(one, scenario={"force": {GAME: {"winner": "alder-bay"}}}).to_dict()
    web.keep(one, {"kind": "scenarios", "name": "Alder Bay go up", "selection": s})
    web.keep(one, {"kind": "questions", "name": "the title", "selection": s,
                   "text": "chance of champion(corran)"})  # fmt: skip
    again = Application([place], folder=tmp_path)
    assert again.kept.body == one.kept.body
    (row,) = again.answer("scenarios", at(again))["data"]["rows"]
    assert row["told"]["corran"]["chance"] == title(again, again.select(s), "simulate")
    (held,) = again.answer("ask", at(again))["data"]["kept"]
    assert held["simulation"] == again.world(again.select(held["selection"])).after.id
    with pytest.raises(ValueError, match="something else already"):
        web.keep(one, {"kind": "questions", "name": "the title", "selection": s,
                       "text": "chance of champion(dunmere)"})  # fmt: skip
    web.keep(again, {"kind": "scenarios", "name": "Alder Bay go up", "forget": True})
    assert not Kept(tmp_path).body["scenarios"] and Kept(tmp_path).body["questions"]


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ([], "say what"),
        ({"kind": "studies", "name": "x"}, "say what"),
        ({"kind": "questions", "name": " "}, "from 1 to 80"),
        ({"kind": "questions", "name": "x" * 81}, "from 1 to 80"),
        ({"kind": "questions", "name": "x", "text": "chance of nonsense(corran)"}, "nonsense"),
        ({"kind": "questions", "name": "x"}, "in words"),
        ({"kind": "scenarios", "name": "x"}, "nothing is put in"),
        ({"kind": "scenarios", "name": "x", "selection": {
            "scenario": {"force": {"nope": {"winner": "corran"}}}}}, "does not hold"),
        ({"kind": "questions", "name": "x", "forget": True}, "nothing is kept"),
    ],
)  # fmt: skip
def test_only_what_holds_is_kept(app, body, why):
    with pytest.raises((Unsupported, ValueError, KeyError), match=why):
        web.keep(app, body)
    assert app.kept.body["questions"] == app.kept.body["scenarios"] == {}


# Working it out.


def test_many_who_ask_at_once_get_one_answer_worked_out_once(place, monkeypatch):
    made, real = [], Projector.at

    def counted(self, cutoff, *a, **k):
        made.append(cutoff)
        return real(self, cutoff, *a, **k)

    monkeypatch.setattr(Projector, "at", counted)
    fresh = Application([place])
    s = at(fresh)
    with ThreadPoolExecutor(8) as pool:
        told = list(pool.map(lambda _: canonical(fresh.answer("simulate", s)), range(16)))
    assert len(set(told)) == 1 and len(made) == 1


def test_what_takes_long_says_how_far_it_is_and_fails_again_when_asked_again(place):
    slow, going = Application([place], patience=0.01), threading.Event()

    def work(tell):
        tell("half")
        going.wait(5)
        if tries.append(1) or len(tries) == 1:
            raise ValueError("it went wrong")
        return "done"

    tries = []
    with pytest.raises(Making):
        slow._job(("x",), work)
    for _ in range(200):
        try:
            slow._job(("x",), work)
        except Making as why:
            if why.done == "half":
                break
    else:
        pytest.fail("it never said how far it was")
    going.set()
    slow.patience = 5
    with pytest.raises(ValueError, match="went wrong"):
        slow._job(("x",), work)
    assert slow._job(("x",), work) == slow._job(("x",), work) == "done" and len(tries) == 2


def test_work_that_failed_is_gone_before_anybody_hears_of_it(place, monkeypatch):
    """Else who asks again at once has the old failure for an answer."""
    app, there = Application([place], patience=5), []

    class Heard(module.Future):
        def set_exception(self, why):
            there.append(("x",) in app._jobs)
            super().set_exception(why)

    monkeypatch.setattr(module, "Future", Heard)

    def work(tell):
        raise ValueError("it went wrong")

    with pytest.raises(ValueError, match="went wrong"):
        app._job(("x",), work)
    assert there == [False]


def test_work_that_ran_out_of_time_itself_is_not_still_being_made(place):
    def work(tell):
        raise TimeoutError("the source did not answer")

    with pytest.raises(TimeoutError, match="did not answer"):
        Application([place], patience=5)._job(("y",), work)


def test_no_more_is_kept_than_there_is_room_for(place, monkeypatch):
    monkeypatch.setattr(module, "JOBS", 3)
    monkeypatch.setattr(module, "HELD", 5)
    fresh = Application([place])
    for n in range(12):
        assert fresh._job(("job", n), lambda tell, n=n: n) == n
        assert fresh._once(("once", n), lambda n=n: n) == n
    assert len(fresh._jobs) <= 3 and len(fresh._held) <= 6
    assert ("job", 11) in fresh._jobs and ("once", 11) in fresh._held
    # What a game was worth is let go before a page, however late it was asked for.
    fresh = Application([place])
    for key in (("page", 1), ("page", 2), ("when", 1), ("page", 3)):
        fresh._job(key, lambda tell: 0)
    assert set(fresh._jobs) == {("page", 1), ("page", 2), ("page", 3)}


def test_a_later_rounds_game_is_played_from_its_start_to_its_first_action(place):
    """Its start has passed and nothing was heard of it yet, as for some minutes of every game."""
    s = Application([place]).select({"cutoff": "2026-11-17T23:32:00Z"})
    records = place.open()
    season = records.read(s.cutoff).season
    late = season.fixture("2-3-game-2")
    assert late.status == "unresolved" and late.stage != "regular"
    projector = Projector(records, learned, draws=DRAWS, seed=42)
    p = projector.at(s.cutoff)
    assert not p.refused and ("late", late.id) in {(f.kind, f.fixture) for f in p.flags}
    as_ever = tuple(replace(f, status="upcoming", notes=()) if f is late else f
                    for f in season.fixtures)  # fmt: skip
    future = projector.future(p)
    right = replace(season, fixtures=as_ever).simulate(
        DRAWS, seed=42, provider=future.plan.provider, live=future.plan.live
    )
    for t in season.competition.ids:
        for what, event in views._asked(future, t).items():
            assert views._share(future, event)[0] == views._share(right, event)[0], what
    with pytest.raises(Unsupported, match="unresolved"):
        season.simulate(DRAWS, seed=42, provider=future.plan.provider, live=future.plan.live)
    # Not for ever.
    short = Projector(records, learned, draws=DRAWS, limits=Limits(late=60))
    assert late.id in short.at(s.cutoff).refused


# Every sport.


@pytest.fixture(scope="module")
def others(tmp_path_factory):
    return Application(invented(tmp_path_factory.mktemp("rest"), ("soccer", "tennis", "football")))


def test_every_sport_answers_or_says_why_not(others):
    refuses = {
        "soccer": {"tournament": "no knockout rounds", "player": "not on record",
                   "possession": "not taken by possessions", "night": "no game was to be played"},
        "tennis": {"player": "not on record", "possession": "not taken by possessions"},
        "football": dict.fromkeys(
            ("today", "team", "trace", "simulate", "outcome", "stake", "tournament", "scenarios", "night",
             "season", "ask", "player", "possession", "forecast", "final", "together", "takes", "edition", "insight",
             "predictions", "follow", "believe", "between", "studio"),
            "no football competition"),
    }  # fmt: skip
    more_ = {"soccer": "beats(brinmouth, next)", "tennis": "reaches(player-09, quarterfinals)"}
    for sport, why in refuses.items():
        s = others.select({"sport": sport, "draws": 200})
        games = others.answer("shell", s)["data"]["games"]
        place = others.place(s)
        reading = None if s.cutoff is None else place.read(s.cutoff)
        played = next(id for id, g in games.items() if g["status"] == "settled"
                      and (reading is None or place.versions(reading, id)))  # fmt: skip
        for view in VIEWS:
            more = {"game": {"id": played}, "possession": {"id": played, "n": 1},
                    "outcome": {"id": played}, "stake": {"id": played}, "player": {"who": "x"}}.get(view, {})  # fmt: skip
            if view == "trace" and sport != "football":
                more = {"back": 2}
            if view == "takes":
                more = {"question": "champion(team)", "level": "0.99"}
                if sport != "football":
                    first = place.records.competition.teams[0].id
                    more["question"] = f"champion({first})"
            if view == "follow":
                more = {"given": "not champion(team)"}
                if sport != "football":
                    more = {"given": f"not champion({place.records.competition.teams[0].id})"}
            if view in ("believe", "between"):
                more = {"thing": "champion(team)", "chance": "50%"}
                if view == "between":
                    more = {
                        "thing": "champion(team)",
                        "one": '{"chance": "50%"}',
                        "two": '{"chance": "40%"}',
                    }
                if sport != "football":  # It takes a hundred seasons with it and a hundred without.
                    more["thing"] = more_[sport]
                    many = others.select({"sport": sport, "draws": 1000})
                    assert others.answer(view, many, **more)["data"][
                        "tests" if view == "between" else "rungs"
                    ]
                    with pytest.raises(Unsupported, match="too few to say what they are like"):
                        others.answer(view, s, **more)
                    continue
            if view == "season" and sport == "soccer":
                continue  # Two hundred days of it. The way there is the trace's.
            if view in ("travel", "reveal", "record", "blind", "foretell", "weekon", "weektold",
                        "develop"):  # fmt: skip
                # See test_engine_season_travel and test_engine_season_blind.
                with pytest.raises(
                    Unsupported, match="no season is being travelled here|no football"
                ):
                    others.answer(view, s)
                continue
            if view == "predict":  # See test_engine_season_predict.
                with pytest.raises(Unsupported, match="are kept by the command predict"):
                    others.answer(view, s)
                continue
            if view == "otherwise":  # See test_engine_season_otherwise.
                with pytest.raises(Unsupported, match="no result is changed yet"):
                    others.answer(view, s)
                continue
            if view == "history":  # Kept nowhere here: see test_engine_season_history.
                with pytest.raises(Unsupported, match="no folder of editions was given"):
                    others.answer(view, s, team="x")
                continue
            if view in why:
                with pytest.raises(Unsupported, match=why[view]):
                    others.answer(view, s, **more)
            else:
                assert others.answer(view, s, **more)["data"]


def test_a_season_in_a_ledger_is_the_season_it_was_made_from(tmp_path):
    from statseye.engine.season import explorer

    made = explorer.invented(["soccer"])["soccer"]
    shown = Application([exhibit(tmp_path / "soccer.sqlite", "soccer")])
    s = shown.select({"draws": 300})
    right = made.season.simulate(300, seed=42, provider=made.provider)
    for t in made.season.competition.ids:
        event = views._asked(right, t)["champion"]
        assert title(shown, s, "simulate", t) == views._share(right, event)[0]


# The single pages, and the server.


def test_the_single_pages_are_of_the_same_selection(app):
    s = at(app)
    made = {n: page(app, s, n, "corran") for n in ("season", "night", "chronicle", "people")}
    assert all("<!doctype html>" in h for h in made.values())
    assert not any(re.search(r"(src|href)=[\"']?https?:", h) for h in made.values())
    assert {data(made[n])["focus"] for n in ("season", "chronicle")} == {"corran"}
    # The night goes on for hours after the time that is selected. Its page does not.
    assert max(re.findall(r"2026-11-1\dT[\d:.]+Z", made["night"])) <= stamp(s.cutoff)
    with pytest.raises(Unsupported, match="no service"):
        page(app, s, "service")
    with pytest.raises(KeyError, match="no page called"):
        page(app, s, "nope")


@pytest.fixture(scope="module")
def served(place, tmp_path_factory):
    folder = tmp_path_factory.mktemp("kept")
    with Server(Application([place], folder=folder, patience=0.5), 0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield server
        server.shutdown()


def ask_server(server, path, body=None, **headers):
    port = server.server_address[1]
    link = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    link.request("GET" if body is None else "POST", path, body,
                 {"Host": f"127.0.0.1:{port}", **headers})  # fmt: skip
    told = link.getresponse()
    raw = told.read()
    link.close()
    return told.status, told.headers, raw


def test_the_server_answers_as_the_application_does(served, app):
    s = json.dumps(at(app).to_dict()).replace(" ", "").replace('"', "%22")
    for path, view, more in (
        ("simulate?team=corran&", "simulate", {"team": "corran"}),
        (f"possession?id={GAME}&n=80&team=&", "possession", {"id": GAME, "n": 80}),
    ):
        status, headers, raw = ask_server(served, f"/api/{path}s={s}")
        assert status == 200 and headers["Content-Type"].startswith("application/json")
        assert json.loads(raw) == json.loads(json.dumps(app.answer(view, at(app), **more)))
    status, headers, raw = ask_server(served, "/")
    assert status == 200 and b"StatsEye" in raw
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    assert (headers["Cache-Control"], headers["X-Content-Type-Options"]) == ("no-store", "nosniff")


def test_the_server_is_for_this_computer_and_its_own_page_only(served):
    assert served.server_address[0] == "127.0.0.1"
    for host in ("evil.test", "127.0.0.1", f"evil.test:{served.server_address[1]}", ""):
        status, _, raw = ask_server(served, "/api/today", Host=host)
        assert status == 403 and b"not its name" in raw
    # A page from elsewhere cannot set this header without asking first, and is not answered.
    body = json.dumps({"kind": "scenarios", "name": "x", "forget": True})
    for path, headers in (("/api/keep", {}), ("/api/today", {"X-StatsEye": "1"})):
        assert ask_server(served, path, body, **headers)[0] == 403
    assert ask_server(served, "/api/keep", body, **{"X-StatsEye": "1", "Host": "a.test"})[0] == 403
    assert ask_server(served, "/api/keep", " " * (web.LARGEST + 1), **{"X-StatsEye": "1"})[0] == 413
    assert ask_server(served, "/api/keep", "not JSON", **{"X-StatsEye": "1"})[0] == 422


def test_the_server_keeps_what_its_page_asks_it_to(served, app):
    body = {"kind": "questions", "name": "a title", "text": "chance of champion(corran)",
            "selection": at(app).to_dict()}  # fmt: skip
    status, _, raw = ask_server(served, "/api/keep", json.dumps(body), **{"X-StatsEye": "1"})
    assert (status, json.loads(raw)) == (200, {"kept": "a title"})
    assert "a title" in served.app.kept.body["questions"]
    body = {"kind": "questions", "name": "a title", "forget": True}
    assert ask_server(served, "/api/keep", json.dumps(body), **{"X-StatsEye": "1"})[0] == 200
    assert not served.app.kept.body["questions"]


@pytest.mark.parametrize(
    ("path", "status", "says"),
    [
        ("/nothing", 404, "nothing here"),
        ("/api/../../etc/passwd", 404, "nothing here"),
        ("/api/nothing", 422, "no view called"),
        ("/page/nothing", 422, "no page called"),
        ("/api/today?s=[]", 422, "is an object"),
        ("/api/today?s={", 422, ""),
        ("/api/today?extra=1", 422, "takes no extra"),
        ("/api/game", 422, "needs id"),
        ("/api/possession?id=1&n=-4", 422, "whole number"),
        ("/api/trace?back=1e9", 422, "whole number"),
        ("/api/team?team=nobody", 422, "nobody"),
    ],
)
def test_what_cannot_be_asked_is_refused_in_words(app, path, status, says):
    from urllib.parse import parse_qsl, urlsplit

    cut = urlsplit(path)
    found, kind, text = respond(app, cut.path, dict(parse_qsl(cut.query)))
    assert (found, kind) == (status, "application/json") and says in json.loads(text)["refused"]


def test_what_is_still_being_made_is_said_to_be(place):
    slow = Application([place], patience=0.0)
    query = {"s": canonical({"draws": DRAWS, "cutoff": EARLY}), "team": "corran"}
    status, _, text = respond(slow, "/api/trace", query)
    assert status == 202 and json.loads(text)["making"]
    slow.patience = 120
    assert respond(slow, "/api/trace", query)[0] == 200


def test_a_mistake_of_ours_is_not_passed_off_as_a_refusal(place, monkeypatch):
    monkeypatch.setitem(VIEWS, "today", lambda app, s: 1 + "one")
    with pytest.raises(TypeError):
        respond(Application([place]), "/api/today", {})


# The page itself.


def test_the_page_loads_nothing_and_asks_only_for_what_there_is():
    raw = (Path(web.__file__).parent / "application.html").read_text(encoding="utf-8")
    assert not re.search(r"https?://|@import|<link|src=\"", raw)
    assert "innerHTML" not in raw and "eval(" not in raw
    asked = set(re.findall(r'(?:view\("|foretold\("|get\("/api/)(\w+)"', raw)) | {"shell"}
    assert asked == set(VIEWS)
    assert set(re.findall(r'whole\("(\w+)"', raw)) <= set(web.PAGES)


def test_the_command_prints_what_the_page_would_show(app, capsys):
    s = json.dumps(at(app).to_dict())
    args = ["app", "--sport", "basketball", "--view", "simulate", "--select", s, "--with",
            "team=corran"]  # fmt: skip
    assert main(args) == 0
    told = json.loads(capsys.readouterr().out)
    assert told == json.loads(json.dumps(app.answer("simulate", at(app), team="corran")))
    assert main(["app", "--with", "team=corran"]) == 2
    assert main(["app", "--nba", "2026", "--sport", "soccer"]) == 2


def test_the_head_of_every_page_says_what_was_put_together(app):
    assert app.answer("shell", at(app))["data"]["rebuilt"] == ""
    assert 'P.rebuilt?". "+P.rebuilt' in web.shell()


def test_a_place_without_a_season_says_what_it_lacks():
    from statseye.engine.rules import BASKETBALL_RULES

    place = Place("basketball", "none", "None", "", BASKETBALL_RULES)
    with pytest.raises(Unsupported, match="no season of this competition is here"):
        _ = place.records
    assert Counter(Application([place]).answer("shell", Application([place]).select())["data"]
                   ["games"]) == Counter()  # fmt: skip


# Real games from files already here.


DATA = Path(os.environ.get("STATSEYE_DATA", ".data"))
PLAYS = DATA / "realtime" / "plays"


@pytest.fixture(scope="module")
def evening(tmp_path_factory):
    if not (DATA / "nba").exists() or not (PLAYS / "20260412.gz").exists():
        pytest.skip("the local archive is not here")
    from statseye.engine.season import places

    path = tmp_path_factory.mktemp("night") / "night.sqlite"
    return Application([places.evening(path, "2026-04-12", data=DATA / "nba", plays=[PLAYS])])


def test_a_saved_night_goes_from_a_chance_to_another_season(evening):
    s = evening.select({"draws": DRAWS})
    world = evening.world(s)
    # It is no recording, and every page says so.
    assert "is an estimate" in evening.answer("shell", s)["data"]["rebuilt"]
    id = sorted(world.before.plan.live)[0]
    told = evening.answer("trace", s)["data"]
    total = told["opening"]["chance"] + sum(x["change"] for x in told["steps"])
    assert abs(total - told["now"]["chance"]) < 1e-9
    possessions = evening.answer("game", s, id=id)["data"]["possessions"]
    n = possessions[len(possessions) // 2]["n"]
    turn = evening.answer("possession", s, id=id, n=n)["data"]
    here = evening.select({**s.to_dict(), "turned": {"game": id, "possession": n,
                                                     "way": turn["ways"][0]["way"]}})  # fmt: skip
    assert evening.select(here.to_dict()) == here
    after = evening.answer("simulate", here, team=turn["team"])["data"]["now"]
    assert (after["chance"], after["was"]) == (turn["ways"][0]["after"], turn["chance"])


def test_a_player_is_the_same_one_in_a_play_and_on_their_page(evening):
    """The archive and the play lists number them differently."""
    s = evening.select({"draws": DRAWS})
    place, world = evening.place(s), evening.world(s)
    assert place.numbers and set(place.numbers.values()) <= set(place.names)
    raw = {a.name: a.actors for id in world.before.plan.live
           for a in world.reading.versions(id)[0]}  # fmt: skip
    shown = {a.name: a.actors for id in world.before.plan.live
             for a in place.versions(world.reading, id)}  # fmt: skip
    changed = [k for k in raw if raw[k] != shown[k]]
    assert len(changed) > 100
    who = next(p for k in changed for p in shown[k] if p in place.names)
    told = evening.answer("player", s, who=who)["data"]
    assert told["name"] == place.names[who] and told["history"]


@pytest.mark.skipif(shutil.which("osascript") is None, reason="reads the script with macOS's own")
def test_the_script_of_the_page_can_be_read(tmp_path):
    page = web.shell()
    code = page.rsplit("<script>", 1)[1].split("</script>")[0]
    source = tmp_path / "check.js"
    source.write_text(f"new Function({json.dumps(code)}); 'read'", encoding="utf-8")
    told = subprocess.run(
        ["osascript", "-l", "JavaScript", str(source)], capture_output=True, text=True
    )
    assert told.stdout.strip() == "read", told.stderr
