"""Where a round's question came from, and whether its days are still what they were: a case that
was picked for how it came out is practice, every day something was said on is checked, and a
season that is not over takes nothing from one that is."""

import json
from dataclasses import replace
from datetime import timedelta

import pytest

pytest.importorskip("numpy")

from test_engine_season_rounds import other
from test_engine_season_travel import DRAWS, four, moved, noons, put_off, say, seen, travel

from statseye.core import canonical, instant, stamp
from statseye.engine.season import reach, record
from statseye.engine.season.settle import ahead
from statseye.engine.season.travel import KNOWN, Traveller, form_of, known, mode
from statseye.engine.season.views import _odds

assert four


def case(place, at, team="corran", what="champion", **more):
    rules = place.records.competition
    return {"sport": place.sport, "competition": place.competition, "season": rules.season,
            "mode": mode(place), "at": at, "team": team, "what": what, **more}  # fmt: skip


def play(app, at, team="corran", what="champion", chance=0.3, **how):
    """One round from a day to the end of the season, with one chance given at the start."""
    app.act({"do": "begin", "at": at})
    app.act({"do": "choose", "team": team, "what": what, "remembers": "no", **how})
    say(app, chance)
    place = next(iter(app.whole.values()))
    app.act({"do": "advance", "to": stamp(place.end)})
    return app.round


# A case is practice.


def test_a_round_of_a_case_is_practice_and_no_part_of_the_record(four, tmp_path):
    (at, later) = noons(four, 4, 9)
    app = Traveller([four], cases=[case(four, at)], folder=tmp_path, warm=False)
    r = play(app, at)
    assert r.case == app.cases[0]["id"] and r.sourced and app.origin(r) == "case"
    assert seen(app)["round"]["origin"] == "case"
    rows, left = record.counted(app)
    assert rows == [] and left["practice"] == 1
    tried, _ = record.counted(app, practice=True)
    assert [(x["round"], x["chance"], x["origin"]) for x in tried] == [(1, 0.3, "case")]
    # Another day, another team or another question is no case, and counts as ever.
    app.act({"do": "leave"})
    for how in (dict(at=later), dict(at=at, team="dunmere"),
                dict(at=at, what="reaches final")):  # fmt: skip
        plain = play(app, **{"at": at, **how})
        assert plain.case is None and plain.sourced and app.origin(plain) == "plain", how
        app.act({"do": "leave"})
    # Those came after the end of the season was seen, so they are left out for that as ever.
    rows, left = record.counted(app)
    assert rows == [] and (left["practice"], left["aided"]) == (1, 3)
    told = app.answer("record", app.select())["data"]["practice"]
    assert (told["answers"], told["rows"][0]["round"], told["rows"][0]["chance"]) == (1, 1, 0.3)
    assert told["score"] == pytest.approx((0.3 - told["rows"][0]["came"]) ** 2)
    # How far news moves somebody is not read from a case either.
    assert [x.id for x in record._tellable(app)] == [2, 3, 4]
    # The same day and question with no case of them here is a round like any other.
    plain = Traveller([four], folder=tmp_path / "plain", warm=False)
    play(plain, at)
    rows, left = record.counted(plain)
    assert [(x["round"], x["origin"]) for x in rows] == [(1, "plain")] and left["practice"] == 0
    body = plain.answer("record", plain.select())["data"]
    assert (body["answers"], body["unsourced"], body["practice"]["answers"]) == (1, 0, 0)


def test_it_stays_a_case_through_another_go_another_program_and_several_people(four, tmp_path):
    (at,) = noons(four, 4)
    given = [case(four, at)]
    app = Traveller([four], cases=given, folder=tmp_path, warm=False)
    app.act({"do": "begin", "at": at})
    app.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
    say(app, 0.3)
    app.act({"do": "reset"})  # Another go from the same day.
    assert app.round.id == 2 and app.round.again == 1 and app.origin(app.round) == "case"
    say(app, 0.6)
    app.act({"do": "advance", "to": stamp(four.end)})
    app.act({"do": "rewind", "to": at})
    assert app.origin(app.round) == "case"
    # Whoever opens what was kept without the cases is told the same: the round says so itself.
    alone = Traveller([four], folder=tmp_path, warm=False)
    assert [alone.origin(r) for r in alone.rounds] == ["case", "case"]
    assert record.counted(alone)[0] == []
    # Several people at one table play one round, and it is a case for each of them.
    table = Traveller([four], cases=given, warm=False)
    table.act({"do": "begin", "at": at})
    table.act({"do": "choose", "team": "corran", "what": "champion", "players": ["Ann", "Ben"],
               "remembers": {"Ann": "no", "Ben": "no"}})  # fmt: skip
    for who in ("Ann", "Ben"):
        table.act({"do": "estimate", "chance": 0.4, "change": "x", "player": who})
    table.act({"do": "advance", "to": stamp(four.end)})
    for who in ("Ann", "Ben"):
        rows, left = record.counted(table, who)
        assert rows == [] and left["practice"] == 1
        assert len(record.counted(table, who, practice=True)[0]) == 1


