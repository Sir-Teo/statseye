"""What a round may take up, ask, count and tell: its own season, what is open, and no more than
the people in it can know at the moment its clock stands at."""

import json
from dataclasses import replace
from datetime import timedelta

import pytest

pytest.importorskip("numpy")

from test_engine_season_challenge import all_of, rows, week
from test_engine_season_party import play, says
from test_engine_season_travel import (
    Wall,
    four,
    instant,
    noons,
    real,
    refused,
    say,
    seen,
    soccer,
    stamp,
    travel,
)

from statseye import Fact, Ledger
from statseye.core import Scope, canonical
from statseye.engine.season import challenge, places, settle
from statseye.engine.season import travel as module
from statseye.engine.season.places import exhibit
from statseye.engine.season.record import counted, moves
from statseye.engine.season.timeline import Records
from statseye.engine.season.travel import Clock, Journal, Timed, Traveller, questions

assert four and soccer and real

YEAR = timedelta(days=364)


def other(place, path, *, back=YEAR, season="2026", change=lambda fact, value: value):
    """The same teams a year before, with every game as it went then, or with one that is changed."""
    (source,) = place.records.sources
    scope = Scope(source.scope.sport, source.scope.competition, season)

    def moved(f):
        value = json.loads(f._json) if f._json != "null" else None
        if value and "starts_at" in value:
            value["starts_at"] = stamp(instant(value["starts_at"]) - back)
        when = {k: t and t - back for k in ("published_at", "received_at", "ready_at",
                                            "effective_at") for t in [getattr(f, k)]}  # fmt: skip
        return Fact(scope=scope, event_id=f.event_id, source=f.source, kind=f.kind,
                    revision=f.revision, value=change(f, value), subject=f.subject, basis=f.basis,
                    withdrawn=f.withdrawn, **when)  # fmt: skip

    with Ledger(path) as ledger:
        held = source.ledger.view(source.scope, mode=source.mode).changes(place.end)
        ledger.append([moved(f) for f in held], provenance={})

    def opens():
        mine = place.open()
        (had,) = mine.sources
        return Records(replace(mine.competition, season=season), [
            replace(had, ledger=Ledger(path), scope=scope)])  # fmt: skip

    return replace(place, open=opens, start=place.start - back, end=place.end - back,
                   opening=place.opening and place.opening - back, people={},
                   title=f"{place.title}, {season}")  # fmt: skip


@pytest.fixture(scope="module")
def before(four, tmp_path_factory):
    return other(four, tmp_path_factory.mktemp("before") / "before.sqlite")


def saved(place):
    """The same season as it would be from an archive."""

    def opens():
        mine = place.open()
        return Records(mine.competition, [replace(s, mode="historical") for s in mine.sources])

    return replace(place, open=opens)


def lines(folder):
    return (folder / "rounds.jsonl").read_text().splitlines()


def older(folder, **more):
    """The steps as a version before this one kept them, which did not say of which season."""
    kept = [json.loads(x) for x in lines(folder)]
    for x in kept:
        for k in ("season", "mode", "known", "nothing"):
            x.pop(k, None)
        x.update(more)
    (folder / "rounds.jsonl").write_text("".join(canonical(x) + "\n" for x in kept))
    return lines(folder)


# One season and no other.


def test_a_round_goes_on_in_its_own_season_and_in_no_other(four, before, tmp_path):
    at, later = noons(four, 4, 9)
    app = travel(four, at, team="corran", folder=tmp_path, wall=Wall())
    say(app, 0.7)
    app.act({"do": "advance", "to": later})
    step = app.journal.steps[0]
    assert (step["place"], step["season"], step["mode"]) == (
        ["basketball", "four"], "2027", "recorded")  # fmt: skip
    kept = lines(tmp_path)
    # The same competition a year before. Nothing of the round is taken up, told or scored there.
    app = Traveller([before], folder=tmp_path, warm=False)
    told = seen(app)
    assert app.round is None and told["step"] == "begin" and told["round"] is None
    assert told["elsewhere"] == [{"id": 1, "sport": "basketball", "competition": "four",
                                  "season": "2027", "files": False}]  # fmt: skip
    found, left = counted(app)
    assert found == [] and left["elsewhere"] == 1 and sum(left.values()) == 1
    assert seen(app, "record")["moves"]["things"] == 0 and lines(tmp_path) == kept
    # A round of that year is a round of its own, and nobody has been further on in it.
    (day,) = noons(before, 4)
    app.act({"do": "begin", "at": day})
    app.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
    say(app, 0.2)
    assert app.round.id == 2 and app.round.season[2] == "2026"
    assert app.round.answers[0]["before_results"] and app.round.answers[0]["before_forecast"]
    assert seen(app)["round"]["before"] == [] and lines(tmp_path)[: len(kept)] == kept
    # And each goes on where its own season is opened.
    again = Traveller([four], folder=tmp_path, warm=False)
    assert again.round.id == 1 and again.round.now == instant(later) and again.round.locked
    both = Traveller([four, before], folder=tmp_path, warm=False)
    assert both.round.id == 2 and both.clock.now == instant(day) and seen(both)["elsewhere"] == []


