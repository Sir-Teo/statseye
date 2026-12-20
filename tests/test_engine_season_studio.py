"""Several things different in a season at once: each by itself, all of them, and a way through the
knockout rounds that is looked up and not made to happen."""

import json
import re
from datetime import timedelta
from math import sqrt
from pathlib import Path

import pytest

pytest.importorskip("numpy")

import numpy as np
from test_engine_season_edition import _script

from statseye.core import stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import studio as module
from statseye.engine.season import synthetic, views
from statseye.engine.season.__main__ import main
from statseye.engine.season.application import Application
from statseye.engine.season.ask import World as Asked
from statseye.engine.season.ask import ask
from statseye.engine.season.change import replay
from statseye.engine.season.phrases import event as said
from statseye.engine.season.places import invented
from statseye.engine.season.providers import MISSING, Goals, Matchup, Matrix, Strengths
from statseye.engine.season.server import respond
from statseye.engine.season.workspace import MOST, Scenario, Workspace, _value

DRAWS = 600
EARLY = "2026-11-03T18:00:00Z"
NIGHT = "2026-11-18T00:35:00Z"
"""Two semifinals are on."""
HTML = (Path(module.__file__).parent / "application.html").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    folder = tmp_path_factory.mktemp("studio")
    return Application(invented(folder, ("basketball", "soccer", "tennis", "football")))


def game(home, away, out=None, **more):
    missing = {t: tuple(held) for t, held in (out or {}).items()}
    return Matchup(home, away, "regular", missing=missing, **more)


def pick(app, sport="basketball", cutoff=EARLY, draws=DRAWS, **more):
    """A moment with games to come. Halfway through a sport's own season but for basketball."""
    if sport != "basketball":
        place = next(p for p in app.places.values() if p.sport == sport)
        cutoff = stamp(place.start + (place.end - place.start) * {"soccer": 0.5}.get(sport, 0))
    return app.select({"sport": sport, "cutoff": cutoff, "draws": draws, **more})


def studio(app, s, **asked):
    return app.answer("studio", s, **asked)["data"]


def left(app, s):
    """The games to come, the soonest first."""
    return app.world(s).season.remaining


def five(app, s):
    """Five changes of every kind a table has: a result, a game moved, one called off, somebody
    out and somebody back."""
    a, b, c = left(app, s)[:3]
    return {
        "force": {a.id: {"winner": a.away}},
        "move": {b.id: stamp(b.starts + timedelta(days=1))},
        "cancel": [c.id],
        "out": {"zed": {"team": "corran", "games": 2, "worth": 7.5},
                "ann": {"team": "dunmere", "games": None, "worth": -6}},
    }  # fmt: skip


# What somebody is worth.


def test_a_team_without_somebody_is_as_much_worse_as_was_said():
    ratings = {"a": 4.0, "b": -1.0, "c": 0.5}
    made = lambda r: Strengths(r, sd=11, home=2.5)  # noqa: E731
    plain = made(ratings)
    told = plain.without({"p": 5.0, "q": -2.0})
    worse, better = made({**ratings, "a": -1.0}), made({**ratings, "b": 1.0})
    for where in ({"neutral": False}, {"neutral": True}):
        one = told.law(game("a", "b", {"a": ["p"]}, **where))
        assert np.allclose(one.chance, worse.law(game("a", "b", **where)).chance, atol=1e-12)
        two = told.law(game("a", "b", {"b": ["q"]}, **where))
        assert np.allclose(two.chance, better.law(game("a", "b", **where)).chance, atol=1e-12)
        none = told.law(game("a", "b", **where))
        assert np.array_equal(none.chance, plain.law(game("a", "b", **where)).chance)
    assert MISSING in told.handles and plain.players in (None, {})  # The first is as it was.


def test_goals_are_taken_from_what_a_team_scores():
    plain = Goals({"a": 1.2, "b": 0.9}, {"a": 0.8, "b": 1.1}, base=1.3, home=1.2)
    told = plain.without({"p": 0.5})
    out = {"a": ["p"]}
    home, away = plain.rates(game("a", "b"))
    less, same = told.rates(game("a", "b", out))
    assert same == away and less < home
    # Half a goal a game against an average side, home and away alike, in the middle of the two.
    even = Goals({"a": 1.2, "b": 1.0}, {"a": 0.8, "b": 1.0}, base=1.3, home=1.2)
    short = even.without({"p": 0.5})
    lost = [even.rates(game("a", "b"))[0] - short.rates(game("a", "b", out))[0],
            even.rates(game("b", "a"))[1] - short.rates(game("b", "a", out))[1]]  # fmt: skip
    assert sum(lost) / 2 == pytest.approx(0.5)
    with pytest.raises(Unsupported, match="a would score nothing at all without so much"):
        plain.without({"p": 5}).rates(game("a", "b", out))


