"""Several people on one round, each answering without knowing what the others said."""

import json
import random

import pytest

pytest.importorskip("numpy")

from test_engine_season_travel import (
    four,
    instant,
    noons,
    refused,
    seen,
    stamp,
)

from statseye.engine.season import party, server
from statseye.engine.season.record import FEW
from statseye.engine.season.travel import FREE, Traveller
from statseye.engine.season.views import VIEWS

assert four

WHO = ("Ana", "Ben")


def play(place, at, *, names=WHO, week=True, team="corran", what="champion", app=None, **more):
    app = app or Traveller([place], warm=False, **more)
    app.act({"do": "begin", "at": at})
    app.act({"do": "choose", "team": team, "what": what, "week": week, "players": list(names),
             "remembers": dict.fromkeys(names, "no")})  # fmt: skip
    return app


def says(app, who, chance=0.5, *, main=None, why=None):
    """Everything that is asked of somebody now, with one chance."""
    also = [{"ask": a["id"], "chance": chance, "basis": ["form"], "why": why}
            for a in app.round.owed(who)]  # fmt: skip
    return app.act({"do": "estimate", "player": who, "chance": chance if main is None else main,
                    "change": "a run", "why": why, "also": also})  # fmt: skip


# Who plays.


def test_two_to_six_people_with_names_of_their_own_play_together(four):
    (at,) = noons(four, 4)
    app = Traveller([four], warm=False)
    app.act({"do": "begin", "at": at})
    choose = {"do": "choose", "team": "corran", "what": "champion"}

    def tries(names, remembers=None):
        told = dict.fromkeys(names, "no") if remembers is None else remembers
        return {**choose, "players": names, "remembers": told}

    for names in (["Ana"], [f"P{k}" for k in range(7)]):
        refused("2 to 6 people", app.act, tries(names))
    refused("the same name", app.act, tries(["Ana", "ana"]))
    refused("the same name", app.act, tries(["Ana  B", " Ana B"]))
    for name in ("", "  ", "x" * 41, "a\x00b"):
        refused("everybody has a name", app.act, tries(["Ana", name]))
    refused("list of names", app.act, tries("Ana", {}))
    for told in ("no", {"Ana": "no"}, {"Ana": "no", "Ben": "perhaps"},
                 {"Ana": "no", "Ben": "no", "Cy": "no"}):  # fmt: skip
        refused("say of each of you", app.act, tries(["Ana", "Ben"], told))
    assert app.round.team is None
    app.act(tries(["Ana", " Ben  B "], {"Ana": "no", "Ben  B": "no"}))
    assert app.round.players == ["Ana", "Ben B"]


def test_somebody_who_comes_back_is_known_by_the_name_they_had(four):
    at, later = noons(four, 4, 8)
    app = play(four, at)
    app.act({"do": "leave"})
    play(four, later, names=("BEN", "Cy"), app=app)
    assert app.round.players == ["Ben", "Cy"]
    assert app.round.remembers == {"Ben": "no", "Cy": "no"}
    assert app.people == ["Ben", "Cy", "Ana"] == seen(app)["people"]


def test_a_step_says_whose_it_is(four):
    (at,) = noons(four, 4)
    app = play(four, at, week=False)
    for body in ({"do": "estimate", "chance": 0.5, "change": "x"}, {"do": "skip"},
                 {"do": "skip", "player": "Cy"}):  # fmt: skip
        refused("say which of them", app.act, body)
    app.act({"do": "skip", "player": "Ana"})
    refused("say which of them", app.act, {"do": "mark", "ask": "main", "held": "yes"})  # fmt: skip
    alone = Traveller([four], warm=False)
    alone.act({"do": "begin", "at": at})
    alone.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
    refused("one person plays", alone.act, {"do": "skip", "player": "Ana"})


# What is not told.