def test_what_came_of_a_round_that_is_over_is_not_read_from_another_year(four, before, tmp_path):
    (at,) = noons(four, 4)
    app = travel(four, at, team="corran", folder=tmp_path, wall=Wall())
    say(app, 0.7)
    app.act({"do": "advance", "to": stamp(four.end)})
    app.act({"do": "leave"})
    ((row,), _) = counted(app)
    assert (row["season"], row["mode"]) == ("2027", "recorded")
    for held, count in ((before, 0), (four, 1)):
        found, left = counted(Traveller([held], folder=tmp_path, warm=False))
        assert (len(found), left["elsewhere"]) == (count, 1 - count)
    # With both here the year decides, though everything else is the same.
    both = Traveller([before, four], folder=tmp_path, warm=False)
    assert counted(both)[0] == [row]


def test_several_years_of_one_competition_are_travelled_side_by_side(four, before):
    app = Traveller([four, before], warm=False)
    assert [p["season"] for p in seen(app)["places"]] == ["2027", "2026"]
    (one,), (two,) = noons(four, 5), noons(before, 5)
    app.act({"do": "begin", "at": two})  # The day says which.
    assert app.round.season[2] == "2026" and app.at(app.clock.now).competition.season == "2026"
    app.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
    old = say(app)
    app.act({"do": "leave"})
    app.act({"do": "begin", "at": one, "season": "2027"})
    assert app.round.season[2] == "2027" and app.at(app.clock.now).competition.season == "2027"
    app.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
    assert old["round"]["before"] == [] and say(app)["round"]["before"] == []
    refused("is here", app.act, {"do": "begin", "at": one, "season": "2025"})
    refused("nothing is on record", app.act, {"do": "begin", "at": one, "season": "2026"})
    refused("given twice", Traveller, [four, four], warm=False)


def test_games_of_two_years_by_one_name_are_two_games(four, before):
    app = Traveller([four, before], warm=False)
    for place in (four, before):
        (at,) = noons(place, 5)
        app.act({"do": "begin", "at": at, "season": place.records.competition.season})
        app.act(
            {"do": "choose", "team": "corran", "what": "champion", "remembers": "no", "week": True}
        )
        all_of(app, 0.6)
        app.act({"do": "advance", "to": stamp(place.end)})
        app.act({"do": "leave"})
    found, left = counted(app)
    one, two = ([x["ask"]["games"] for x in found if x["season"] == s] for s in ("2027", "2026"))
    assert one == two and any(one) and not left["again"]


def test_one_season_from_two_sources_is_two_places_and_one_thing_to_know(four, tmp_path):
    at, later = noons(four, 4, 6)
    app = travel(four, later, folder=tmp_path, team="corran", wall=Wall())
    say(app)
    app.act({"do": "leave"})
    held = saved(four)
    assert (module.mode(held), module.mode(four)) == ("archive", "recorded")
    app = Traveller([four, held], folder=tmp_path, warm=False)
    refused("say of which season", app.act, {"do": "begin", "at": at})
    for how in (module.mode(held), module.mode(four)):
        app.act({"do": "begin", "at": at, "mode": how})
        assert app.round.place[3] == how == app.on[3]
        app.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
        say(app)
        # Whoever saw a later day of it knows it, wherever they saw it.
        assert not app.round.answers[0]["before_results"]
        # Nor is it told what came of that round, which went past this day.
        assert counted(app)[1]["ahead"] == 1
        app.act({"do": "leave"})
    alone = Traveller([held], folder=tmp_path, warm=False)
    assert counted(alone)[1]["elsewhere"] == 2


