"""Questions that are dealt without saying who they are about: what is hidden, and what counts."""

import json
import re
from dataclasses import replace
from datetime import timedelta
from itertools import count
from math import sqrt
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from test_engine_season_challenge import all_of, week
from test_engine_season_edition import relied
from test_engine_season_predictions import STUBS, _script
from test_engine_season_travel import (
    DRAWS,
    four,
    instant,
    noons,
    refused,
    say,
    seen,
    soccer,
    stamp,
    travel,
    until,
)
from test_engine_season_yardstick import cup, drawn

from statseye import Ledger
from statseye.engine.future import Unsupported
from statseye.engine.season import blind as module
from statseye.engine.season import server
from statseye.engine.season.application import Application
from statseye.engine.season.server import PAGES, respond
from statseye.engine.season.settle import OPEN, came_about, listed
from statseye.engine.season.timeline import Records
from statseye.engine.season.travel import FREE, Traveller, edition, known, openings, table
from statseye.engine.season.views import VIEWS

assert four and soccer


@pytest.fixture(scope="module")
def cup_(tmp_path_factory):
    return drawn(tmp_path_factory.mktemp("cup"), "cup", cup())


def dealer(*places, first=0, **how):
    """Somebody with the numbers to deal by given in order."""
    how.setdefault("warm", False)
    n = count(first)
    return Traveller(places, salt=lambda: f"number {next(n)}", **how)


def on(told):
    return told["data"]["on"]


def deal(app, **more):
    return on(app.act({"do": "deal", **more}))


def guess(app, chance=0.6, **more):
    return on(app.act({"do": "guess", **({} if chance is None else {"chance": chance}), **more}))


def tell(app, tell=True, knew="no"):
    return on(app.act({"do": "names", "tell": tell, "knew": knew}))


def through(app, chance=0.6, *, knew="no", names=True, remembers="no", stop=None, **more):
    """One of them from the deal to what came of it, or to a stage."""
    o = deal(app, **more)
    while o["stage"] not in ("came", stop):
        if o["stage"] == "who":
            o = tell(app, names, knew)
        else:
            o = guess(app, chance, **({"remembers": remembers} if o["stage"] == "names" else {}))
    return o


def secrets(place):
    """Everything that would say which season it is, or who is in it."""
    season = place.read(place.end).season
    rules = season.competition
    names = {*rules.ids, *(t.name for t in rules.teams), *(f.id for f in season.fixtures),
             *(place.names.get(t) for t in rules.ids), str(rules.season)}  # fmt: skip
    return {n for n in names if n and len(n) > 1}


def hides(text, place):
    for word in secrets(place):
        assert not re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text), word
    assert not re.search(r"\d{4}-\d\d|\d{4}[–-]\d\d|(?<![.\d])20\d\d(?!\d)", text)
    assert not re.search(r"[0-9a-f]{24}", text)


# What is hidden.


@pytest.mark.parametrize("which", ["four", "soccer_", "cup_"])
def test_nothing_says_who_it_is_before_the_names_are_told(which, four, whole, cup_):
    place = {"four": four, "soccer_": whole, "cup_": cup_}[which]
    app = dealer(place)
    for names in (True, False, True, False):
        told = app.act({"do": "deal"})
        while on(told)["stage"] not in ("names", "came"):
            o = on(told)
            hides(json.dumps(told), place)
            for path in ("/api/blind", "/api/shell", "/api/travel", "/api/record", "/api/foretell"):
                status, _, text = respond(app, path, {})
                hides(text, place)
                free = path in ("/api/blind", "/api/shell")
                assert status == (200 if free or path == "/api/foretell" and o["stage"] == "forecast"
                                  else 422), path  # fmt: skip
            if o["stage"] == "who":
                told = app.act({"do": "names", "tell": names, "knew": "no"})
            else:
                told = app.act({"do": "guess", "chance": 0.5})
        o, b = on(told), app.blind
        if names:
            called = [place.names.get(t) or place.records.competition.team(t).name for t in b.sides]
            assert o["names"]["sides"] == called and o["names"]["title"] == place.title
            guess(app, remembers="no")
            assert len(seen(app, "foretell")["simulation"]) == 64
            guess(app)
        else:
            # It is over, and still nobody was told. Then they can ask.
            assert o["over"] and o["names"] is None and "simulation" not in seen(app, "foretell")
            hides(json.dumps(told), place)
            assert on(app.act({"do": "names"}))["names"]["title"] == place.title


@pytest.fixture(scope="module")
def whole(soccer, tmp_path_factory):
    """The invented soccer season, with every game called off that its records have no end of."""
    place, path = soccer, tmp_path_factory.mktemp("whole") / "whole.sqlite"
    (source,) = place.open().sources
    facts = list(source.ledger.view(source.scope).changes(place.end))
    last = place.read(place.end).season
    told = {f.id for f in last.fixtures if f.result is not None}
    off = []
    for f in facts:
        if f.kind == "schedule" and f.event_id not in told:
            off.append(replace(f, revision=f.revision + 1, received_at=place.end - timedelta(hours=1),
                               value={**f.data, "status": "cancelled"}))  # fmt: skip
    with Ledger(path) as ledger:
        ledger.append([*facts, *off], provenance={})
    return replace(place, open=lambda: Records(
        last.competition, [replace(source, ledger=Ledger(path))]))  # fmt: skip