def test_nobody_is_told_what_somebody_said_before_all_have_answered(four):
    (at,) = noons(four, 4)
    app = play(four, at, names=("Ana", "Ben", "Cy"))
    secret = ("0.3137", "SECRET")
    told = says(app, "Ben", 0.3137, why="SECRET")

    def check(text):
        assert not any(x in text for x in secret)

    check(json.dumps(told))
    body = seen(app)
    assert body["round"]["waiting"] == ["Ana", "Cy"] and body["step"] == "estimate"
    assert body["round"]["answers"] == [] and body["challenge"]["party"]["widest"] is None
    assert all(x["said"] == [] for x in body["challenge"]["rows"])
    for view in VIEWS:
        for who in (None, "Ana", "Ben") if view == "record" else (None,):
            try:
                check(
                    json.dumps(app.answer(view, app.select(), **({"player": who} if who else {})))
                )
            except Exception as why:  # noqa: BLE001  Most are refused, for one reason or another.
                check(str(why))
                assert view not in FREE
    # It stands as it was given, and says so without saying what it was.
    for body in ({"do": "estimate", "player": "Ben", "chance": 0.4, "change": "x"},
                 {"do": "skip", "player": "Ben"}):  # fmt: skip
        check(str(refused("Ben has answered", app.act, body)))
    refused("give your own chance first", app.act, {"do": "advance", "by": "day"})
    check(json.dumps(app.act({"do": "skip", "player": "Ana"})))
    last = says(app, "Cy", 0.6)["data"]
    assert last["step"] == "open" and last["round"]["waiting"] == []
    assert [a["player"] for a in last["round"]["answers"]] == ["Ben", "Ana", "Cy"]
    assert all(x in json.dumps(last) for x in secret)
    assert all(a["before_forecast"] and a["before_results"] for a in last["round"]["answers"])


def test_going_back_tells_nothing_that_is_closed(four):
    (at,) = noons(four, 4)
    app = play(four, at, week=False)
    for who in WHO:
        says(app, who, 0.5)
    app.act({"do": "advance", "by": "week"})
    says(app, "Ana", 0.3137)
    back = app.act({"do": "rewind"})
    assert "0.3137" not in json.dumps(back) and len(back["data"]["round"]["answers"]) == 2
    again = app.act({"do": "advance", "by": "week"})
    assert "0.3137" not in json.dumps(again) and again["data"]["round"]["waiting"] == ["Ben"]
    # A round that ends so tells it never, also where the same is asked again.
    app.act({"do": "leave"})
    play(four, at, week=False, app=app)
    body = app.act({"do": "skip", "player": "Ana"})
    assert body["data"]["round"]["before"] == []  # Not before both have answered here.
    body = app.act({"do": "skip", "player": "Ben"})
    assert len(body["data"]["round"]["before"][0]["answers"]) == 2
    assert "0.3137" not in json.dumps(body)


def test_everybody_answers_again_when_the_clock_has_moved(four):
    (at,) = noons(four, 4)
    app = play(four, at)
    for who in WHO:
        says(app, who, 0.5)
    refused("say what would change your mind", play(four, at, app=left(app)).act,
            {"do": "estimate", "player": "Ana", "chance": 0.5})  # fmt: skip
    app = play(four, at)
    says(app, "Ana", 0.4)
    # The first answer of each says what would change their mind, whoever was before them.
    refused("say what would change your mind", app.act,
            {"do": "estimate", "player": "Ben", "chance": 0.5})  # fmt: skip
    owed = len(app.round.owed("Ben"))
    assert owed and not app.round.owed("Ana")
    refused(f"{owed} more", app.act,
            {"do": "estimate", "player": "Ben", "chance": 0.5, "change": "x"})  # fmt: skip
    says(app, "Ben", 0.6)
    assert not app.round.locked and not app.round.pending
    app.act({"do": "advance", "by": "week"})
    assert app.round.locked and app.round.waiting == list(WHO)
    # Another opinion of the same day is taken once it is open, as one that came after.
    for who in WHO:
        says(app, who, 0.5)
    app.act({"do": "estimate", "player": "Ana", "chance": 0.9})
    assert app.round.answers[-1]["player"] == "Ana"
    assert not app.round.answers[-1]["before_forecast"] and not app.round.locked


def left(app):
    app.act({"do": "leave"})
    return app


def test_it_goes_on_where_it_was_left(four, tmp_path):
    (at,) = noons(four, 4)
    app = play(four, at, folder=tmp_path)
    says(app, "Ben", 0.7)
    again = Traveller([four], folder=tmp_path, warm=False)
    assert again.round == app.round and again.round.waiting == ["Ana"]
    says(again, "Ana", 0.2)
    again.act({"do": "reset"})
    assert again.round.players == list(WHO) and again.round.waiting == list(WHO)
    assert again.round.remembers == {"Ana": "yes", "Ben": "yes"}


def test_nobody_is_waited_for_on_a_day_that_was_passed_already(four):
    (at,) = noons(four, 4)
    app = play(four, at, week=False)
    for _ in range(2):
        for who in WHO:
            app.act({"do": "skip", "player": who})
        app.act({"do": "advance", "by": "week"})
    app.act({"do": "rewind"})
    body = app.act({"do": "rewind"})["data"]
    assert body["step"] == "open"
    body = app.act({"do": "advance", "by": "day"})["data"]
    assert body["step"] == "open" and body["round"]["waiting"] == []