def test_files_that_say_something_else_of_those_days_are_not_gone_on_with(four, tmp_path):
    at, later = noons(four, 4, 9)
    app = travel(four, at, folder=tmp_path / "rounds", wall=Wall())
    say(app)
    app.act({"do": "advance", "to": later})
    say(app)
    # It was over by the last of the two days and not by the first.
    then, had = app.at(instant(later)), {f.id for f in app.at(instant(at)).settled}
    gone = next(f for f in then.settled if f.id not in had and f.result.home != f.result.away)
    late = next(f for f in four.read(four.end).season.settled if f.starts > instant(later))

    def turned(id):
        def change(fact, value):
            if fact.event_id == id and fact.kind == "result":
                (a, x), (b, y) = value["score"].items()
                return {"score": {a: y, b: x}}
            return value

        return other(four, tmp_path / f"{id}.sqlite".replace(":", "-"), back=timedelta(0),
                     season="2027", change=change)  # fmt: skip

    kept = lines(tmp_path / "rounds")
    app = Traveller([turned(gone.id)], folder=tmp_path / "rounds", warm=False)
    assert app.round is None and counted(app)[1]["elsewhere"] == 1
    assert seen(app)["elsewhere"][0]["files"] is True and lines(tmp_path / "rounds") == kept
    # What they say of later days is not looked at: that is still to come.
    app = Traveller([turned(late.id)], folder=tmp_path / "rounds", warm=False)
    assert app.round is not None and app.round.now == instant(later)


def test_a_round_from_before_rounds_said_so_is_taken_up_only_where_it_is_plain(
    four, before, tmp_path
):
    at, later = noons(four, 4, 9)
    wall = Wall()
    app = week(four, at, team="corran", folder=tmp_path, wall=wall)
    all_of(app)
    app.act({"do": "advance", "to": later})
    assert instant(wall.now) > four.end
    kept = older(tmp_path)
    new = Traveller([four], folder=tmp_path, warm=False)
    assert new.round is not None and new.round.place == ("basketball", "four", "2027", "recorded")
    assert new.round.locked and new.round.now == instant(later) and lines(tmp_path) == kept
    assert Traveller([before], folder=tmp_path, warm=False).round is None
    assert Traveller([before, four], folder=tmp_path, warm=False).round.season[2] == "2027"
    # Two sources have that season, and nothing says which it was played on.
    assert Traveller([four, saved(four)], folder=tmp_path, warm=False).round is None
    # Two seasons have those days.
    near = other(four, tmp_path / "near.sqlite", back=timedelta(days=2), season="2026b")
    assert near.start <= instant(at) and instant(later) <= near.end
    for held in ([four, near], [near, four]):
        app = Traveller(held, folder=tmp_path, warm=False)
        assert app.round is None and seen(app)["elsewhere"][0]["season"] is None
    # It names a game, or a team, that this season does not have.
    path = tmp_path / "rounds.jsonl"
    whole = path.read_text()
    for gone in (new.round.asks[0]["games"][0], "corran"):
        path.write_text(whole.replace(json.dumps(gone), '"another"'))
        assert Traveller([four], folder=tmp_path, warm=False).round is None


def test_a_round_begun_while_the_season_was_on_is_not_guessed_at_and_still_known(four, tmp_path):
    """It may have been of the recorded service or of an archive. What was seen in it was seen."""
    at, later = noons(four, 4, 9)
    app = travel(four, later, folder=tmp_path, team="corran", wall=Wall())
    say(app)
    older(tmp_path, wall=stamp(four.end - timedelta(days=3)))
    # Nobody records a season that is made up, so of that there is nothing to guess.
    assert Traveller([four], folder=tmp_path, warm=False).round is not None
    app = Traveller([replace(four, invented=False)], folder=tmp_path, warm=False)
    assert app.round is None and counted(app)[1]["elsewhere"] == 1
    (gone,) = seen(app)["elsewhere"]
    assert (gone["season"], gone["files"]) == ("2027", False)
    app.act({"do": "begin", "at": at})
    app.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
    say(app)
    assert not app.round.answers[0]["before_results"]