def test_while_one_is_on_nothing_else_is_shown_or_done(four):
    (at,) = noons(four, 3)
    app = dealer(four)
    travelled = [v for v in VIEWS if v not in ("shell", "blind", "foretell")]
    for begun in (False, True):
        if begun:
            app.act({"do": "begin", "at": at})
            app.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
            say(app)
            app.allows("today", app.select())
        deal(app)
        for view in (*travelled, *(f"page/{p}" for p in PAGES)):
            refused("a question without a name is on", app.allows, view, app.select())
        for view in ("travel", "record"):
            refused("a question without a name is on", app.answer, view, app.select())
        for step in ({"do": "begin", "at": at}, {"do": "advance", "by": "week"}, {"do": "leave"},
                     {"do": "skip"}, {"do": "estimate", "chance": 0.5, "change": "x"}):  # fmt: skip
            refused("a question without a name is on", app.act, step)
        refused("one is dealt already", app.act, {"do": "deal"})
        shell = app.answer("shell", app.select())
        assert shell["selection"] == {} and shell["data"]["hidden"] and not shell["data"]["teams"]
        app.act({"do": "drop"})
        refused("nothing is dealt", app.act, {"do": "drop"})
        assert seen(app)["step"] == ("open" if begun else "begin")
        assert app.answer("shell", app.select())["selection"]["cutoff"]
    # The round that was on before goes on as it was.
    assert app.act({"do": "advance", "by": "week"})["data"]["round"]["id"] == 1


def test_what_the_page_is_given_around_it_is_the_same_whatever_is_dealt(four, cup_):
    told = set()
    for n in range(6):
        app = dealer(four, cup_, first=n)
        deal(app)
        told.add(json.dumps(app.answer("shell", app.select())))
    assert len(told) == 1


def test_a_title_says_no_year():
    for text, told in (
        ("The NBA season of 2024–25", "The NBA season"),
        ("The Premier League season of 2017-18", "The Premier League season"),
        ("The women's singles of the 2014 Australian Open",
         "The women's singles of the Australian Open"),
        ("An invented league of four", "An invented league of four"),
        ("2014", "A season of tennis"), ("Week 7 of 2014", "A season of tennis"),
    ):  # fmt: skip
        assert module.title(text, "tennis") == told


# What is dealt.


def test_the_same_number_deals_the_same_question(four, whole, cup_):
    made = set()
    for n in range(12):
        one, two = (module.deal(dealer(four, whole, cup_), f"salt {n}") for _ in range(2))
        assert one == two
        made.add(json.dumps([one["place"], one["at"], one["ask"]]))
    assert len(made) > 8
    app = dealer(four, whole, cup_)
    deal(app)
    step = app.journal.steps[-1]
    again = module.deal(dealer(four, whole, cup_), step["salt"])
    assert {k: step[k] for k in again} == again


def test_every_kind_of_thing_is_dealt_and_only_what_is_asked_for(four, whole, cup_):
    app, found = dealer(four, whole, cup_), set()
    for _ in range(30):
        o = deal(app)
        b = app.blind
        assert o["among"] == 1  # Of that competition, not of all that are here.
        found.add((b.place[0], b.kind))
        app.act({"do": "drop"})
    assert found == {("basketball", "game"), ("basketball", "season"), ("soccer", "game"),
                     ("tennis", "season")} | (found & {("soccer", "season")})  # fmt: skip
    app = dealer(four, whole, cup_)
    for sport, kind in (("basketball", "season"), ("tennis", None), ("soccer", "game")):
        o = deal(app, **{"sport": sport, "kind": kind})
        assert o["sport"] == sport and kind in (None, o["kind"])
        app.act({"do": "drop"})
    refused("nothing of that to deal", app.act, {"do": "deal", "sport": "tennis", "kind": "game"})
    refused("nothing of chess", app.act, {"do": "deal", "sport": "chess"})
    refused("one of: game, season", app.act, {"do": "deal", "kind": "player"})


def test_what_is_dealt_is_open_that_day_and_over_in_the_end(four, whole, cup_):
    app = dealer(four, whole, cup_)
    for _ in range(40):
        deal(app)
        b, place = app.blind, app.whole[app.blind.place]
        day = b.at.astimezone(app._then(b.place, b.at).cutoff.tzinfo)
        assert place.start < b.at < place.end and day
        assert b.at.astimezone(module.ZoneInfo(place.records.competition.zone)).date(
            ).isoformat() in openings(place)  # fmt: skip
        assert app.stood(b.place, b.ask, b.at)["stands"] == OPEN
        assert app.stood(b.place, b.ask, place.end)["stands"] in ("yes", "no", "void")
        assert b.at < b.until <= place.end
        assert b.known == known(app._then(b.place, b.at))
        app.act({"do": "drop"})


def test_one_game_is_dealt_once_and_so_is_one_teams_season(four):
    app = dealer(four)
    games, teams = [], []
    with pytest.raises(Unsupported, match="nothing that has not been dealt"):
        for _ in range(200):
            app.act({"do": "deal"})
            b = app.blind
            (games if b.kind == "game" else teams).append((*b.ask["games"], b.ask["team"])[0])
            app.act({"do": "drop"})
    assert len(set(games)) == len(games) and sorted(teams) == sorted(set(teams))
    assert set(teams) == set(four.records.competition.ids)
    # All that were to come on any of the days there are to begin on.
    end, held = four.read(four.end).season, set()
    for day in openings(four):
        season = four.read(noon(four, day)).season
        held |= {f.id for f in season.regular if f.remaining
                 and season.cutoff < f.starts <= season.cutoff + timedelta(days=7)}  # fmt: skip
    assert set(games) == held and held < {f.id for f in end.regular}


def noon(place, day):
    from datetime import date

    return module_noon(date.fromisoformat(day), module.ZoneInfo(place.records.competition.zone))


def module_noon(day, zone):
    from statseye.engine.season.travel import _noon

    return _noon(day, zone)