def test_chances_that_come_from_possessions_move_by_the_points_said(app):
    """The invented league's chances follow from its possessions, so the margin is checked there."""
    s = pick(app)
    plain = app.world(s).before.plan.provider
    assert plain.unit == "points"
    told = plain.without({"p": 6.0, "q": -6.0})
    mean = lambda law: float(law.chance @ law.margin)  # noqa: E731
    match = game("corran", "dunmere")
    base = mean(plain.law(match))
    for player, side, way in (("p", "corran", -1), ("q", "corran", 1), ("p", "dunmere", 1)):
        out = game("corran", "dunmere", {side: [player]})
        assert mean(told.law(out)) - base == pytest.approx(6 * way, abs=0.35)
        # And its possessions are those of the same law.
        assert np.allclose(told.policy(out).law().chance, told.law(out).chance)
    assert np.array_equal(told.law(match).chance, plain.law(match).chance)
    with pytest.raises(Unsupported, match="corran would be worse by more than a side can be here"):
        plain.without({"p": 300.0}).law(game("corran", "dunmere", {"corran": ["p"]}))


def test_nearly_the_same_chances_miss_the_same_players(app):
    """What plays many seasons with ratings of their own goes by games to the nearest of a few."""
    plain = app.world(pick(app)).before.plan.provider
    near = plain.without({"p": 8.0}).near()
    out = game("corran", "dunmere", {"corran": ["p"]})
    full, short = near.law(game("corran", "dunmere")), near.law(out)
    assert short.wins() < full.wins() - 0.1
    assert near.law(game("corran", "dunmere")).wins() == full.wins() == plain.near().law(
        game("corran", "dunmere")).wins()  # fmt: skip


def test_a_provider_is_named_as_before_until_it_is_told_of_somebody(app):
    for sport in ("basketball", "soccer"):
        plain = app.world(pick(app, sport)).before.plan.provider
        assert "players" not in plain.to_dict() and "points" not in plain.to_dict()
        assert plain.without({"p": 1}).to_dict()["players"] == {"p": 1.0}


def test_where_nobody_can_be_missing_it_is_refused_and_why_is_said():
    matrix = Matrix({("a", "b"): 0.5, ("b", "a"): 0.5})
    with pytest.raises(Unsupported, match="has no place for what somebody is worth to a team"):
        matrix.without({"p": 1})
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ValueError, match="what somebody is worth is a number"):
            Strengths({"a": 0.0}, sd=11, home=2).without({"p": bad})
    told = Strengths({"a": 0.0, "b": 0.0}, sd=11, home=2).without({"p": 1})
    with pytest.raises(Unsupported, match="nothing says what|without"):
        told.law(game("a", "b", {"a": ["other"]}))


# What a scenario can have in it.


@pytest.mark.parametrize("worth", [0, True, "6", MOST + 1, -MOST - 1, float("nan"), float("inf")])
def test_what_somebody_is_worth_is_a_number_that_can_be(worth):
    with pytest.raises(ValueError, match="what somebody is worth a game is a number"):
        Scenario(out={"p": {"team": "a", "games": None, "worth": worth}})


def test_a_scenario_without_it_is_named_as_it_always_was():
    plain = Scenario(out={"p": {"team": "a", "games": 3}})
    assert plain.to_dict()["out"] == {"p": {"team": "a", "games": 3}}
    told = Scenario(out={"p": {"team": "a", "games": 3, "worth": 4}})
    assert told.id != plain.id and told == Scenario.from_dict(told.to_dict())
    assert told.id == Scenario(out={"p": {"team": "a", "games": 3, "worth": 4.0}}).id
    provider = Strengths({"a": 1.0}, sd=11, home=2)
    assert plain.chances(provider) is provider and told.chances(provider).players == {"p": 4.0}


def test_nobody_is_worth_anything_who_is_not_out(app):
    season = app.world(pick(app)).season
    with pytest.raises(ValueError, match="zed is worth something and not out"):
        Scenario.of(season, unavailable={"ann": "corran"}, worth={"ann": 2, "zed": 1})