def test_two_windows_do_not_write_over_each_other(four, tmp_path):
    (at,) = noons(four, 4)
    one = travel(four, at, folder=tmp_path)
    two = Traveller([four], folder=tmp_path, warm=False)
    say(one)
    kept = lines(tmp_path)
    refused("something else has written", say, two)
    assert lines(tmp_path) == kept and len(two.journal.steps) == 2
    assert len(Journal(tmp_path).steps) == 3


def test_the_nba_of_one_year_is_not_the_nba_of_another(real, tmp_path):
    """As it was found: the title asked about in 2026 was settled by the champion of 2025."""
    last = places.archived(tmp_path / "last.sqlite", 2025, data=".data/nba", plays=[], who=False)
    folder = tmp_path / "rounds"
    app = travel(real, "2026-02-01", team="1610612744", what="champion", folder=folder)
    say(app, 0.7)
    old = Traveller([last], folder=folder, warm=False)
    assert old.round is None and counted(old) == ([], {**counted(old)[1], "elsewhere": 1})
    older(folder)
    assert Traveller([last], folder=folder, warm=False).round is None
    assert Traveller([real], folder=folder, warm=False).round.now == app.round.now


# Only what is open.


def title(place, at, team, *, more=True, **how):
    """Somebody on the title for a team, with a few more each week."""
    app = Traveller([place], warm=False, **how)
    app.act({"do": "begin", "at": at})
    app.act({"do": "choose", "team": team, "what": "champion", "remembers": "no", "week": more})
    return app


def settled_for(place, team, what="champion", n=1):
    """The first noons at which it is settled for a team."""
    zone = Clock(place.start, place.records.competition.zone).zone
    day, found = place.start.astimezone(zone).date(), []
    while len(found) < n:
        day += timedelta(days=1)
        at = min(module._noon(day, zone), place.end)
        season = Timed(place.open(), Clock(at), place.unset).read(at).season
        if settle.came_about(season, team, what) != "open":
            found.append(at)
    return found


def loser(place):
    """A team that is out before the last day, and the noon at which it is known to be."""
    end = place.read(place.end).season
    teams = [t for t in end.competition.ids if settle.came_about(end, t, "champion") == "no"]
    held = {t: settled_for(place, t)[0] for t in teams}
    team = min(teams, key=lambda t: (held[t], t))
    return team, held[team]


def beaten(place):
    """A team that is out of the running for a title with games of its own left to play: a day on
    which it still could win it, and the same day a week later."""
    for back in range(35, 7, -7):
        day = place.end - timedelta(days=back)
        one, two = (Timed(place.open(), Clock(at), place.unset).read(at).season
                    for at in (day, day + timedelta(days=7)))  # fmt: skip
        for t in one.competition.ids:
            if [settle.came_about(s, t, "champion") for s in (one, two)] == ["open", "no"]:
                if settle.ahead(two, t, 7):
                    return t, day, day + timedelta(days=7)
    raise AssertionError("nobody was out of it with games to play")


def test_no_chance_is_taken_of_what_is_settled_and_the_rest_can_be_answered(soccer):
    team, day, out = beaten(soccer)
    app = title(soccer, stamp(day), team)
    all_of(app, 0.6)
    app.act({"do": "advance", "to": stamp(out)})
    told = seen(app)
    assert rows(told)["main"]["stands"] == "no"
    owed = [a for a in app.round.owed() if rows(told)[a["id"]]["stands"] == "open"]
    assert told["step"] == "estimate" and owed  # There are other things to be asked of.
    also = [{"ask": a["id"], "chance": 0.4, "basis": ["form"]} for a in owed]
    steps = len(app.journal.steps)
    for given in ({"chance": 0.0}, {"chance": 1.0}, {"low": 0.0, "high": 0.1}):
        refused("the question is settled: it can no longer be", app.act,
                {"do": "estimate", **given, "change": "x", "also": also})  # fmt: skip
    refused("Give a chance for each, or pass", app.act, {"do": "estimate"})
    assert len(app.journal.steps) == steps
    told = app.act({"do": "estimate", "also": also})["data"]
    assert told["step"] == "open" and told["round"]["answers"][-1]["skipped"]
    main = rows(told)["main"]
    assert [s["chance"] for s in main["said"]] == [0.6, None] and main["score"]["low"] == 0.36
    assert all(rows(told)[a["id"]]["said"][0]["chance"] == 0.4 for a in owed)
    # At the very end there is nothing to ask, so nobody has to say that they would rather not.
    end = app.act({"do": "advance", "to": stamp(soccer.end)})["data"]
    assert end["step"] == "open" and end["clock"]["over"]