def test_nothing_that_came_later_has_a_part_in_what_is_dealt_or_told(four, tmp_path):
    ends = module.decided(four.read(four.end).season)
    for n, day in enumerate(openings(four)):
        at = noon(four, day)
        free, cut = (p.read(at).season for p in (four, until(four, at, tmp_path / f"{n}.sqlite")))
        for salt in range(8):
            for kind in module.KINDS:
                one, two = (module._question(s, f"{salt}", kind, set(), ends) for s in (free, cut))
                assert one == two
                if one is not None:
                    for clue in module.CLUE.values():
                        assert clue(free, kind, *one) == clue(cut, kind, *one)


def test_had_every_later_game_gone_the_other_way_the_same_would_be_dealt(four, tmp_path):
    """Also through the whole of it, which does read the end to know what can be graded."""
    (source,) = four.open().sources
    end = four.read(four.end).season
    regular = {f.id for f in end.regular}
    facts = [f for f in source.ledger.view(source.scope).changes(four.end) if f.event_id in regular]
    other = []
    for f in facts:
        if f.kind == "schedule":
            other.append(f)
        elif f.kind == "result":
            one, two = f.data["score"]
            score = {one: f.data["score"][two], two: f.data["score"][one]}
            other.append(replace(f, value={**f.data, "score": score}))
    made = []
    for name, held in (("as", [f for f in facts if f.kind != "action"]), ("not", other)):
        path = tmp_path / f"{name}.sqlite"
        with Ledger(path) as ledger:
            ledger.append(held, provenance={})
        made.append(replace(four, open=lambda p=path: Records(
            end.competition, [replace(source, ledger=Ledger(p))])))  # fmt: skip
    ended = [p.read(p.end).season for p in made]
    assert all(a.result.winner == -b.result.winner for a, b in
               zip(ended[0].regular, ended[1].regular, strict=True))  # fmt: skip
    for n in range(12):
        one, two = (module.deal(dealer(p), f"{n}", kind="game") for p in made)
        # What was known that day differs, since games before it went the other way as well.
        for k in ("at", "kind", "sides", "ask"):
            assert one[k] == two[k], k


def test_a_season_that_is_not_over_deals_only_what_it_says_the_end_of(four, soccer):
    (early, late) = (instant(x) for x in noons(four, 10, 27))
    # All four get into the semifinals here, so that much is decided with the last game of the rest.
    for end, has in ((early, set()), (late, {"games", "reaches semifinals"})):
        place = replace(four, end=end)
        ends = module.decided(place.read(end).season)
        assert ends == has
        app = dealer(place)
        if "games" not in has:
            refused("no season here is over", app.act, {"do": "deal"})
            assert seen(app, "blind")["sports"] == [
                {"sport": "basketball", "seasons": 1, "over": 0}]  # fmt: skip
            continue
        asked = set()
        for _ in range(12):
            deal(app, kind=None)
            asked.add(app.blind.ask.get("what") or "game")
            app.act({"do": "drop"})
        assert all(w == "game" or w in has or re.fullmatch(r"(wins|place) \d+", w) for w in asked)
        assert len(asked) > 3
    assert module.decided(soccer.read(soccer.end).season) == set()
    app = dealer(soccer)
    refused("no season here is over", app.act, {"do": "deal"})
    assert seen(app, "blind")["sports"] == [{"sport": "soccer", "seasons": 1, "over": 0}]


def test_a_draw_that_is_not_over_deals_only_the_rounds_it_came_to(cup_):
    days = [noon(cup_, d) for d in openings(cup_)]
    whole = module.decided(cup_.read(cup_.end).season)
    ends = next(e for d in reversed(days) if (e := module.decided(cup_.read(d).season)) != whole)
    assert "champion" in whole - ends and ends
    early = cup_.read(days[0]).season
    asked = {module._question(early, f"{n}", "season", set(), ends)[0]["what"] for n in range(60)}
    assert asked <= ends
    assert "champion" in {w for t in early.competition.ids for w in module._asked(early, t)}


def test_days_somebody_has_been_past_come_last(four):
    days = openings(four)
    app = travel(four, stamp(noon(four, days[3])), team="corran", what="champion")
    app.act({"do": "leave"})
    found = []
    for n in range(60):
        app.salt = lambda n=n: f"{n}"
        try:
            deal(app, kind="game")
        except Unsupported:
            break
        found.append(app.blind)
        app.act({"do": "drop"})
    later = [b.at > noon(four, days[3]) for b in found]
    assert True in later and False in later and later == sorted(later, reverse=True)
    # To have been there that day is not to have seen what came of it.
    assert [b.seen for b in found] == [b.at < noon(four, days[3]) for b in found]


# What is told.