def test_each_change_alone_is_in_the_order_it_is_told_in(app):
    s = pick(app)
    season = app.world(s).season
    whole = Scenario.from_dict(
        app.select({**s.to_dict(), "scenario": five(app, s)}).scenario.to_dict()
    )
    alone = whole.alone()
    assert [k for k, _, _ in alone] == ["force", "move", "cancel", "out", "out"]
    assert [one.says(season)[0] for _, _, one in alone] == list(whole.says(season))
    first, *rest = (one for _, _, one in alone)
    assert first.combined(*rest) == whole
    assert [x for x in whole.says(season, {"zed": "Zed Orr"}) if "Zed" in x] == [
        "Zed Orr of Corran is out for 2 games, taken to be worth 7.5 a game"]  # fmt: skip
    assert "ann of Dunmere is back for all that is left, taken to be worth 6 a game" in whole.says(
        season
    )


def test_somebody_is_missed_for_as_many_games_as_was_said_and_no_more(app):
    s = pick(app)
    games = [f for f in left(app, s) if "corran" in f.sides]
    assert len(games) > 3
    put = {"out": {"zed": {"team": "corran", "games": 2, "worth": 9}}}
    world = app.world(app.select({**s.to_dict(), "scenario": put}))

    def wins(future, f):
        return _value(future, Asked(future=future) and _beats(future, f.id))

    for n, f in enumerate(games):
        was, now = (wins(x, f) for x in (world.before, world.after))
        assert (now < was) if n < 2 else now == was


def _beats(future, id, team="corran"):
    from statseye.engine.season.ask import event

    return event(Asked(future=future), f"beats({json.dumps(team)}, {json.dumps(id)})")[1]


def test_it_is_the_same_season_in_every_place_it_can_be_put_in(app, tmp_path):
    """The application, a question in words, a workspace and the engine itself."""
    s = pick(app, scenario={"out": {"zed": {"team": "corran", "games": None, "worth": 8}}})
    world = app.world(s)
    own = replay(world.before, s.scenario.apply(world.before.season),
                 provider=world.before.plan.provider.without({"zed": 8}))  # fmt: skip
    assert own.id == world.after.id
    title = lambda f: f.probability(f.team("corran").champion)  # noqa: E731
    assert title(own) < title(world.before)
    told = Asked(future=world.before).changed(s.scenario)
    assert told.id == own.id
    season = synthetic.four(7)
    work = Workspace.start(tmp_path / "work", season)
    work.save("without", out_ := Scenario(out={"zed": {"team": season.competition.ids[0],
                                                      "games": None, "worth": 8}}))  # fmt: skip
    body = work.run("without", draws=DRAWS)
    first = season.competition.ids[0]
    assert body["teams"][first]["champion"]["change"] < 0
    plain = season.simulate(DRAWS, seed=42)
    again = replay(plain, out_.apply(season), provider=plain.plan.provider.without({"zed": 8}))
    assert body["teams"][first]["champion"]["value"] == title_(again, first)


def title_(future, team):
    return _value(future, future.team(team).champion)


# The studio.


def test_each_by_itself_is_what_it_is_alone_and_all_are_the_season_every_view_has(app):
    s = pick(app)
    put = five(app, s)
    all_ = app.select({**s.to_dict(), "scenario": put})
    body = studio(app, all_, team="corran")
    assert [x["kind"] for x in body["put"]] == ["force", "move", "cancel", "out", "out"]
    assert body["apart"] and body["clash"] is None and not any(x["clash"] for x in body["put"])
    shell = app.answer("shell", all_)["data"]
    assert shell["put"] == [[x["kind"], x["id"]] for x in body["put"]]
    assert shell["scenario"] == [x["says"] for x in body["put"]]
    world = app.world(all_)
    sole = [app.world(app.select({**s.to_dict(), "scenario": one.to_dict()})).after
            for _, _, one in all_.scenario.alone()]  # fmt: skip
    for row in body["rows"]:
        ask_ = module.asked(world.before, "corran")[row["what"]]
        now, parts = _value(world.before, ask_), row["parts"]
        assert row["now"] == now and row["with"]["value"] == _value(world.after, ask_)
        assert parts["alone"] == [_value(f, ask_) - now for f in sole]
        for f, change, sure in zip(sole, parts["alone"], parts["sure"], strict=True):
            error = _pulled(f, world.before, ask_)
            assert sure == (abs(change) > 3 * error + 1e-12)
        assert parts["together"] == row["with"]["value"] - now == row["with"]["change"]
        assert parts["beyond"] == pytest.approx(parts["together"] - sum(parts["alone"]))
        # The error of it, from what each simulated season does in all of them.
        each = [_holds(f, ask_) for f in (world.after, world.before, *sole)]
        pull = each[0] - each[1] - sum(x - each[1] for x in each[2:])
        # A game called off can leave two teams level for good, and such a season says nothing.
        pull = pull[~np.any([f._unknown(ask_.needs) for f in (world.after, *sole)], axis=0)]
        assert parts["error"] == pytest.approx(pull.std() / sqrt(DRAWS), rel=0.01, abs=1e-9)
        assert parts["clear"] == (abs(parts["beyond"]) > 3 * parts["error"] + 1e-12)
    assert {r["what"] for r in body["rows"]} >= {"wins", "champion", "reaches final"}
    told = app.answer("tournament", all_)["data"]["reach"]["corran"]
    assert told["champion"] == _row(body, "champion")["with"]["value"]