def test_each_of_them_says_for_themselves_whether_it_went_as_they_reasoned(four):
    (at,) = noons(four, 4)
    app = play(four, at)
    says(app, "Ana", 0.7)
    app.act({"do": "skip", "player": "Ben"})
    app.act({"do": "advance", "by": "week"})
    id = next(x["id"] for x in seen(app)["challenge"]["rows"] if x["stands"] in ("yes", "no"))
    refused(
        "you gave no answer", app.act, {"do": "mark", "ask": id, "held": "yes", "player": "Ben"}
    )
    says(app, "Ana", 0.5)  # She has answered and Ben has not, and what is over can be marked.
    app.act({"do": "mark", "ask": id, "held": "yes", "player": "Ana"})
    by = lambda: {x["id"]: x["by"] for x in seen(app)["challenge"]["rows"]}[id]  # noqa: E731
    assert by()["Ana"]["mark"] == "yes" and by()["Ben"] == {"mark": None, "score": None}
    app.act({"do": "rewind"})
    assert by()["Ana"] == {"mark": None, "score": None}  # Then nobody knew.
    # The same of the question itself.
    season = app.whole[app.round.place].end
    app.act({"do": "advance", "to": stamp(season)})
    assert seen(app)["step"] == "open"  # Nothing is left to ask, so nobody is waited for.
    refused("you gave no answer", app.act,
            {"do": "mark", "ask": "main", "held": "no", "player": "Ben"})  # fmt: skip
    app.act({"do": "mark", "ask": "main", "held": "no", "player": "Ana"})


# What each of them knew.


def test_what_somebody_knew_goes_by_who_played(four):
    early, late = noons(four, 4, 6)

    def knew(app, names):
        play(four, early, names=names, week=False, app=app)
        for who in names:
            app.act({"do": "estimate", "player": who, "chance": 0.5, "change": "x"})
        found = {a["player"]: (a["before_forecast"], a["before_results"])
                 for a in app.round.answers}  # fmt: skip
        app.act({"do": "leave"})
        return found

    app = play(four, late, week=False)
    for who in WHO:
        app.act({"do": "skip", "player": who})
    app.act({"do": "leave"})
    assert knew(app, ("Ana", "Cy")) == {"Ana": (False, False), "Cy": (True, True)}
    # Somebody who plays alone gives no name, and may be any of them.
    assert knew(app, ("Di", "Ed")) == {"Di": (True, True), "Ed": (True, True)}
    app.act({"do": "begin", "at": early})
    app.act({"do": "choose", "team": "corran", "what": "champion", "remembers": "no"})
    app.act({"do": "estimate", "chance": 0.5, "change": "x"})
    assert not app.round.answers[0]["before_results"]
    app.act({"do": "advance", "by": "week"})
    app.act({"do": "leave"})
    assert knew(app, ("Flo", "Gus"))["Flo"] == (False, False)


def test_each_of_them_has_a_record_of_their_own(four):
    (at,) = noons(four, 4)
    app = play(four, at)
    says(app, "Ana", 0.9)
    says(app, "Ben", 0.2)
    app.act({"do": "advance", "by": "week"})
    rows = [x for x in seen(app)["challenge"]["rows"] if x["stands"] in ("yes", "no")]
    assert rows
    app.act({"do": "mark", "ask": rows[0]["id"], "held": "no", "player": "Ben"})
    assert seen(app, "record")["answers"] == 0 and seen(app, "record")["played"]["rounds"] == 0
    told = {who: seen(app, "record", player=who) for who in WHO}
    for who, chance in (("Ana", 0.9), ("Ben", 0.2)):
        mean = sum((chance - (x["stands"] == "yes")) ** 2 for x in rows) / len(rows)
        assert told[who]["score"]["mean"] == pytest.approx(mean) and told[who]["player"] == who
        assert told[who]["moves"] == {"things": 0, "needs": FEW}
    marks = [sum(sum(m.values()) for m in told[who]["marks"].values()) for who in WHO]
    assert marks == [0, 1]
    says(app, "Ana", 0.4)
    app.act({"do": "skip", "player": "Ben"})
    moved = [seen(app, "record", player=who)["moves"]["things"] for who in WHO]
    assert moved == [1, 0]  # The question itself, which Ana answered twice.
    with pytest.raises(KeyError, match="nobody called Cy"):
        seen(app, "record", player="Cy")


# Side by side.


def row(id, stands, at="2026-01-01T12:00:00Z", **first):
    made = {
        who: None if p is None else {
            "chance": p if type(p) is float else None, "low": None, "high": None, "at": at,
            "before_forecast": True, "before_results": True}
        for who, p in first.items()
    }  # fmt: skip
    return {"ask": {"id": id}, "stands": stands, "first": made}