def test_each_thing_told_is_what_the_records_say(four):
    app = dealer(four)
    kinds = set()
    for _ in range(14):
        o = through(app, stop="who")
        b, told = app.blind, o["told"]
        season = four.read(b.at).season
        kinds.add(b.kind)
        for n, t in enumerate(b.sides):
            over = sorted((f for f in season.fixtures if f.result and t in f.sides),
                          key=lambda f: f.starts)  # fmt: skip
            by = [(f.result.home - f.result.away) * (1 if f.home == t else -1) for f in over]
            row = told["record"]["sides"][n]
            assert (row["won"], row["lost"]) == (sum(x > 0 for x in by), sum(x < 0 for x in by))
            assert row["place"] == next(x["place"] for x in table(season) if x["team"] == t)
            assert row["of"] == 4
            form = told["form"]["sides"][n]
            assert [g["by"] for g in form["games"]] == by[-5:]
            assert [g["won"] for g in form["games"]] == [1 if x > 0 else -1 for x in by[-5:]]
            assert [g["home"] for g in form["games"]] == [f.home == t for f in over[-5:]]
            assert [g["met"] for g in form["games"]] == [
                b.kind == "game" and set(f.sides) == set(b.sides) for f in over[-5:]]  # fmt: skip
            assert form["ago"] == (b.at.date() - (over[-1].starts - timedelta(hours=5)).date()).days
            how = told["strength"]["sides"][n]
            assert how["margin"] == pytest.approx(sum(by) / len(by))
            shares = {u: sum((f.result.winner > 0) == (f.home == u) for f in season.fixtures
                             if f.result and u in f.sides) / sum(
                                 bool(f.result) and u in f.sides for f in season.fixtures)
                      for u in season.competition.ids}  # fmt: skip
            rivals = [f.away if f.home == t else f.home for f in over]
            assert how["faced"] == pytest.approx(sum(shares[u] for u in rivals) / len(rivals))
            assert [g["share"] for g in form["games"]] == pytest.approx(
                [shares[u] for u in rivals[-5:]])  # fmt: skip
            for key, home in (("home", True), ("away", False)):
                mine = [x for x, f in zip(by, over, strict=True) if (f.home == t) == home]
                assert how[key] == [sum(x > 0 for x in mine), 0, sum(x < 0 for x in mine)]
        left = [f for f in season.fixtures if f.remaining and b.sides[0] in f.sides]
        if b.kind == "game":
            f = listed(season, b.ask["games"][0])
            start = told["start"]
            assert "table" not in told["record"] and "ahead" not in told
            assert start["home"] == (f.home == b.sides[0]) and start["draws"] is False
            assert start["before"] == [sum(g.remaining and t in g.sides and g.starts < f.starts
                                           for g in season.fixtures) for t in b.sides]  # fmt: skip
            assert start["days"] == ((f.starts - timedelta(hours=5)).date() - b.at.date()).days
            assert f.sides in (b.sides, b.sides[::-1]) and 0 <= start["days"] <= 7
        else:
            assert told["start"] == {"left": len(left), "there": None}
            assert [r["mine"] for r in told["record"]["table"]] == [
                x["team"] == b.sides[0] for x in table(season)]  # fmt: skip
            assert told["ahead"]["games"] == len(left) and told["ahead"]["owed"] == 0
            assert told["ahead"]["home"] == sum(f.home == b.sides[0] for f in left)
            rivals = [f.away if f.home == b.sides[0] else f.home for f in left]
            assert told["ahead"]["faced"] == pytest.approx(
                sum(shares[u] for u in rivals) / len(rivals))  # fmt: skip
        app.act({"do": "drop"})
    assert kinds == {"game", "season"}


def test_a_draw_tells_who_is_still_in_and_no_table(cup_):
    app = dealer(cup_)
    o = deal(app)
    b, season = app.blind, None
    season = cup_.read(b.at).season
    there = [t for t in season.competition.ids if came_about(season, t, "champion") == OPEN]
    assert o["told"]["start"] == {"left": None, "there": len(there)} and b.sides[0] in there
    assert "strength" not in o["clues"] and "ahead" not in o["clues"]
    assert all(q.startswith(("plays in", "wins the title")) for q in [o["asks"]])


def test_one_thing_is_told_at_a_time_and_there_is_no_way_back(four):
    app = dealer(four)
    o = deal(app, kind="season")
    assert o["clues"] == ["start", "record", "form", "strength", "ahead"]
    for n, clue in enumerate(o["clues"]):
        assert o["stage"] == clue and list(o["told"]) == o["clues"][: n + 1]
        assert [x["clue"] for x in o["said"]] == o["clues"][:n] and not o["over"]
        refused("give your chance first", app.act, {"do": "names", "tell": True, "knew": "no"})
        refused("told after your own chances", app.answer, "foretell", app.select())
        refused("nobody can remember it before", app.act,
                {"do": "guess", "chance": 0.5, "remembers": "no"})  # fmt: skip
        refused("from 0 to 100", app.act, {"do": "guess", "chance": 1.5})
        refused("last word, yes or no", app.act, {"do": "guess", "chance": 0.5, "last": "yes"})
        o = guess(app, [0.1, None, 0.3, 0.4, 0.5][n])
    assert o["stage"] == "who" and [x["chance"] for x in o["said"]] == [0.1, None, 0.3, 0.4, 0.5]
    refused("say first whether you know who they are", app.act, {"do": "guess", "chance": 0.5})
    refused("no, partly, yes", app.act, {"do": "names", "tell": True})
    refused("want to be told", app.act, {"do": "names", "tell": "x", "knew": "no"})
    o = tell(app)
    assert o["stage"] == "names" and o["names"] and o["knew"] == "no" and o["named"] == "before"
    refused("told after your own chances", app.answer, "foretell", app.select())
    refused("whether you remember how it went", app.act, {"do": "guess", "chance": 0.5})
    o = guess(app, remembers="no")
    assert o["stage"] == "forecast" and o["came"] is None and seen(app, "foretell")["value"]
    o = guess(app, None)
    assert o["over"] and o["came"]["scores"][-1] is None and len(o["said"]) == 7
    refused("that one is over", app.act, {"do": "guess", "chance": 0.5})
    refused("that one is over", app.act, {"do": "drop"})
    refused("you have been told", app.act, {"do": "names"})


def test_a_last_word_stops_what_is_told(four):
    app = dealer(four)
    deal(app)
    o = guess(app, 0.5, last=True)
    assert o["stage"] == "who" and list(o["told"]) == ["start"]
    o = tell(app, False)
    assert o["stage"] == "forecast" and o["names"] is None and list(o["told"]) == ["start"]
    o = guess(app, 0.4)
    assert [x["clue"] for x in o["said"]] == ["start", "forecast"] and o["over"]
    refused("All there is to ask for is who it was", app.act, {"do": "names", "knew": "no"})
    assert on(app.act({"do": "names"}))["named"] == "after"
    # With the names, the forecast can be left out of it as well, and is told at the end.
    deal(app)
    guess(app, 0.5, last=True)
    tell(app)
    o = guess(app, 0.5, remembers="no", last=True)
    assert o["over"] and [x["clue"] for x in o["said"]] == ["start", "names"]
    assert seen(app, "foretell")["value"] is not None