def test_it_is_told_of_the_likeliest_and_of_the_others_that_move(app):
    s = pick(app, draws=2000)
    title = lambda f, t: _value(f, f.team(t).champion)  # noqa: E731
    before = app.world(s).before
    ids = before.competition.ids
    body = studio(app, s)
    assert title(before, body["team"]) == max(title(before, t) for t in ids)
    assert body["main"] == "champion" and body["others"] == []
    # A little that moves nobody clearly, and a lot that does.
    for worth, some in ((0.1, False), (12, True)):
        put = {"out": {"zed": {"team": body["team"], "games": None, "worth": worth}}}
        one = app.select({**s.to_dict(), "scenario": put})
        told, after = studio(app, one, team=body["team"])["others"], app.world(one).after
        assert bool(told) is some
        for x in told:
            assert x["team"] != body["team"] and x["clear"]
            assert (x["now"], x["value"]) == (title(before, x["team"]), title(after, x["team"]))
        moved = {t for t in ids if t != body["team"]
                 and abs(title(after, t) - title(before, t)) > 3 * _pulled(
                     after, before, before.team(t).champion) + 1e-12}  # fmt: skip
        assert {x["team"] for x in told} == moved
        assert [abs(x["change"]) for x in told] == sorted(
            (abs(x["change"]) for x in told), reverse=True
        )


def _pulled(one, other, ask_):
    return sqrt(float(((one._pulls(ask_) - other._pulls(ask_)) ** 2).sum()))


def _holds(future, ask_):
    from statseye.engine.query import Event

    return np.asarray(ask_.holds(future.columns) if isinstance(ask_, Event)
                      else ask_.values(future.columns), float)  # fmt: skip


def _row(body, what):
    return next(r for r in body["rows"] if r["what"] == what)


def test_nothing_is_set_apart_where_there_is_one_change_or_too_many(app):
    s = pick(app)
    games = left(app, s)
    assert not studio(app, s)["apart"]
    one = studio(app, app.select({**s.to_dict(), "scenario": {"cancel": [games[0].id]}}))
    assert not one["apart"] and one["most"] is None and one["rows"][0]["with"]
    many = {"cancel": [f.id for f in games[: module.MOST + 1]]}
    body = studio(app, app.select({**s.to_dict(), "scenario": many}))
    assert not body["apart"] and body["most"] == module.MOST and body["rows"][0]["with"]
    many["cancel"].pop()
    body = studio(app, app.select({**s.to_dict(), "scenario": many}))
    assert body["apart"] and body["most"] is None


def test_changes_that_do_not_go_together_say_so_and_nothing_is_made_of_them(app):
    s = pick(app)
    first = left(app, s)[0]
    put = {"out": {"zed": {"team": "corran", "games": None, "worth": 6},
                   "new": {"team": "corran", "games": None}}}  # fmt: skip
    body = studio(app, app.select({**s.to_dict(), "scenario": put}), team="corran")
    assert "new" in body["clash"] and not body["apart"]
    assert [bool(x["clash"]) for x in body["put"]] == [True, False]
    assert all(r["with"] is None and r["now"] is not None for r in body["rows"])
    assert body["others"] == []
    # Read back at a moment when the game is over, it is a scenario of that moment no more.
    later = app.select({**pick(app, cutoff=NIGHT).to_dict(),
                        "scenario": {"cancel": [first.id]}})  # fmt: skip
    body = studio(app, later)
    assert body["clash"] and body["put"][0]["clash"] == body["clash"]