def late(folder, place, who=()):
    """Rounds as an older version kept them, with a chance given of what could be seen."""
    team, out = loser(place)
    early = stamp(out - timedelta(days=3))
    app = Traveller([place], folder=folder, warm=False, wall=Wall())
    app.act({"do": "begin", "at": early})
    names = {"players": list(who)} if who else {}
    app.act({"do": "choose", "team": team, "what": "champion", **names,
             "remembers": dict.fromkeys(who, "no") if who else "no"})  # fmt: skip
    return app, out


def add(app, do, **more):
    app.journal.add({"do": do, "wall": app.wall().isoformat(), "round": app.round.id, **more})
    app._set()


def test_a_chance_given_of_what_could_be_seen_is_kept_and_never_counted(four, tmp_path):
    app, out = late(tmp_path, four)
    app.act({"do": "skip"})
    add(app, "advance", at=stamp(out), by="to", why=None)
    add(app, "estimate", chance=0.0, change="I have seen it", why=None, basis=[])
    older(tmp_path)
    app = Traveller([four], folder=tmp_path, warm=False)
    for _ in range(2):
        told, (found, left) = seen(app), counted(app)
        (main,) = told["challenge"]["rows"]
        assert [(s["chance"], s["late"]) for s in main["said"]] == [(None, False), (0.0, True)]
        tally = told["challenge"]["tally"]
        assert main["stands"] == "no" and main["score"] is None and tally["score"] is None
        assert (tally["counted"], tally["aided"], tally["late"]) == (0, 0, 1)
        assert found == [] and (left["late"], left["aided"]) == (1, 0)
        refused("you gave no answer", app.act, {"do": "mark", "ask": "main", "held": "yes"})
        if app.round.now < four.end:
            app.act({"do": "advance", "to": stamp(four.end)})


def test_the_forecast_from_before_it_was_settled_still_counts(four, tmp_path):
    app, out = late(tmp_path, four)
    say(app, 0.4)
    add(app, "advance", at=stamp(out), by="to", why=None)
    add(app, "estimate", chance=0.0, change=None, why=None, basis=[])
    add(app, "advance", at=stamp(four.end), by="to", why=None)
    ((row,), left) = counted(app)
    assert row["chance"] == 0.4 and row["score"]["low"] == pytest.approx(0.16) and not left["late"]
    assert rows(seen(app))["main"]["score"]["low"] == pytest.approx(0.16)


def test_nobody_is_nearer_for_having_seen_it(four, tmp_path):
    app, out = late(tmp_path, four, ("Ana", "Ben"))
    app.act({"do": "skip", "player": "Ana"})
    app.act({"do": "skip", "player": "Ben"})
    add(app, "advance", at=stamp(out), by="to", why=None)
    for who, chance in (("Ana", 0.0), ("Ben", 0.5)):
        add(app, "estimate", player=who, chance=chance, change="x", why=None, basis=[])
    told = seen(app)["challenge"]
    assert told["party"]["things"] == 0 and told["party"]["widest"] is None
    assert told["rows"][0]["by"] == {w: {"mark": None, "score": None} for w in ("Ana", "Ben")}
    assert [told["tallies"][w]["late"] for w in ("Ana", "Ben")] == [1, 1]
    assert [counted(app, w)[1]["late"] for w in ("Ana", "Ben")] == [1, 1]