def test_the_forecast_is_the_one_an_open_round_of_that_day_shows(four):
    app = dealer(four)
    for kind in module.KINDS:
        through(app, kind=kind)
        b, told = app.blind, seen(app, "foretell")
        beside = travel(four, stamp(b.at), team=b.sides[0], what=b.ask.get("what", "champion"))
        say(beside)
        s = beside.select()
        assert beside.world(s).future.id == told["simulation"] and s.draws == told["draws"]
        if kind == "season":
            theirs = beside.answer("reveal", s)["data"]["stops"][0]
            assert (theirs["value"], theirs["error"]) == (told["value"], told["error"])
        else:
            words = f'chance of beats({b.sides[0]}, "{b.ask["games"][0]}")'
            (theirs,) = beside.answer("ask", s, question=words)["data"]["answers"][0]["rows"]
            assert (theirs["value"], theirs["error"]) == (told["value"], told["error"])


def test_it_is_said_what_came_of_forecasts_like_it(four, tmp_path):
    """By what was counted of the same forecast, and by how far ahead the question is."""
    from statseye.engine.season import trust

    nba, told = replace(four, competition="nba", invented=False), set()
    for place in (nba, four):
        app = dealer(place)
        for kind, stop in (("game", None), ("season", "forecast"), ("season", None)):
            if app.hides:
                guess(app)
            through(app, kind=kind, names=False, stop=stop)
            b = app.blind
            season = place.read(b.at).season
            says = seen(app, "foretell")["trust"]
            if kind == "game":
                f = listed(season, b.ask["games"][0])
                assert says == trust.of_game(app, place, season, f.id)
                days = (f.starts - b.at) / timedelta(days=1)
                want = trust.look(app, place, "winner", days)
            else:
                left = sum(b.sides[0] in f.sides for f in season.remaining)
                key = trust.sort(season.competition, b.ask["what"])
                want = trust.look(app, place, key, left)
            assert {k: says[k] for k in want} == want and says["parts"] == []
            page = shown(app, tmp_path)[0]
            # Where there is nothing to be wary of, nothing is said.
            assert (says["why"] in page) is (says["word"] != "reliable")
            told.add((place is nba, kind, says["word"]))
    assert (True, "game", "reliable") in told
    assert {w for n, _, w in told if not n} == {"never"}


def test_where_there_is_no_forecast_nothing_else_is_said(four, monkeypatch):
    app = dealer(four)
    through(app, stop="forecast", names=False)

    def none(future):
        raise Unsupported("corran has no chances on 2026-11-01")

    monkeypatch.setattr(module, "_Asker", none)
    assert seen(app, "foretell") == {"refused": "there is none of that day"}
    through_ = guess(app)
    assert through_["over"] and seen(app, "foretell") == {"refused": "there is none of that day"}
    app.act({"do": "names"})
    assert "corran" in seen(app, "foretell")["refused"]


def test_the_forecast_is_begun_while_somebody_is_thinking(four, monkeypatch):
    began = []
    app = dealer(four, warm=True)
    monkeypatch.setattr(module, "forecast", lambda a, b: (("blind", len(began)), began.append))
    o = deal(app)
    while o["stage"] != "who":
        assert not began
        o = guess(app)
    for _ in range(100):
        if began:
            break
        import time

        time.sleep(0.02)
    assert began


def test_what_came_is_told_with_the_score_of_each_chance(four):
    app = dealer(four)
    end = four.read(four.end).season
    kinds = set()
    for n in range(8):
        chance = 0.2 + n / 20
        o = through(app, chance)
        b, came = app.blind, o["came"]
        kinds.add(b.kind)
        if b.kind == "game":
            f = end.fixture(b.ask["games"][0])
            mine = [f.result.home, f.result.away][:: 1 if f.home == b.sides[0] else -1]
            assert came["score"] == mine and came["won"] == (1 if mine[0] > mine[1] else -1)
            yes = mine[0] > mine[1]
        else:
            yes = came_about(end, b.sides[0], b.ask["what"]) == "yes"
            row = end.table()[b.sides[0]]
            assert (came["record"]["won"], came["record"]["lost"]) == (row.won, row.lost)
        assert came["stands"] == ("yes" if yes else "no")
        assert came["scores"] == [pytest.approx((chance - yes) ** 2)] * len(o["said"])
    assert kinds == {"game", "season"}


# What counts.


def left(app):
    return {k: v for k, v in seen(app, "blind")["how"]["left"].items() if v}


def test_a_chance_counts_where_they_did_not_know_who_it_was(four):
    app = dealer(four)
    through(app, kind="game")
    assert left(app) == {} and seen(app, "blind")["how"]["answers"] == 1
    for knew in ("partly", "yes"):
        was = left(app).get("knew", 0)
        o = through(app, kind="game", knew=knew)
        assert left(app) == {"knew": was + len(o["said"])}
    how = seen(app, "blind")["how"]
    assert (how["rounds"], how["asked"], how["knew"], how["answers"]) == (3, 3, 2, 1)
    # Who remembers it once they are told did not know it before.
    app = dealer(four)
    through(app, kind="game", remembers="partly")
    how = seen(app, "blind")["how"]
    assert left(app) == {"knew": 2} and [x["clue"] for x in how["after"]] == [
        "start", "record", "form", "strength"]  # fmt: skip
    # Without the names they still do not know, also once the forecast is told.
    app = dealer(four)
    through(app, kind="game", names=False)
    app.act({"do": "names"})
    assert left(app) == {} and seen(app, "blind")["how"]["after"][-1]["clue"] == "forecast"