def test_a_way_through_the_rounds_is_looked_up_and_counted(app):
    back = {"out": {"zed": {"team": "corran", "games": None, "worth": -3}}}
    s = pick(app, draws=1200, scenario=back)
    asks = ["meets(corran, dunmere, final)", "Corran wins the title"]
    body = studio(app, s, team="corran", path=json.dumps(asks))
    after = app.world(s).after
    assert body["path"]["asks"] == ["meets(corran, dunmere, final)", "champion(corran)"]
    from statseye.engine.season.ask import event

    world = Asked(future=after)
    held = [event(world, x)[1].holds(after.columns) for x in body["path"]["asks"]]
    counts = [int(held[0].sum()), int((held[0] & held[1]).sum())]
    assert [x["seasons"] for x in body["path"]["steps"]] == counts and counts[0] > counts[1]
    assert (body["path"]["of"], body["path"]["refused"]) == (1200, None)
    way = held[0] & held[1]
    for row in body["rows"]:
        ask_ = module.asked(after, "corran")[row["what"]]
        assert row["way"]["value"] == pytest.approx(_holds(after, ask_)[way].mean())
        assert row["way"]["change"] == pytest.approx(row["way"]["value"] - row["with"]["value"])
        assert row["asks"].endswith(" given meets(corran, dunmere, final) and champion(corran)")
    # What it says is what a question says, so the two are the same number.
    said_ = ask(Asked(future=after), _row(body, "wins")["asks"])
    assert said_.value == pytest.approx(_row(body, "wins")["way"]["value"])


def test_a_way_too_few_seasons_go_says_how_few(app):
    s = pick(app)
    for path, why in (
        (["champion(corran)", "champion(dunmere)"], f"none of {DRAWS} seasons goes this way"),
        (["meets(corran, dunmere, final)", "champion(dunmere)", "wins(dunmere) <= 4"],
         f"of {DRAWS} seasons go this way, and under {module.FEW}"),
        (["wins everything"], "no team known here"),
        (["playoffs(corran)"] * 1 + [f"wins(corran) >= {n}" for n in range(4)], "4 things in it at most"),
    ):  # fmt: skip
        told = studio(app, s, path=json.dumps(path))
        assert re.search(why, told["path"]["refused"]), told["path"]["refused"]
        assert told["path"]["asks"] == path and not told["path"]["steps"]  # To take one out of.
        assert all(r["way"] is None and " given " not in r["asks"] for r in told["rows"])
    for bad in ("{", '"x"', "[1]", '[""]', '{"a": 1}', "0"):
        assert (
            "a path is a list of things that happen" in studio(app, s, path=bad)["path"]["refused"]
        )
    assert studio(app, s, path="[]")["path"]["steps"] == []


def test_every_sport_says_what_can_be_different_in_it_and_why_not(app):
    told = {}
    for sport in ("basketball", "soccer", "tennis"):
        body = studio(app, pick(app, sport))
        assert [c["kind"] for c in body["can"]] == list(module.KINDS)
        told[sport] = {c["kind"]: c for c in body["can"]}
        for c in body["can"]:
            assert c["state"] in ("supported", "conditional", "unavailable")
            assert c["why"] or c["state"] == "supported"
    state = {s: {k: c["state"] for k, c in t.items()} for s, t in told.items()}
    assert state["basketball"] == {"force": "supported", "out": "conditional", "move": "supported",
                                   "cancel": "supported", "withdrawn": "unavailable",
                                   "path": "supported"}  # fmt: skip
    assert state["soccer"] == {**state["basketball"], "path": "unavailable"}
    assert (state["tennis"]["out"], state["tennis"]["withdrawn"]) == ("unavailable", "supported")
    assert (told["basketball"]["out"]["unit"], told["soccer"]["out"]["unit"]) == ("points", "goals")
    assert "How many goals a game" in told["soccer"]["out"]["why"]
    assert "one player here" in told["tennis"]["out"]["why"]
    assert "no knockout rounds" in told["soccer"]["path"]["why"]
    with pytest.raises(Unsupported, match="no football competition"):
        studio(app, app.select({"sport": "football"}))
    with_path = studio(app, pick(app, "soccer"), path='["champion(x)"]')
    assert "no knockout rounds" in with_path["path"]["refused"]