@pytest.mark.parametrize("sport", ["four", "soccer"])
def test_nothing_is_asked_that_is_settled_already(sport, request):
    place, skipped, gone = request.getfixturevalue(sport), 0, 0
    rules = place.records.competition
    span = (place.end - place.start).days
    for day in range(
        span - 24 if sport == "four" else span - 30, span, 1 if sport == "four" else 5
    ):
        season = Timed(place.open(), Clock(at := place.start + timedelta(days=day)),
                       place.unset).read(at).season  # fmt: skip
        share = {t: challenge.share(row) for t, row in season.table().items()}
        near = next(iter(rules.groups(rules.ranking.level).values()))
        for what in [q["what"] for q in questions(rules)]:
            stands = {t: settle.came_about(season, t, what) for t in near}
            for team in [t for t in near if stands[t] == "open"]:
                asked = challenge.asks(season, team, what, opening=True)
                assert all(challenge.stands(a, season) == "open" for a in asked)
                rival = [a["team"] for a in asked if a["rule"] == "rival"]
                others = [t for t in near if t != team]
                left = [t for t in others if stands[t] == "open"]
                nearest = min(others, key=lambda t: round(abs(share[t] - share[team]), 12))
                skipped += stands[nearest] != "open" and bool(left)
                gone += not left
                assert len(rival) == bool(left)
                far = {t: round(abs(share[t] - share[team]), 12) for t in left}
                assert not left or far[rival[0]] == min(far.values())
    assert skipped if sport == "soccer" else skipped + gone  # It did come up.


def test_a_rival_that_was_out_when_it_was_picked_holds_nobody_up(four, tmp_path):
    """A version before this one asked of the nearest team whether or not it was out."""
    team, out = loser(four)
    end = four.read(four.end).season
    mine = next(t for t in end.competition.ids if settle.came_about(end, t, "champion") == "yes")
    app = title(four, stamp(out), mine, folder=tmp_path, wall=Wall())
    path = tmp_path / "rounds.jsonl"
    kept = [json.loads(x) for x in lines(tmp_path)]
    kept[1]["asks"] = [a for a in kept[1]["asks"] if a["rule"] != "rival"] + [
        {"rule": "rival", "kind": "season", "team": team, "what": "champion", "games": []}]  # fmt: skip
    path.write_text("".join(canonical(x) + "\n" for x in kept))
    app = Traveller([four], folder=tmp_path, warm=False)
    rival = app.round.asks[-1]["id"]
    asked = {x["id"]: (x["pending"], x["stands"]) for x in seen(app)["challenge"]["rows"]}
    assert asked.pop(rival) == (False, "no") and asked.pop("main") == (False, "open")
    assert all(x == (True, "open") for x in asked.values())
    also = [{"ask": id, "chance": 0.3, "basis": ["form"]} for id in asked]
    # A chance of it that was taken then is marked, though it was given as soon as it was asked.
    said = {"do": "estimate", "wall": kept[0]["wall"], "round": 1, "chance": 0.5, "change": "x",
            "n": 3, "also": [*also, {"ask": rival, "chance": 0.0, "basis": ["form"]}]}  # fmt: skip
    path.write_text("".join(canonical(x) + "\n" for x in [*kept, said]))
    old = Traveller([four], folder=tmp_path, warm=False)
    (gave,) = rows(seen(old))[rival]["said"]
    assert gave["late"] and seen(old)["challenge"]["tally"]["late"] == 1
    assert counted(old)[1]["late"] == 1 and rival not in [
        x["ask"].get("id") for x in counted(old)[0]
    ]
    # To pass it was no answer, so nothing of it came too late.
    said["also"][-1] = {"ask": rival, "passed": True}
    path.write_text("".join(canonical(x) + "\n" for x in [*kept, said]))
    old = Traveller([four], folder=tmp_path, warm=False)
    assert not rows(seen(old))[rival]["said"][0]["late"] and counted(old)[1]["late"] == 0
    path.write_text("".join(canonical(x) + "\n" for x in kept))
    refused("settled already", app.act, {"do": "estimate", "chance": 0.5, "change": "x", "also": [
        *also, {"ask": rival, "chance": 0.0, "basis": ["form"]}]})  # fmt: skip
    app.act({"do": "estimate", "chance": 0.5, "change": "x", "also": also})
    assert app.round.step == "open"
    app.act({"do": "reset"})
    assert rival not in [a["id"] for a in app.round.asks] and "rival" not in [
        a["rule"] for a in app.round.asks]  # fmt: skip