def test_one_that_was_left_counts_as_far_as_they_had_said_whether_they_knew(four):
    app = dealer(four)
    deal(app)
    guess(app)
    app.act({"do": "drop"})
    how = seen(app, "blind")
    assert how["on"] is None and left(app) == {"unasked": 1} and how["how"]["rounds"] == 1
    o = through(app, stop="forecast", kind="game")
    # While it is on, its answers are in nothing that is told.
    assert seen(app, "blind")["how"] == how["how"]
    app.act({"do": "drop"})
    how = seen(app, "blind")["how"]
    assert [x["answers"] for x in how["after"]] == [1] * len(o["said"])
    assert how["rounds"] == 2 and how["asked"] == 1


def test_what_was_passed_or_called_off_or_is_not_here_is_left_out(four, whole, tmp_path):
    app = dealer(four, whole, folder=tmp_path)
    through(app, None, kind="game", sport="basketball")
    assert left(app) == {"passed": 6}
    off = through(app, sport="soccer", kind="game")
    while off["came"]["stands"] != "void":
        off = through(app, sport="soccer", kind="game")
    assert left(app)["void"] % 6 == 0 and off["came"]["scores"] == [None] * 6
    rounds = seen(app, "blind")["how"]["rounds"]
    # Where one is on whose season is not here, another can be dealt.
    deal(app, sport="soccer", kind="game")
    alone = dealer(four, folder=tmp_path)
    assert seen(alone, "blind")["on"] is None and not alone.hides
    assert left(alone)["elsewhere"] == rounds and left(alone)["passed"] == 6
    assert deal(alone)["id"] == rounds + 2


def test_a_season_that_other_files_have_otherwise_grades_nothing(four, tmp_path):
    app = dealer(four, folder=tmp_path)
    through(app, kind="game")
    text = (tmp_path / "rounds.jsonl").read_text()
    b = app.blind
    (tmp_path / "rounds.jsonl").write_text(text.replace(b.known, "0" * len(b.known)))
    other = dealer(four, folder=tmp_path)
    assert other.blind is None and left(other) == {"elsewhere": 1}


def test_it_is_gone_on_with_after_a_pause(four, tmp_path):
    app = dealer(four, folder=tmp_path)
    o = deal(app)
    for _ in range(2):
        o = guess(app)
    again = dealer(four, folder=tmp_path)
    assert seen(again, "blind") == seen(app, "blind") and again.hides
    assert on(again.act({"do": "guess", "chance": 0.7}))["stage"] != o["stage"]
    refused("something else has written", app.act, {"do": "guess", "chance": 0.7})
    refused("in another window", again.act, {"do": "guess", "chance": 0.7, "after": 2})


# What was seen in the one is known in the other.


def test_later_days_seen_in_an_open_round_are_known_in_one_that_is_dealt(four):
    days = openings(four)
    early, late = stamp(noon(four, days[0])), stamp(noon(four, days[-1]))
    for to, forecast, knows in ((early, False, False), (early, True, True), (late, False, True)):
        app = travel(four, early, team="corran", what="champion")
        if forecast:
            say(app)
        if to != early:
            app.act({"do": "skip"})
            app.act({"do": "advance", "to": to})
        n = count()
        app.salt = lambda n=n: f"{next(n)}"
        # The first day comes before every other, so that all that is dealt of it was seen.
        while True:
            o = deal(app)
            if app.blind.at == instant(early):
                break
            app.act({"do": "drop"})
        assert app.blind.seen is knows and o["seen"] is False  # It is told once it is over.
        while o["stage"] != "came":
            o = tell(app) if o["stage"] == "who" else guess(
                app, **({"remembers": "no"} if o["stage"] == "names" else {}))  # fmt: skip
        assert o["seen"] is knows and left(app).get("seen", 0) == knows * len(o["said"])


def opened(app, b, *, team, at, what="champion"):
    """The answer somebody gives of a team in an open round of a day."""
    app.act({"do": "begin", "at": stamp(at)})
    app.act({"do": "choose", "team": team, "what": what, "remembers": "no"})
    say(app)
    told = app.rounds[-1].answers[-1]
    app.act({"do": "leave"})
    return told["before_forecast"], told["before_results"]


def test_what_was_told_by_name_is_known_in_the_open_rounds(four):
    ids = four.records.competition.ids
    for kind in module.KINDS:
        for names, knew in ((True, "no"), (False, "no"), (False, "partly")):
            app = dealer(four)
            through(app, kind=kind, names=names, knew=knew)
            b = app.blind
            knows = names or knew != "no"
            other = next(t for t in ids if t not in b.sides)
            day = timedelta(days=1)
            # Of that team on that day: both the forecast and what came are known.
            assert opened(app, b, team=b.sides[0], at=b.at) == (not knows, not knows)
            app = again(app)
            # On the day after, the forecast was of an earlier day.
            assert opened(app, b, team=b.sides[0], at=b.at + day)[0] is True
            app = again(app)
            # Another team: a game says nothing of it, and where a season ended does.
            assert opened(app, b, team=other, at=b.at) == (True, kind == "game" or not knows)
            app = again(app)
            # A day before it, what was told of that day is later news of that team.
            assert opened(app, b, team=b.sides[0], at=b.at - day) == (not knows, not knows)


def test_one_that_was_left_told_nothing_of_what_came(four):
    app = dealer(four)
    through(app, stop="names", kind="season")
    app.act({"do": "drop"})
    b = app.blind or app.blinds[-1]
    day = timedelta(days=1)
    assert opened(app, b, team=b.sides[0], at=b.at) == (True, True)
    # What was told of that day itself was told all the same.
    assert opened(again(app), b, team=b.sides[0], at=b.at - day) == (True, False)