def test_only_what_all_of_them_gave_a_chance_for_on_one_day_is_compared():
    rows = [row("a", "yes", Ana=0.8, Ben=0.4), row("b", "no", Ana=0.5, Ben=0.1),
            row("c", "open", Ana=0.0, Ben=0.9), row("d", "yes", Ana=0.9, Ben=None),
            row("e", "yes", Ana=0.9, Ben=1), row("f", "void", Ana=0.9, Ben=0.8)]  # fmt: skip
    late = row("g", "yes", Ana=0.1, Ben=1.0)
    late["first"]["Ben"]["at"] = "2026-01-08T12:00:00Z"
    knew = row("h", "yes", Ana=0.1, Ben=0.2)
    knew["first"]["Ana"]["before_results"] = False
    saw = row("i", "yes", Ana=0.1, Ben=0.2)
    saw["first"]["Ana"]["before_forecast"] = False
    told = party.compare([*rows, late, knew, saw], WHO)
    assert told["things"] == 2 and told["apart"] == []
    assert told["scores"] == pytest.approx({"Ana": (0.04 + 0.25) / 2, "Ben": (0.36 + 0.01) / 2})
    assert told["mean"]["score"] == pytest.approx((0.4**2 + 0.3**2) / 2)
    assert told["mean"]["each"] == pytest.approx((0.145 + 0.185) / 2)
    assert told["mean"]["score"] <= told["mean"]["each"]
    # Where they were furthest apart is of one day as well, and whatever came of it.
    assert told["widest"] == {"id": "c", "gap": 0.9, "low": "Ana", "high": "Ben",
                              "from": 0.0, "to": 0.9}  # fmt: skip
    three = [row("a", "yes", Ana=0.8, Ben=0.4, Cy=None), row("b", "yes", Ana=0.8, Ben=0.4, Cy=0.1)]
    assert party.compare(three, ("Ana", "Ben", "Cy"))["things"] == 1
    assert party.compare([row("a", "open", Ana=0.5, Ben=0.5)], WHO)["widest"] is None
    assert party.compare([], WHO)["scores"] is None


def test_nobody_is_said_to_be_nearer_over_a_few_things():
    good = [row(str(k), "yes", Ana=0.9 - k % 3 / 100, Ben=0.2) for k in range(party.ENOUGH)]
    assert party.compare(good[:-1], WHO)["apart"] == []
    (told,) = party.compare(good, WHO)["apart"]
    assert (told["better"], told["worse"]) == WHO and told["by"] == pytest.approx(0.62, abs=0.02)
    assert party.compare(good, ("Ben", "Ana"))["apart"][0]["better"] == "Ana"


def test_people_who_are_as_good_as_each_other_are_seldom_told_apart():
    rng, told = random.Random(11), 0
    names = [f"P{k}" for k in range(party.MOST)]
    for _ in range(150):
        rows = []
        for k in range(40):
            p = rng.choice((0.2, 0.4, 0.5, 0.7, 0.9))
            said = {n: min(1.0, max(0.0, p + rng.gauss(0, 0.12))) for n in names}
            rows.append(row(str(k), "yes" if rng.random() < p else "no", **said))
        told += bool(party.compare(rows, names)["apart"])
    assert told <= 0.06 * 150


def test_the_round_tells_what_the_rules_come_to(four):
    (at,) = noons(four, 4)
    app = play(four, at)
    says(app, "Ana", 0.9, main=0.25)
    says(app, "Ben", 0.2, main=0.25)
    app.act({"do": "advance", "by": "week"})
    body = seen(app)["challenge"]
    over = [x for x in body["rows"] if x["stands"] in ("yes", "no")]
    assert body["party"]["things"] == len(over) and body["party"]["widest"]["gap"] == pytest.approx(
        0.7
    )
    for x in over:
        came = x["stands"] == "yes"
        assert x["by"]["Ana"]["score"]["low"] == pytest.approx((0.9 - came) ** 2)
        assert x["by"]["Ben"]["score"]["low"] == pytest.approx((0.2 - came) ** 2)
        assert [s["player"] for s in x["said"]] == list(WHO)
    assert body["tallies"]["Ana"]["counted"] == len(over) and "tally" not in body
    # The seasons played out are looked at for the days somebody answered of.
    for who in WHO:
        app.act({"do": "skip", "player": who})
    told = seen(app, "reveal")
    assert [x["at"] for x in told["stops"]] == [stamp(instant(at)), stamp(app.round.now)]


def test_the_page_lets_one_of_them_answer_at_a_time():
    page = server.shell()
    assert "What somebody said is not told until all of you have answered." in page
    assert "The others look away." in page and "I am not ${me}" in page
    assert "are needed before this page would say so." in page