def test_the_nbas_play_in_leaves_a_rival_who_is_still_in_it(real):
    """As it was found: Charlotte were in it at noon on April 15, 2026, and Miami were out."""
    app = travel(real)
    app.act({"do": "begin", "at": "2026-04-15"})
    app.act({"do": "choose", "team": "1610612766", "what": "champion", "remembers": "no",
             "week": True})  # fmt: skip
    told = all_of(app, 0.3)
    (rival,) = [x for x in told["challenge"]["rows"] if x["ask"]["rule"] == "rival"]
    assert rival["stands"] == "open" and rival["ask"]["team"] != "1610612748"


# No more than they can know.


SECRET = "what nobody else is to read yet"


def test_a_day_that_somebody_did_not_answer_stays_closed_for_good(four, tmp_path):
    at, two, three = noons(four, 4, 5, 11)
    app = play(four, at, week=True, folder=tmp_path)
    for who in ("Ana", "Ben"):
        says(app, who)
    app.act({"do": "advance", "to": two})
    says(app, "Ana", 0.371, why=SECRET)
    app.act({"do": "rewind"})
    app.act({"do": "advance", "to": three})
    says(app, "Ana", 0.6)
    app.act({"do": "skip", "player": "Ben"})  # To decline is an answer.

    def closed(app, stands):
        told = seen(app)
        assert (told["step"], told["round"]["waiting"]) == ("open", [])
        texts = [told, *(seen(app, "record", player=w) for w in ("Ana", "Ben")), app.act(
            {"do": "check", "games": 1, "least": 1})["data"]]  # fmt: skip
        assert not any(x in json.dumps(texts) for x in (SECRET, "0.371"))
        assert [(a["at"], a["player"]) for a in told["round"]["answers"]] == stands
        assert counted(app, "Ana")[1]["sealed"] == 1 + len(
            {s["ask"] for s in app.round.said if s["why"] == SECRET})  # fmt: skip

    stands = [(at, "Ana"), (at, "Ben"), (three, "Ana"), (three, "Ben")]
    closed(app, stands)
    closed(Traveller([four], folder=tmp_path, warm=False), stands)
    # Once Ben has said something of that day too, it is told, and only then.
    app = Traveller([four], folder=tmp_path, warm=False)
    app.act({"do": "rewind", "to": two})
    assert SECRET not in json.dumps(seen(app))
    told = app.act({"do": "estimate", "player": "Ben", "chance": 0.5, "change": "x"})["data"]
    assert SECRET in json.dumps(told) and not app.round.answers[-1]["before_forecast"]


def test_gone_back_nothing_is_told_of_what_was_said_later(four, tmp_path):
    at, two, three = noons(four, 4, 11, 18)
    app = play(four, at, folder=tmp_path)
    for who in ("Ana", "Ben"):
        says(app, who, 0.5)
    app.act({"do": "advance", "to": two})
    for who in ("Ana", "Ben"):
        says(app, who, 0.613, why=SECRET)
    app.act({"do": "check", "games": 1, "least": 1})
    over = next(x["id"] for x in seen(app)["challenge"]["rows"] if x["stands"] in ("yes", "no"))
    whole = seen(app)
    app.act({"do": "advance", "to": three})
    app.act({"do": "mark", "ask": over, "held": "partly", "player": "Ana"})
    for _ in range(2):
        app = Traveller([four], folder=tmp_path, warm=False)  # And from its steps alone.
        if app.round.now < instant(three):
            app.act({"do": "advance", "to": three})
        assert rows(seen(app))[over]["by"]["Ana"]["mark"] == "partly"
        back = app.act({"do": "rewind", "to": two})["data"]
        # It was settled by then. What she thought of it came later.
        assert rows(back)[over]["by"]["Ana"]["mark"] is None
        assert all(back["round"][k] == whole["round"][k] for k in ("answers", "stops"))
        assert back["round"]["moves"][:1] == whole["round"]["moves"]
        assert back["checks"] == whole["checks"]
        told = app.act({"do": "rewind", "to": at})["data"]
        assert not any(x in json.dumps(told) for x in (SECRET, "0.613", three))
        assert {a["at"] for a in told["round"]["answers"]} == {at} == set(told["round"]["stops"])
        assert told["checks"] == told["round"]["moves"] == [] and told["round"]["open"] == at
    # The steps themselves are all there.
    assert SECRET in "".join(lines(tmp_path))