def test_a_round_kept_before_rounds_said_so_is_a_case_only_where_that_can_be_told(four, tmp_path):
    (at, later) = noons(four, 4, 9)
    app = Traveller([four], cases=[case(four, at)], folder=tmp_path, warm=False)
    play(app, later)
    app.act({"do": "leave"})
    play(app, at)
    # As an earlier version kept them: a choice says nothing of where it came from.
    path = tmp_path / "rounds.jsonl"
    steps = [json.loads(x) for x in path.read_text().splitlines()]
    assert sum("case" in s for s in steps) == 2
    path.write_text("".join(canonical({k: v for k, v in s.items() if k != "case"}) + "\n"
                            for s in steps))  # fmt: skip
    # With the same cases here, the one that is one of them is told by what it asked.
    again = Traveller([four], cases=[case(four, at)], folder=tmp_path, warm=False)
    assert [(r.sourced, again.origin(r)) for r in again.rounds] == [(False, None), (False, "case")]
    rows, left = record.counted(again)
    assert [x["round"] for x in rows] == [1] and left["practice"] == 1
    assert again.answer("record", again.select())["data"]["unsourced"] == 1
    # Without them nothing tells. That is said of what counts, and nothing is thrown away: the
    # second is left out as any round is that came after the end of its season was seen.
    bare = Traveller([four], folder=tmp_path, warm=False)
    assert [bare.origin(r) for r in bare.rounds] == [None, None]
    body = bare.answer("record", bare.select())["data"]
    assert (body["answers"], body["unsourced"], body["practice"]["answers"]) == (1, 1, 0)
    assert (body["left"]["aided"], body["left"]["practice"]) == (1, 0)


def test_a_case_says_what_it_was_picked_from_and_the_forecast_says_whether_it_is_that(four):
    (at,) = noons(four, 4)
    first = Traveller([four], warm=False)
    first.act({"do": "begin", "at": at})
    first.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
    say(first)
    select = lambda app, **how: app.select({"draws": DRAWS, "seed": 42, **how})  # noqa: E731
    told = first.answer("reveal", select(first))["data"]
    assert told["case"] is None
    made = {"code": "c" * 12, "inputs": "i" * 12, "draws": DRAWS, "seed": 42, "scored": "sampled",
            "simulation": told["stops"][0]["simulation"]}  # fmt: skip
    app = Traveller([four], cases=[case(four, at, made=made)], warm=False)
    # Nothing of how it was made is among what is needed to begin.
    (listed,) = seen(app)["cases"]
    assert "made" not in listed and "simulation" not in json.dumps(listed)
    app.act({"do": "begin", "at": at})
    app.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
    say(app)
    same = app.answer("reveal", select(app))["data"]["case"]
    assert same == {"id": app.cases[0]["id"], "made": made, "original": True}
    again = app.answer("reveal", select(app, draws=DRAWS + 50))["data"]["case"]
    assert again["original"] is False and again["made"] == made
    # One that says nothing of how it was made is neither.
    bare = Traveller([four], cases=[case(four, at)], warm=False)
    bare.act({"do": "begin", "at": at})
    bare.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
    say(bare)
    assert bare.answer("reveal", select(bare))["data"]["case"]["original"] is None


def test_a_game_asked_beside_a_question_is_told_by_the_chance_it_was_held_to(four):
    (at,) = noons(four, 4)
    f = ahead(four.read(instant(at)).season, "corran")[0]
    app = Traveller([four], warm=False, patience=None)
    app.act({"do": "begin", "at": at})
    app.act({"do": "choose", "team": f.home, "what": "champion", "remembers": "no", "game": f.id})
    app.act({"do": "skip"})
    for draws in (DRAWS, 2 * DRAWS):
        s = app.select({"draws": draws, "seed": 42})
        held = _odds(app.world(s).future.plan, app.at(instant(at)).fixture(f.id))["home"]
        (stop,) = app.answer("reveal", s)["data"]["challenge"][0]["stops"]
        assert (stop["value"], stop["error"]) == (held, 0.0)


# Every day is checked.