def test_what_is_offered_is_what_is_taken(app):
    """Every game and every entrant offered can be put in, and those that are over are not there."""
    for sport in ("basketball", "soccer", "tennis"):
        s = pick(app, sport)
        can = {c["kind"]: c for c in studio(app, s)["can"]}
        season = app.world(s).season
        for kind in ("force", "move", "cancel"):
            games = can[kind]["games"] if can[kind]["state"] == "supported" else []
            assert all(season.fixture(id).status != "settled" for id in games)
            for id in games[:2] + games[-1:]:
                f = season.fixture(id)
                put = {"force": {"force": {id: {"winner": f.home}}},
                       "move": {"move": {id: stamp(f.starts + timedelta(hours=1))}},
                       "cancel": {"cancel": [id]}}[kind]  # fmt: skip
                world = app.world(app.select({**s.to_dict(), "scenario": put}))
                assert world.clash is None
                if kind == "cancel":  # It is not played, which is seen in who wins how many.
                    wins = world.after.team(f.home).wins
                    assert _value(world.after, wins) < _value(world.before, wins)
                if kind == "force":
                    assert _value(world.after, _beats(world.after, id, f.home)) == 1
        for t in can["withdrawn"].get("teams", [])[:2]:
            one = app.select({**s.to_dict(), "scenario": {"withdrawn": [t]}})
            body = studio(app, one, team=t)
            assert body["clash"] is None and _row(body, "champion")["with"]["value"] == 0
            assert "parts" not in _row(body, "champion")
            called = app.answer("shell", one)["data"]["teams"][t]["name"]
            assert body["put"][0]["says"] == f"{called} is withdrawn"


def test_a_game_that_is_on_can_go_to_somebody_and_not_be_moved(app):
    s = pick(app, cutoff=NIGHT)
    on = {f.id for f in app.world(s).season.fixtures if f.status == "in_progress"}
    can = {c["kind"]: c for c in studio(app, s)["can"]}
    assert len(on) == 2 and on <= set(can["force"]["games"])
    for kind in ("move", "cancel"):
        assert not on & set(can[kind].get("games", []))


def test_players_are_offered_by_name_and_by_team_or_have_to_be_typed(app, monkeypatch):
    s = pick(app)
    can = lambda: next(c for c in studio(app, s)["can"] if c["kind"] == "out")  # noqa: E731
    world = app.world(s)
    book = world.place.book(world.season)
    told = can()["players"]
    assert set(told) == set(world.season.competition.ids)
    for team, held in told.items():
        assert {p for p, _ in held} == set(book.roster(team)) and held
        assert [n for _, n in held] == sorted(n for _, n in held)
    who, name = told["corran"][0]
    put = {"out": {who: {"team": "corran", "games": None, "worth": 2}}}
    body = studio(app, app.select({**s.to_dict(), "scenario": put}))
    assert body["put"][0]["says"].startswith(f"{name} of Corran is out")
    monkeypatch.setattr(book, "names", {})
    monkeypatch.setattr(type(world.place), "book", lambda self, season: book)
    assert can()["players"] is None  # By number only.

    def none(self, season):
        raise Unsupported("no players here")

    monkeypatch.setattr(type(world.place), "book", none)
    assert can()["players"] is None and can()["state"] == "conditional"


def test_what_has_to_be_said_of_a_change_is_said_and_only_of_that(app):
    s = pick(app)
    first, *_, last = left(app, s)
    notes = lambda put, s=s: studio(app, app.select({**s.to_dict(), "scenario": put}))["notes"]  # noqa: E731
    assert notes({"cancel": [first.id]}) == []
    moved = notes({"move": {first.id: stamp(first.starts + timedelta(hours=2))}})
    assert len(moved) == 1 and "knows of rest or travel" in moved[0]
    end = max(f.starts for f in left(app, s) if f.stage == "regular") + timedelta(hours=3)
    late = notes({"move": {first.id: stamp(end)}})
    assert len(late) == 2 and "moved to after every other game of the table" in late[1]
    assert late[1].count(" at ") == 1
    # The last games themselves, an hour sooner, are still after every other.
    ends = [f for f in left(app, s) if f.stage == "regular" and f.starts == last.starts]
    assert last.stage == "regular"
    sooner = notes({"move": {f.id: stamp(f.starts - timedelta(hours=1)) for f in ends}})
    assert len(sooner) == 2 and sooner[1].count(" at ") == len(ends)
    draw = pick(app, "tennis")
    can = {c["kind"]: c for c in studio(app, draw)["can"]}
    assert can["cancel"]["state"] == "unavailable" and "has to go through" in can["cancel"]["why"]
    match = can["force"]["games"][0]
    assert "called off is played all the same" in notes({"cancel": [match]}, draw)[0]
    on = pick(app, cutoff=NIGHT)
    team = next(f.home for f in app.world(on).season.fixtures if f.status == "in_progress")
    out = {"out": {"zed": {"team": team, "games": None, "worth": 4}}}
    assert "has a game on. It goes on as it stands, whoever is out" in notes(out, on)[0]