def test_others_are_not_told_what_was_said_in_another_round(four):
    early, late_ = noons(four, 4, 11)
    app = play(four, late_, week=False)
    for who in ("Ana", "Ben"):
        says(app, who, 0.613, why=SECRET)
    app.act({"do": "leave"})

    def told(names, at, skip=True):
        app.act({"do": "begin", "at": at})
        how = {"players": list(names), "remembers": dict.fromkeys(names, "no")} if names else {
            "remembers": "no"}  # fmt: skip
        app.act({"do": "choose", "team": "corran", "what": "champion", **how})
        first = seen(app)
        for who in names or (None,):
            app.act({"do": "skip", **({"player": who} if who else {})})
        texts = json.dumps(first), json.dumps(seen(app))
        before = seen(app)["round"]["before"]
        app.act({"do": "leave"})
        return [SECRET in x or "0.613" in x for x in texts], {
            b["id"]: len(b["answers"]) for b in before}  # fmt: skip

    # Neither others, nor one of them with somebody else, nor somebody alone, whoever that is.
    for names in (("Cy", "Dan"), ("Ana", "Cy"), ()):
        for at in (early, late_):
            hidden, before = told(names, at)
            assert hidden == [False, False] and 1 not in before
    # The same two are, once they have answered, and no further than they have come.
    assert told(("Ben", "Ana"), early) == ([False, False], {1: 0})
    hidden, before = told(("Ben", "Ana"), late_)
    assert hidden == [False, True] and before[1] == 2


def test_what_one_said_in_an_earlier_round_is_told_day_by_day(four):
    at, two, three = noons(four, 4, 11, 18)
    app = travel(four, at, team="corran")
    for day, chance in ((at, 0.11), (two, 0.22), (three, 0.33)):
        if day != at:
            app.act({"do": "advance", "to": day})
        say(app, chance)
    app.act({"do": "reset"})

    def told():
        (one,) = seen(app)["round"]["before"] or [{"answers": []}]
        return [a["chance"] for a in one["answers"]]

    assert told() == []
    say(app, 0.5)
    assert told() == [0.11]
    app.act({"do": "advance", "to": two})
    assert told() == [0.11]  # Not of this day yet.
    say(app, 0.5)
    assert told() == [0.11, 0.22]
    app.act({"do": "rewind"})
    assert told() == [0.11]  # And gone back, no more than there was to know.


def test_how_far_news_moved_somebody_goes_by_the_clock_and_ends_at_what_came(four, tmp_path):
    app, out = late(tmp_path, four)
    say(app, 0.3)
    day = stamp(app.round.now + timedelta(days=1))
    app.act({"do": "advance", "to": day})
    say(app, 0.4)
    assert seen(app, "record")["moves"]["things"] == 1
    made = app.rounds * 10
    told = moves(made, app.whole, None, app)
    assert told["moved"] == pytest.approx(0.01) and told["doubt"] == pytest.approx(0.21 - 0.24)
    app.act({"do": "rewind"})
    assert seen(app, "record")["moves"]["things"] == 0  # The second answer is not there yet.
    app.act({"do": "advance", "to": day})
    app.act({"do": "advance", "to": stamp(four.end)})
    # It can no longer be, so the last step is from 40% to nothing.
    told = moves(app.rounds * 10, app.whole, None, app)
    assert told["moved"] == pytest.approx(0.01 + 0.16) and told["doubt"] == pytest.approx(0.21)
    # A chance of it that was given once it could be seen is no step of anybody's.
    add(app, "estimate", chance=1.0, change=None, why=None, basis=[])
    assert moves(app.rounds * 10, app.whole, None, app) == told


def test_the_draw_of_tennis_keeps_to_it_too(tmp_path):
    """Where most are out soon: whoever is out is asked nothing more, and nobody is waited for."""
    place = exhibit(tmp_path / "tennis.sqlite", "tennis")
    team, out = loser(place)
    app = title(place, stamp(out - timedelta(days=1)), team)
    all_of(app)
    told = app.act({"do": "advance", "to": stamp(out)})["data"]
    assert rows(told)["main"]["stands"] == "no"
    assert told["step"] == "open" or any(x["pending"] for x in told["challenge"]["rows"])