def again(app):
    """The same without the open rounds."""
    made = Traveller(app.whole.values(), warm=False)
    made.journal.steps = [s for s in app.journal.steps if "blind" in s]
    for n, s in enumerate(made.journal.steps, 1):
        s["n"] = n
    return made


def test_the_very_game_that_was_told_of_is_known_whoever_is_asked_about(four):
    (at,) = noons(four, 4)
    app = week(four, at, team="corran")
    all_of(app)
    asked = [a for a in app.round.asks if len(a["games"]) == 1][0]
    day = {"n": 1, "do": "deal", "blind": 1, "salt": "x", "place": ["basketball", "four"],
           "season": "2027", "mode": "recorded", "at": at, "known": "x", "kind": "game",
           "clues": ["start"], "until": stamp(four.end), "wall": "x"}  # fmt: skip
    f = four.read(instant(at)).season.fixture(asked["games"][0])
    other = f.away if asked["team"] == f.home else f.home
    for team, games, told in ((other, asked["games"], True), ("nobody", ["x"], False)):
        b = module.begun(day | {"ask": {"team": team, "games": games}, "sides": [team]})
        b.named, b.over = "after", True
        one = module.bears(b, b.season, "games", [asked["team"]], asked["games"], instant(at))
        assert one is told
        # What came before a day is no later news on it, and another season's is none at all.
        assert not module.bears(b, b.season, "games", [asked["team"]], asked["games"], four.end)
        assert not module.bears(b, ("a", "b", "c"), "games", [team], games, instant(at))


def test_what_was_heard_by_name_counts_against_the_names_alone(four):
    app = dealer(four)
    teams = []
    for _ in range(4):  # Every team's season is dealt once, and each is some of the others'.
        o = through(app, kind="season")
        teams.append((app.blind, o))
    heard = [b.heard for b, _ in teams]
    assert heard == [False, True, True, True]
    assert left(app) == {"seen": 6} and len(teams[0][1]["said"]) == 7
    how = {x["clue"]: x["answers"] for x in seen(app, "blind")["how"]["after"]}
    assert how["start"] == how["ahead"] == 4 and how["names"] == how["forecast"] == 1


# How somebody does.


def four_sides(app, ask):
    (place,) = app.whole.values()
    return place.read(place.end).season.fixture(ask["games"][0]).sides


def steps_(app, rounds, *, ask, at, end):
    """Rounds written down as they would have been, with the chances given after two things."""
    sides = sorted(four_sides(app, ask), key=lambda t: t != ask["team"])
    for n, (before, after) in enumerate(rounds, 1):
        wall = {"wall": "2026-12-19T20:00:00-05:00"}
        made = [{"do": "deal", "blind": n, "salt": "x", "place": ["basketball", "four"],
                 "season": "2027", "mode": "recorded", "at": at, "known": app._said(
                     edition(app.whole[app.on]), at), "kind": "game", "ask": ask, "sides":
                 sides, "until": end, "clues": ["start", "record"]},
                {"do": "guess", "blind": n, "chance": before},
                {"do": "guess", "blind": n, "chance": after},
                {"do": "names", "blind": n, "tell": False, "knew": "no"},
                {"do": "guess", "blind": n}]  # fmt: skip
        for s in made:
            app.journal.add({**s, **wall})


def test_what_each_thing_was_worth_is_told_by_the_rounds_with_both(four):
    (at,) = noons(four, 4)
    season = four.read(instant(at)).season
    f = next(x for x in season.regular if x.remaining)
    end = four.read(four.end).season.fixture(f.id)
    team = f.home if end.result.winner > 0 else f.away  # So that it came about.
    ask = {"rule": "dealt", "kind": "games", "team": team, "games": [f.id], "least": 1}
    app = dealer(four)
    given = [(0.5, 0.7), (0.6, 0.6), (0.4, 0.9), (None, 0.8), (0.3, None)]
    steps_(app, given, ask=ask, at=at, end=stamp(four.end))
    how = seen(app, "blind")["how"]
    start, record = how["after"]
    assert how["rounds"] == 5 and how["left"]["passed"] == 5 + 2
    assert start["answers"] == record["answers"] == 4
    assert start["score"] == pytest.approx((0.25 + 0.16 + 0.36 + 0.49) / 4)
    assert record["score"] == pytest.approx((0.09 + 0.16 + 0.01 + 0.04) / 4)
    assert record["due"] == pytest.approx((0.21 + 0.24 + 0.09 + 0.16) / 4)
    apart = [0.25 - 0.09, 0.0, 0.36 - 0.01]
    mean = sum(apart) / 3
    worth = record["worth"]
    assert worth["rounds"] == 3 and worth["nearer"] == pytest.approx(mean)
    assert worth["error"] == pytest.approx(sqrt(sum((x - mean) ** 2 for x in apart) / 2 / 3))
    assert worth["says"] is None and start["worth"]["rounds"] == 0
    # The last chance of each without the names, once, by how much was said.
    assert how["answers"] == 5
    assert [x["answers"] for x in how["steps"]] == [0, 1, 0, 2, 2]


def test_each_thing_is_set_against_the_answer_just_before_it(four):
    app = dealer(four)
    o = deal(app, kind="game")
    given = dict(zip(("start", "record", "form", "strength", "names", "forecast"),
                     (0.5, 0.7, None, 0.2, 0.9, 1.0), strict=True))  # fmt: skip
    while o["stage"] != "came":
        if o["stage"] == "who":
            o = tell(app)
        else:
            more = {"remembers": "no"} if o["stage"] == "names" else {}
            o = guess(app, given[o["stage"]], **more)
    yes = o["came"]["stands"] == "yes"
    off = {k: (x - yes) ** 2 for k, x in given.items() if x is not None}
    how = seen(app, "blind")["how"]
    worth = {x["clue"]: x["worth"]["nearer"] for x in how["after"]}
    assert worth == {
        "start": None, "record": pytest.approx(off["start"] - off["record"]),
        "strength": pytest.approx(off["record"] - off["strength"]),
        "names": pytest.approx(off["strength"] - off["names"]),
        "forecast": pytest.approx(off["names"] - off["forecast"]),
    }  # fmt: skip
    # How often things came about goes by the last one without the names, which is the 20%.
    assert [x["answers"] for x in how["steps"]] == [0, 1, 0, 0, 0] and how["answers"] == 1