def swapped(four, tmp_path, game="game-04-1"):
    """The league with one result first told the other way round, and put right the day after."""

    def change(fact, value):
        if fact.event_id == game and fact.kind == "result" and fact.revision == 1:
            (a, x), (b, z) = value["score"].items()
            return {"score": {a: z, b: x}}
        return value

    return other(four, tmp_path / "other.sqlite", back=timedelta(0), season="2027", change=change)


def test_a_day_between_the_first_and_the_last_is_checked_as_well(four, tmp_path):
    opening, middle, last = noons(four, 4, 7, 11)
    app = travel(four, opening, folder=tmp_path / "rounds", what="champion", team="corran")
    say(app)
    for day in (middle, last):
        app.act({"do": "advance", "to": day})
        say(app)
    key = app.round.place
    assert sorted(app.round.known) == [opening, middle, last]
    assert all(form_of(x) == KNOWN and x.startswith(f"{KNOWN}:") for x in app.round.known.values())
    changed = swapped(four, tmp_path)
    new = Traveller([changed], folder=tmp_path / "rounds", warm=False)
    assert [app._said(key, d) == new._said(key, d) for d in (opening, middle, last)] == [
        True, False, True]  # fmt: skip
    # It is kept, and nothing is told of it or counted from it.
    assert new.round is None and len(new.rounds) == 1 and new.here(new.rounds[0]) is None
    assert record.counted(new)[1]["elsewhere"] == 1
    # The files it was played on take it up as before.
    same = Traveller([four], folder=tmp_path / "rounds", warm=False)
    assert same.round is not None and same.round.now == instant(last)


def test_a_game_called_off_is_part_of_what_was_known(four, tmp_path):
    place, at, game = moved(four, tmp_path, put_off("cancelled", 60))
    then = instant(at)
    off, on = place.read(then).season, four.read(then).season
    assert off.fixture(game.id).status == "canceled" and on.fixture(game.id).status == "upcoming"
    # By the first names both were one, since neither has a result.
    assert known(off, 1) == known(on, 1) and form_of(known(on, 1)) == 1
    assert known(off) != known(on) and known(on) == known(four.read(then).season)
    # So a round is not gone on with where a game of its day is off in the files that are here.
    app = travel(four, at, folder=tmp_path / "rounds", team="alder-bay")
    say(app)
    assert Traveller([replace(place)], folder=tmp_path / "rounds", warm=False).round is None


def test_a_name_made_by_the_first_rule_is_made_again_as_it_was(four, tmp_path):
    opening, last = noons(four, 4, 7)
    app = travel(four, opening, folder=tmp_path, team="corran")
    say(app)
    app.act({"do": "advance", "to": last})
    path = tmp_path / "rounds.jsonl"
    steps = [json.loads(x) for x in path.read_text().splitlines()]
    old = lambda s: s | {"known": known(four.read(instant(s["at"])).season, 1)}  # noqa: E731
    path.write_text("".join(canonical(old(s) if "known" in s else s) + "\n" for s in steps))
    again = Traveller([four], folder=tmp_path, warm=False)
    assert all(form_of(x) == 1 for x in again.round.known.values())
    assert again.round is not None and again.here(again.round) is not None
    # And one result told otherwise still shows in them.
    assert (
        Traveller([swapped(four, tmp_path, "game-03-1")], folder=tmp_path, warm=False).round is None
    )


# A season that is not over.


def row(season, status="scored", **more):
    return dict(aim="playoffs", sport="basketball", season=season, at=f"{season}-03-01",
                target={"team": "t"}, left=12, owed=0, id=f"{season}-{status}", simulation="s",
                said={"chances": {"yes": 0.1, "no": 0.9}, "score": 0.81, "right": 0.09},
                plain={"score": 0.25}, came="yes", status=status, **more)  # fmt: skip


def test_a_season_that_is_not_over_takes_nothing_from_one_that_is():
    def season(year, rows, early):
        aims = {k: dict(early=0, groups=[]) for k in reach.AIMS}
        aims["playoffs"] = dict(early=early, groups=reach._grouped("playoffs", rows))
        return dict(season=year, aims=aims)

    done, open_ = row("2025"), [row("2026"), row("2026", "open")]
    first, second = season("2025", [done], 0), season("2026", [], 1)
    before = reach._all([done], [first])
    after = reach._all([done, *open_], [first, second])
    assert before["playoffs"]["groups"] and after["playoffs"] == before["playoffs"]
    # The same holds of what is counted, of the misses that are listed, and of the cases.
    assert reach.counted([done, *open_]) == [done]
    assert reach.missed(done) and reach.worst([done, *open_])["playoffs"] == [done]
    # A game is held to its own result, and hangs on no end of a season.
    game = dict(row("2026"), aim="winner", id="g")
    assert reach.counted([game, dict(game, status="open", id="h")]) == [game]