def test_nothing_put_in_is_graded_or_kept_and_nothing_in_it_was_measured(tmp_path):
    folder = tmp_path / "keep"
    app = Application(invented(tmp_path / "at", ("basketball",)), folder=folder)
    s = pick(app)
    held = lambda: sorted(str(p) for p in folder.rglob("*") if p.is_file())  # noqa: E731
    before = held()
    put = app.select({**s.to_dict(), "scenario": five(app, s)})
    body = studio(app, put, team="corran", path='["reaches(corran, final)"]')
    assert held() == before
    assert {r["trust"]["word"] for r in body["rows"]} == {"never"}


def test_what_is_put_in_is_told_to_whoever_says_if_it_can_be_relied_on(app, monkeypatch):
    from statseye.engine.season import trust

    own, seen = trust.of, []

    def of(app, place, asks, season, s=None):
        seen.append((asks, s))
        return own(app, place, asks, season, s)

    monkeypatch.setattr(trust, "of", of)
    s = pick(app)
    studio(app, s, team="corran")
    assert seen and all(put is None for _, put in seen)
    seen.clear()
    one = app.select({**s.to_dict(), "scenario": {"cancel": [left(app, s)[0].id]}})
    body = studio(app, one, team="corran")
    assert [a for a, _ in seen] == [r["asks"] for r in body["rows"]]
    assert all(put is not None and put.scenario == one.scenario for _, put in seen)


def test_nothing_here_comes_from_after_the_moment(app):
    """The same studio from a season that holds nothing later than the moment."""
    s = pick(app)
    body = studio(app, app.select({**s.to_dict(), "scenario": five(app, s)}), team="corran")
    season = app.world(s).season
    assert all(f.status != "settled" or f.starts < season.cutoff for f in season.fixtures)
    can = {c["kind"]: c for c in body["can"]}
    assert set(can["force"]["games"]) == {f.id for f in season.remaining if None not in f.sides}
    text = json.dumps(body)
    for f in app.world(pick(app, cutoff=NIGHT)).season.fixtures:
        if f.status == "settled" and f.starts > season.cutoff and f.result.home is not None:
            assert f"{f.result.home}-{f.result.away}" not in text