@pytest.mark.parametrize(("rounds", "pairs", "says"), [
    (30, [(0.5, 0.7), (0.5, 0.8)], "nearer"), (29, [(0.5, 0.7), (0.5, 0.8)], None),
    (30, [(0.5, 0.3), (0.5, 0.2)], "further"), (30, [(0.5, 0.7), (0.5, 0.3)], None),
])  # fmt: skip
def test_it_is_said_that_something_helped_only_over_many_rounds(four, rounds, pairs, says):
    (at,) = noons(four, 4)
    f = next(x for x in four.read(instant(at)).season.regular if x.remaining)
    end = four.read(four.end).season.fixture(f.id)
    team = f.home if end.result.winner > 0 else f.away
    ask = {"rule": "dealt", "kind": "games", "team": team, "games": [f.id], "least": 1}
    app = dealer(four)
    steps_(app, [pairs[n % 2] for n in range(rounds)], ask=ask, at=at, end=stamp(four.end))
    worth = seen(app, "blind")["how"]["after"][1]["worth"]
    assert worth["rounds"] == rounds and worth["says"] == says


# As it is served, and the page.


def test_it_is_only_where_seasons_are_travelled(four):
    app = Application([four])
    for view in ("blind", "foretell"):
        refused("no season is being travelled here", app.answer, view, app.select({"draws": DRAWS}))
    assert "blind" in FREE and "foretell" not in FREE


def test_older_rounds_are_read_as_they_were(four, tmp_path):
    (at,) = noons(four, 4)
    app = travel(four, at, folder=tmp_path)
    say(app)
    one = app.rounds
    through(app, kind="game", names=False)
    assert [r.answers for r in app.rounds] == [r.answers for r in one]
    assert app.round.id == 1 and seen(app)["step"] == "open"


PAGE = """
const SHELL={watched:false,travels:true,games:{}},document={getElementById(){return null}};let TAKEN=null,ENV={};
const INPUT="",pct0=p=>`${Math.round(100*p)}%`,span_=()=>"",clean=o=>o,asIt={};
const pick=(t,v,l)=>t+l.map(x=>x[1]).join(" "),refusal=()=>"",doing=(t,b)=>{press_.push([t,b]);return `[${t}]`};
{const was=el;el=(t,o,...k)=>Object.assign(was(t,o,...k),{value:o&&o.value})}
const press_=[];async function view(of){if(of==="blind")return BODY;if(FORETOLD)return FORETOLD;throw {refused:"none"}}
"""


def shown(app, folder):
    """What the page says of it, and the steps its buttons would take."""
    html = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("const DEALT=")
    body = relied(html) + html[i : html.index("const BASES_={", i)]
    try:
        foretold = seen(app, "foretell")
    except Unsupported:
        foretold = None
    stubs = STUBS.replace("HERE", json.dumps({"sel": {}}))
    stubs = stubs[: stubs.index("const dialogs=")]
    page = (PAGE.replace("BODY", json.dumps(seen(app, "blind")))
            .replace("FORETOLD", json.dumps(foretold)))  # fmt: skip
    end = """const k=await blinding(),steps=press_.map(([t,b])=>{try{return [t,typeof b==="function"?b():b]}
 catch(x){return [t,x]}});return JSON.stringify({text:text({kids:k.flat(9)}),steps});"""
    told = _script(stubs + page + body + end, folder)
    for wrong in ("undefined", "NaN", "[object", "null"):
        assert wrong not in told["text"], wrong
    return told["text"], dict(told["steps"])


@pytest.mark.parametrize("which", ["four", "soccer_", "cup_"])
def test_the_page_shows_each_stage_of_it(which, four, whole, cup_, tmp_path):
    place = {"four": four, "soccer_": whole, "cup_": cup_}[which]
    app = dealer(place)
    text, steps = shown(app, tmp_path)
    assert "Deal me one" in text and steps["Deal me one"]["do"] == "deal"
    o = deal(app)
    who = "Player A" if which == "cup_" else "Team A"
    for _ in range(9):
        text, steps = shown(app, tmp_path)
        assert (o["names"]["sides"][0] if o["names"] else who) in text
        if not o["names"]:
            hides(text, place)
        if o["over"]:
            break
        if o["stage"] == "who":
            assert "tell you who this is" in text and "say first" in steps[
                "Tell me who it is"]["refused"]  # fmt: skip
            o = tell(app)
            continue
        says = next(k for k in steps if k.startswith("Say it"))
        if o["stage"] == "names":
            assert "remember how it went" in steps[says]["refused"]
        else:
            # It opens on the last chance that was given, and that is what a press sends.
            assert steps[says] == {"do": "guess", "chance": 0.6 if o["said"] else 0.5}
            assert steps["I would rather not say" if o["stage"] != "forecast"
                         else "Just tell me what came of it"] == {"do": "guess"}  # fmt: skip
        more = o["stage"] in o["clues"][:-1]
        assert ("That is my last word" in steps) is more
        o = guess(app, 0.6, **({"remembers": "no"} if o["stage"] == "names" else {}))
    assert "Another one" in text and "The forecast itself" in text
    assert "That is too few to say what any of it is worth to you." in text
    for clue in o["clues"]:
        assert module.CLUES[clue][1:] in text