def test_the_server_the_command_and_the_engine_say_the_same(app, capsys, tmp_path):
    s = pick(app)
    a, b, _ = left(app, s)[:3]
    put = {"force": {a.id: {"winner": a.away}}, "move": {b.id: stamp(b.starts + timedelta(days=1))},
           "out": {"Zed Orr": {"team": "corran", "games": 2, "worth": 7.5}}}  # fmt: skip
    chosen = app.select({**s.to_dict(), "scenario": put})
    path = ["Corran does not meet Dunmere in the final"]
    names = app.answer("shell", s)["data"]["teams"]
    own = studio(app, chosen, team="corran", path=json.dumps(path))
    query = {"s": json.dumps(chosen.to_dict()), "team": "corran", "path": json.dumps(path)}
    status, _, told = respond(app, "/api/studio", query)
    assert status == 200 and json.loads(told)["data"] == json.loads(json.dumps(own))
    typed = ["studio", "--as-of", EARLY, "--draws", str(DRAWS), "--team", "corran",
             "--force", f"{a.id}={a.away}", "--without", "Zed Orr=corran", "--worth", "Zed Orr=7.5",
             "--games", "2", "--move", f"{b.id}={stamp(b.starts + timedelta(days=1))}",
             "--path", path[0]]  # fmt: skip
    assert main([*typed, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["data"] == json.loads(json.dumps(own))
    assert main(typed) == 0
    page = capsys.readouterr().out
    assert page.rstrip("\n") == module.words(own, lambda t: names[t]["name"])
    assert "Zed Orr of Corran is out for 2 games, taken to be worth 7.5 a game" in page
    assert f"seasons go this way: {own['path']['asks'][0]}" in page
    assert "None of this says how likely what was put in is." in page
    assert main(["studio", "--sport", "soccer", "--draws", "200"]) == 0
    page = capsys.readouterr().out
    assert "Nothing is put in." in page and "Knockout path: unavailable. This comp" in page
    assert main(["studio", "--sport", "soccer", "--nba", "2024"]) == 2


def test_a_scenario_is_kept_with_what_somebody_is_worth(tmp_path, capsys):
    work = str(tmp_path / "work")
    assert main(["scenarios", "new", work]) == 0
    assert main(["scenarios", "save", work, "short", "--without", "zed=corran",
                 "--worth", "zed=6"]) == 0  # fmt: skip
    capsys.readouterr()
    assert main(["scenarios", "list", work]) == 0
    assert "zed of Corran is out for all that is left, taken to be worth 6 a game" in (
        capsys.readouterr().out
    )
    assert main(["scenarios", "run", work, "short", "--draws", "500"]) == 0
    assert "corran" in capsys.readouterr().out
    assert main(["scenarios", "check", work]) == 0
    assert main(["scenarios", "save", work, "odd", "--worth", "zed=6"]) == 2


# In words.


@pytest.mark.parametrize(("text", "is_"), [
    ("Corran does not reach the final", "not (reaches(corran, final))"),
    ("Corran doesn't win the title", "not (champion(corran))"),
    ("Corran will not meet Dunmere in the final", "not (meets(corran, dunmere, final))"),
    ("Corran never loses its next game", "not (loses(corran, next))"),
])  # fmt: skip
def test_what_does_not_happen_can_be_said(app, text, is_):
    s = pick(app)
    future, rules = app.world(s).before, app.world(s).season.competition
    assert said(rules, text) == is_
    from statseye.engine.season.ask import event

    made = event(Asked(future=future), is_)[1]
    plain = event(Asked(future=future), is_[5:-1])[1]
    assert _value(future, made) == pytest.approx(1 - _value(future, plain))


# The page.


def _between(a, b):
    i = HTML.index(a)
    return HTML[i : HTML.index(b, i)]


def test_the_page_puts_in_and_takes_out_one_thing_and_leaves_the_rest(tmp_path):
    source = """
const here={sel:{scenario:payload.scenario}},read=()=>({sel:here.sel});let ENV={selection:here.sel};
""" + _between("function change(", "function force(")  # fmt: skip
    put = {"force": {"g1": {"winner": "a"}}, "cancel": ["g2"],
           "out": {"zed": {"team": "a", "games": None, "worth": 4}}}  # fmt: skip
    ask_ = """
const out=[change("move","g3","2026-12-01T00:00:00Z"),change("cancel","g4",true),change("cancel","g2",null),
 change("out","zed",null),change("force","g1",null),change("withdrawn","t",true)];return JSON.stringify(out);"""
    told = _script(f"const payload={json.dumps({'scenario': put})};" + source + ask_, tmp_path)
    plain = told  # With no kind left that has nothing in it.
    assert plain[0] == {**put, "move": {"g3": "2026-12-01T00:00:00Z"}}
    assert plain[1] == {**put, "cancel": ["g2", "g4"]}
    assert plain[2] == {k: v for k, v in put.items() if k != "cancel"}
    assert plain[3] == {k: v for k, v in put.items() if k != "out"}
    assert plain[4] == {k: v for k, v in put.items() if k != "force"}
    assert plain[5] == {**put, "withdrawn": ["t"]}


def test_the_page_has_a_form_for_every_kind_there_is():
    forms = _between("const FORMS=", "const DRAWS=")
    assert set(re.findall(r"^ (\w+)\(", forms, re.M)) | set(
        re.findall(r"const FORMS=\{(\w+)\(", forms)
    ) == set(module.KINDS)


def test_the_page_reads_a_way_back_in_words(tmp_path):
    source = """
const T={b:"BOS",o:"OKC"},name=id=>T[id]||id,SHELL={games:{}},md=x=>x,match=x=>x,what_=x=>x;
""" + _between("const plainly=", "const onTop=") + _between("const inWords=", "const saidAs=")  # fmt: skip
    told = _script(source + """return JSON.stringify(['meets("b", "o", conference_finals)','meets(b, o)',
 'not reaches("b", finals)','champion(o)'].map(inWords));""", tmp_path)  # fmt: skip
    assert told == ["BOS meets OKC in the conference finals", "BOS meets OKC",
                    "BOS does not reach the finals", "OKC wins the title"]  # fmt: skip


def test_the_studio_is_a_view_like_the_others():
    assert views.VIEWS["studio"] is views.studio
