"""A week on: what is dealt, what is told when, what both answers are held to, and what counts."""

import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from test_engine_season_blind import dealer, whole
from test_engine_season_predictions import STUBS, _script
from test_engine_season_travel import four, instant, refused, soccer
from test_engine_season_yardstick import cup, drawn

from statseye import Ledger
from statseye.engine.future import Unsupported
from statseye.engine.season import server
from statseye.engine.season import weekon as module
from statseye.engine.season.application import Application
from statseye.engine.season.ask import World, ask
from statseye.engine.season.insight import KINDS
from statseye.engine.season.places import doubting
from statseye.engine.season.timeline import Records
from statseye.engine.season.travel import FREE, OWN, Traveller, openings, table
from statseye.engine.season.views import VIEWS

assert four and soccer and whole


@pytest.fixture(scope="module")
def cup_(tmp_path_factory):
    return drawn(tmp_path_factory.mktemp("cup"), "cup", cup())


def on(told):
    return told["data"]["on"]


def open_(app, **more):
    return on(app.act({"do": "open", **more}))


def first(app, o, *, remembers="no", game=0.6, chance=0.4, low=3, high=9):
    said = {"do": "first", "remembers": remembers, "game": game, "chance": chance}
    return on(app.act(said | ({"low": low, "high": high} if o["asks"]["amount"] else {})))


def second(app, o, chance=None, amount=None):
    said = {"do": "second", "chance": chance or {"keep": True}}
    if o["asks"]["amount"]:
        said["amount"] = amount or {"keep": True}
    return on(app.act(said))


def view(app, name="weekon"):
    return app.answer(name, app.select())["data"]


def through(app, **more):
    o = open_(app)
    first(app, o, **more)
    return second(app, o, chance={"chance": 0.5, "why": "they won twice", "basis": ["form"]})


def ends(app, **more):
    """How the season of the last one ended, for every one of it."""
    return app.act({"do": "ends", **more})["data"]


# What is dealt.


def test_it_is_a_view_and_some_steps_of_a_season_gone_by(four):
    assert {"weekon", "weektold"} <= set(VIEWS) and "weekon" in FREE and "weektold" in OWN
    app = Application([four])
    for name in ("weekon", "weektold"):
        refused("no season is being travelled here", app.answer, name, app.select())
    d = view(dealer(four))
    assert d["on"] is None and d["how"]["answers"] == 0
    assert (d["level"], d["days"]) == (0.8, 7) and [k for k, _ in d["outcomes"]] == [
        "game",
        "amount",
        "chance",
    ]


def test_a_number_deals_a_day_a_team_and_three_things(four, whole, cup_):
    for place, amount in ((four, "wins"), (whole, "points"), (cup_, None)):
        app = dealer(place)
        o = open_(app)
        step = app.journal.steps[-1]
        assert step["do"] == "open" and step["salt"] == "number 0"
        again = module.deal(dealer(place), step["salt"])
        assert {k: step[k] for k in again} == again
        # The earliest day of it that nobody has been past.
        assert o["at"][:10] == openings(place)[0] and o["stage"] == "first"
        # A week on, or sooner in something that is over before that would leave room.
        days = round((instant(o["to"]) - instant(o["at"])).total_seconds() / 86_400)
        assert days == o["days"] == module.later(openings(place)) == (7 if amount else 1)
        then = app._then(app.blind and () or next(iter(app.whole)), instant(o["at"]))
        game = then.fixture(o["asks"]["game"]["game"])
        # The game is theirs, is still to come that day, and starts within the week.
        assert o["team"]["id"] in game.sides and game.remaining and game.result is None
        assert 0 <= (game.starts - instant(o["at"])).total_seconds() <= 7 * 86_400
        assert (o["asks"]["amount"] or {}).get("what") == amount
        assert o["asks"]["chance"]["words"] and (o["first"], o["week"], o["came"]) == (None,) * 3


def test_each_one_is_of_a_later_day_and_all_of_them_count(whole):
    app, found = dealer(whole), []
    for _ in range(4):
        o = through(app)
        found.append((o["at"], o["team"]["id"]))
        assert o["aided"] == {"first": None, "second": None}
    # Each begins where the one before it had got to, so nothing of it was known yet.
    days = [at for at, _ in found]
    assert days == sorted(set(days)) and [at[:10] for at in days] == openings(whole)[:4]
    assert view(app)["how"]["outcomes"]["game"]["answers"] == 4


def test_nobody_is_dealt_for_a_day_whose_forecast_of_them_was_shown(whole):
    app = dealer(whole)
    one = through(app)
    two = through(app)
    # The first one's forecast of a week on was of the day the second begins on.
    assert two["at"] == one["to"] and two["team"]["id"] != one["team"]["id"]


def test_had_every_later_game_gone_the_other_way_the_same_would_be_dealt(four, tmp_path):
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
    for n in range(12):
        one, two = (module.deal(dealer(p), f"{n}") for p in made)
        for k in ("at", "to", "team", "what", "game", "amount"):
            assert one[k] == two[k], k


def test_a_short_competition_is_asked_again_sooner():
    assert module.later([]) == 7
    assert module.later(["2026-01-01", "2026-01-15"]) == 7
    assert module.later(["2026-01-01", "2026-01-11"]) == 5
    assert module.later(["2026-01-01", "2026-01-02"]) == 1


# What is told, and when.


def test_nothing_of_the_forecast_is_told_before_both_answers(four):
    app = dealer(four)
    o = open_(app)
    refused("after your own answers of both days", view, app, "weektold")
    refused("it is a week later now", app.act, {"do": "first", "remembers": "no", "game": 0.5}) if (
        o["first"]
    ) else None
    refused("give your first answers before anything else", app.act,
            {"do": "second", "chance": {"keep": True}})  # fmt: skip
    o = first(app, o)
    assert o["stage"] == "second" and o["week"] is not None and o["came"] is None
    refused("after your own answers of both days", view, app, "weektold")
    # Neither a chance nor a simulation is anywhere in what the page is given.
    text = json.dumps(view(app)["on"])
    assert "simulation" not in text and '"was"' not in text.replace('"was": null', "")
    o = second(app, o)
    assert o["stage"] == "over" and o["came"] is not None
    told = view(app, "weektold")
    assert len(told["simulations"]) == 2 and told["game"]["how"] == "direct"
    refused("that one is over", app.act, {"do": "second", "chance": {"keep": True}})


def test_the_week_tells_what_came_between_the_two_days_and_nothing_later(four):
    app = dealer(four)
    o = first(app, open_(app))
    key = next(iter(app.whole))
    at, to = instant(o["at"]), instant(o["to"])
    then, now = app._then(key, at), app._then(key, to)
    week = o["week"]
    assert week["table"] == table(now) and o["then"]["table"] == table(then)
    team = o["team"]["id"]
    own = [f for f in now.fixtures if team in f.sides and f.result is not None
           and then.fixture(f.id).result is None]  # fmt: skip
    assert [r["game"] for r in week["results"]] == [
        f.id for f in sorted(own, key=lambda f: f.starts)
    ]
    assert all(at < instant(r["starts"]) < to for r in week["results"])
    ended = [f for f in now.fixtures if f.result is not None and then.fixture(f.id).result is None]
    assert week["others"] == len(ended) - len(own)
    assert week["now"] == next(r for r in table(now) if r["team"] == team)["won"]
    # And what was known before it is as it was known then.
    assert all(instant(r["starts"]) < at for r in o["then"]["last"])


def test_an_answer_is_a_chance_or_a_range_and_a_second_one_is_kept_or_given(four):
    app = dealer(four)
    o = open_(app)
    say = lambda **x: app.act({"do": "first", "remembers": "no", **x})  # noqa: E731
    refused("say whether you remember", app.act, {"do": "first", "game": 0.5})
    refused("a chance is from 0 to 100%", say, game=1.2)
    refused("a range has a low and a high end", say, low=3)
    refused("not above its high end", say, low=9, high=3)
    refused("say at least one of them", say)
    assert len(app.journal.steps) == 1  # A step that is refused changes nothing.
    o = on(say(low=4, high=7, chance=0.3))
    assert o["first"]["game"] is None and o["first"]["amount"] == {"low": 4.0, "high": 7.0}
    again = lambda **x: app.act({"do": "second", **x})  # noqa: E731
    refused("whether you keep your answer", again, chance={"keep": True})
    refused("keep it and give nothing else", again, amount={"keep": True, "low": 1, "high": 2},
            chance={"keep": True})  # fmt: skip
    refused("give another answer of the same kind", again, amount={"chance": 0.4},
            chance={"keep": True})  # fmt: skip
    refused("an answer rests on some of", again, amount={"keep": True},
            chance={"chance": 0.5, "basis": ["stars"]})  # fmt: skip
    o = on(again(amount={"low": 5, "high": 6, "why": "two more wins", "basis": ["form"]},
                 chance={"keep": True, "why": "nothing new"}))  # fmt: skip
    assert o["second"]["amount"] == {"keep": False, "why": "two more wins", "basis": ["form"],
                                     "low": 5.0, "high": 6.0}  # fmt: skip
    assert o["second"]["chance"] == {"keep": True, "why": "nothing new", "basis": []}
    # Both are kept, and each is held to what came once the season's end is told.
    c = ends(app)["on"]["came"]
    assert (c["amount"]["first"], c["amount"]["second"]) == (
        {"low": 4.0, "high": 7.0}, {"low": 5.0, "high": 6.0})  # fmt: skip
    assert (c["chance"]["first"], c["chance"]["second"]) == (0.3, 0.3)
    assert c["chance"]["revised"] is False and c["chance"]["nearer"] is None
    assert c["amount"]["revised"] is True
    assert c["game"]["first"] is None and c["game"]["scores"]["first"] is None


def test_how_a_season_ended_is_told_for_all_of_it_at_once_and_only_when_asked(four, whole):
    app = dealer(four, first=1)
    one = through(app)
    key = next(iter(app.whole))
    for name in ("amount", "chance"):
        c = one["came"][name]
        assert c["held"] and (c["stands"], c["scores"]) == (None, {"first": None, "second": None})
    assert one["came"]["game"]["stands"] in ("yes", "no") and one["ended"] is None
    assert app.been[key[:3]] == instant(one["to"])
    how = view(app)["how"]
    assert (how["answers"], how["waiting"]) == (1, 2)
    two = first(app, open_(app))
    refused("finish the one that is on first", ends, app)
    second(app, two)
    d = ends(app)
    assert app.been[key[:3]] == four.end
    assert [x["id"] for x in d["on"]["ended"]] == [1, 2]
    for x in d["on"]["ended"]:
        assert not x["came"]["chance"]["held"] and x["came"]["chance"]["stands"] in ("yes", "no")
        assert x["came"]["amount"]["stands"] == next(
            r for r in table(app._then(key, four.end)) if r["team"] == x["team"]["id"])["won"]  # fmt: skip
    assert (d["how"]["answers"], d["how"]["waiting"], d["how"]["counted"]) == (6, 0, 6)
    assert d["seasons"] == [{"sport": "basketball", "competition": "four", "season": "2027",
                             "title": four.title, "week": 1, "weeks": 2, "ended": True,
                             "on": False}]  # fmt: skip
    refused("how that season ended has been told", ends, app)
    # From then on it is a season they know.
    o = through(app)
    assert o["aided"]["first"]["why"] == "later" and o["ended"] is not None
    # With another season here, that one is dealt before a day of this one is dealt again.
    app = dealer(four, whole)
    seen = set()
    for _ in range(4):
        o = through(app)
        ends(app)
        seen.add(o["title"])
        if len(seen) == 2:
            break
    assert len(seen) == 2 and o["aided"]["first"] is None


# What each answer is held to.


def test_a_range_is_held_to_how_wide_it_is_and_how_far_outside_what_came_was():
    assert module.interval(40, 46, 43) == 6
    assert module.interval(40, 46, 46) == 6
    assert module.interval(40, 46, 48) == pytest.approx(6 + 10 * 2)
    assert module.interval(40, 46, 37) == pytest.approx(6 + 10 * 3)
    # Somebody 80% sure does best with the range they hold: a narrower one that misses costs more.
    assert module.interval(44, 44, 46) > module.interval(40, 46, 46)


def test_what_came_is_read_from_the_end_of_the_season(four, whole):
    for place in (four, whole):
        app = dealer(place)
        through(app)
        o = ends(app)["on"]
        key, team = next(iter(app.whole)), o["team"]["id"]
        end = app._then(key, place.end)
        c = o["came"]
        game = end.fixture(o["asks"]["game"]["game"])
        won = game.result.winner == (1 if game.home == team else -1)
        assert c["game"]["stands"] == ("yes" if won else "no")
        assert c["game"]["scores"]["first"] == pytest.approx((0.6 - won) ** 2)
        row = next(r for r in table(end) if r["team"] == team)
        final = row["points"] if o["asks"]["amount"]["what"] == "points" else row["won"]
        assert c["amount"]["stands"] == final
        assert c["amount"]["scores"]["first"] == pytest.approx(module.interval(3, 9, final))
        assert c["amount"]["inside"]["first"] is (3 <= final <= 9)
        yes = c["chance"]["stands"] == "yes"
        assert c["chance"]["scores"] == {"first": pytest.approx((0.4 - yes) ** 2),
                                         "second": pytest.approx((0.5 - yes) ** 2)}  # fmt: skip
        assert c["chance"]["revised"] is True and c["chance"]["nearer"] is yes


# What the forecast said, and what moved it.


def test_the_forecast_is_the_one_of_each_day_and_what_moved_it_adds_up(four, whole, cup_):
    for place in (four, whole, cup_):
        app = dealer(place)
        o = through(app)
        told = view(app, "weektold")
        plain = Application([place])
        worlds = [plain.world(plain.select({"cutoff": o[k]})) for k in ("at", "to")]
        assert told["simulations"] == [x.future.id for x in worlds]
        for name in ("chance", "amount"):
            if name not in told:
                assert name == "amount" and o["asks"]["amount"] is None
                continue
            row = told[name]
            assert row["by"] == pytest.approx(row["now"] - row["was"])
            assert row["was"] + sum(p["by"] for p in row["parts"]) + row["left"] == pytest.approx(
                row["now"])  # fmt: skip
            # The games that were played, the schedule and the strengths are always told of.
            kinds = {p["kind"]: p for p in row["parts"]}
            assert set(module.MAIN) <= set(kinds) <= set(KINDS)
            assert all(p["words"] == KINDS[p["kind"]] for p in row["parts"])
            assert all(p["by"] == 0 for p in row["parts"] if not p["news"])
        # Each figure is what Ask has of that day.
        team = o["team"]["name"].lower().replace(" ", "-")
        if o["asks"]["amount"]:
            what = o["asks"]["amount"]["what"]
            for x, key in zip(worlds, ("was", "now"), strict=True):
                (r,) = ask(World(future=x.future), f"average of {what}({team})").rows
                assert told["amount"][key] == pytest.approx(r["value"])
            for x, held in zip(worlds, told["amount"]["ranges"], strict=True):
                (r,) = ask(World(future=x.future), f"spread of {what}({team})").rows
                levels = dict((round(q, 3), v) for q, v in r["levels"])
                if {0.1, 0.9} <= set(levels):
                    assert (held["low"], held["high"]) == (levels[0.1], levels[0.9])
                assert held["low"] <= told["amount"]["was"] + 20 and held["low"] <= held["high"]
        # The game they were asked of has one chance, also among the results of the week.
        mine = next((r for r in told["results"] if r["game"] == o["asks"]["game"]["game"]), None)
        home = o["asks"]["game"]["home"]["id"] == o["team"]["id"]
        if mine and mine["chance"] is not None and mine["result"]["winner"] == (1 if home else -1):
            assert mine["chance"] == pytest.approx(told["game"]["value"], abs=1e-12)
        # The week's results are listed with the chance each had on the first day.
        assert told["results"] and all(r["kind"] in ("result", "under way") or r["why"]
                                       for r in told["results"])  # fmt: skip


def test_what_might_have_been_is_told_and_never_held_against_anybody(four):
    app = dealer(four)
    o = through(app)
    told = view(app, "weektold")
    assert set(told["given"]) == {"won", "not"}
    for way in told["given"].values():
        assert set(way) == {"chance", "amount"}
        for x in way.values():
            assert x["value"] is None or x["seasons"] > 0
    # The seasons where they won it and those where they did not are all of them.
    seasons = [told["given"][k]["chance"]["seasons"] for k in ("won", "not")]
    assert 0.9 * told["draws"] < sum(seasons) <= told["draws"]
    how = ends(app)["how"]
    assert how["answers"] == 3 and {g["outcome"] for g in how["groups"]} == set(module.OUTCOMES)
    assert "given" not in json.dumps(how) and "given" not in json.dumps(o)


# What counts.


def test_answers_of_one_season_count_once(four):
    app = dealer(four)
    for _ in range(3):
        through(app)
    d = ends(app)
    scores = [x["came"]["chance"]["scores"] for x in d["on"]["ended"]]
    how = d["how"]
    assert (how["answers"], how["counted"], how["seasons"]) == (9, 9, 1)
    chance = how["outcomes"]["chance"]
    assert (chance["answers"], chance["seasons"], chance["again"]) == (3, 1, 3)
    assert chance["first"] == pytest.approx(sum(s["first"] for s in scores) / 3)
    assert chance["second"] == pytest.approx(sum(s["second"] for s in scores) / 3)
    assert chance["revised"] == 3 and chance["nearer"] + chance["further"] == 3
    # The game is settled within the week, so there is no second answer to it.
    assert (how["outcomes"]["game"]["again"], how["outcomes"]["game"]["second"]) == (0, None)
    (group,) = [g for g in how["groups"] if g["outcome"] == "chance"]
    assert (group["season"], group["answers"]) == ("2027", 3)


def test_two_seasons_count_as_two(four, whole):
    app = dealer(four, whole)
    for _ in range(8):
        through(app)
    for row in view(app)["seasons"]:
        ends(app, week=row["week"])
    how = view(app)["how"]
    groups = [g for g in how["groups"] if g["outcome"] == "chance"]
    assert len(groups) == how["seasons"] == how["outcomes"]["chance"]["seasons"] == 2
    # Each season counts once, however many answers it has.
    assert how["outcomes"]["chance"]["first"] == pytest.approx(sum(g["first"] for g in groups) / 2)
    assert sum(g["answers"] for g in groups) == 8


def test_the_one_that_is_on_is_left_out_until_it_is_over(four):
    app = dealer(four)
    o = first(app, open_(app))
    assert view(app)["how"]["answers"] == 0
    second(app, o)
    how = view(app)["how"]
    assert (how["answers"], how["waiting"]) == (1, 2)  # The game is over within the week.
    assert ends(app)["how"]["answers"] == 3


def test_one_that_is_left_after_the_week_was_told_counts_all_the_same(four):
    app = dealer(four)
    o = open_(app)
    refused("one is on already", app.act, {"do": "open"})
    app.act({"do": "shut"})
    assert view(app)["on"] is None and view(app)["how"]["answers"] == 0
    refused("nothing is dealt", app.act, {"do": "shut"})
    first(app, open_(app))
    app.act({"do": "shut"})
    how = ends(app)["how"]
    # Nobody leaves the results of the week behind by leaving. There is no second answer.
    assert how["answers"] == 3 and how["outcomes"]["chance"]["again"] == 0
    assert o["id"] == 1 and open_(app)["id"] == 3


def test_what_somebody_remembers_is_practice(four):
    app = dealer(four)
    o = through(app, remembers="partly")
    assert o["aided"]["first"]["why"] == "remembered" and o["aided"]["second"]["why"] == "first"
    how = ends(app)["how"]
    assert (how["answers"], how["counted"], how["left"]["remembered"]) == (3, 0, 3)
    assert how["outcomes"]["chance"]["answers"] == 0 and how["practice"]["chance"]["answers"] == 1
    assert how["groups"] == []


def test_having_been_later_in_the_season_is_known(four):
    app = dealer(four)
    app.act({"do": "begin", "at": (four.end - timedelta(days=1)).date().isoformat()})
    o = through(app)
    assert o["aided"]["first"]["why"] == "later"
    assert ends(app)["how"]["left"]["later"] == 3


def test_a_forecast_that_was_shown_elsewhere_is_known(four):
    app = dealer(four)
    rules = four.records.competition
    app.act({"do": "begin", "at": openings(four)[0]})
    app.act({"do": "choose", "team": rules.ids[0], "what": "champion", "remembers": "no"})
    app.act({"do": "estimate", "chance": 0.5, "change": "a defeat"})  # Its forecast is shown now.
    app.act({"do": "leave"})
    o = through(app)
    assert o["at"][:10] == openings(four)[0] and o["aided"]["first"]["why"] == "forecast"


def test_what_it_told_is_known_in_a_round_of_the_same_season(four):
    app = dealer(four)
    o = through(app)
    rules = four.records.competition
    app.act({"do": "begin", "at": o["at"][:10]})
    app.act({"do": "choose", "team": rules.ids[0], "what": "champion", "remembers": "no"})
    app.act({"do": "estimate", "chance": 0.5, "change": "a defeat"})
    said = app.rounds[-1].answers[-1]
    # The week after that day was told, and the forecasts of both days were shown.
    assert (said["before_results"], said["before_forecast"]) == (False, False)


def test_it_is_kept_and_read_again_by_another_program(four, tmp_path):
    app = dealer(four, folder=tmp_path)
    o = through(app)
    again = Traveller([four], folder=tmp_path, warm=False)
    assert view(again)["on"] == o and view(again)["how"] == view(app)["how"]
    assert view(again, "weektold") == view(app, "weektold")


def test_a_season_that_no_longer_says_the_same_is_kept_and_not_gone_on_with(four, tmp_path):
    app = dealer(four, folder=tmp_path)
    o = first(app, open_(app))
    key = next(iter(app.whole))
    other = Traveller([four], folder=tmp_path, warm=False)
    other._known_at[key, o["to"], 2] = "2:another"
    assert module.on(other) is None and view(other)["how"]["answers"] == 0
    refused("nothing is dealt", other.act, {"do": "second", "chance": {"keep": True}})
    with pytest.raises(Unsupported):
        view(other, "weektold")
    assert module.on(app).id == o["id"]  # It is all there still.


# The page.

PAGE = """
const SHELL={travels:true,games:{}};let TAKEN=null,ENV={};
const INPUT="",pct0=p=>`${Math.round(100*p)}%`,refusal=()=>"",asks=w=>w;
const clean=o=>Object.fromEntries(Object.entries(o).filter(([,v])=>v!=null));
const wdl=(x,d)=>`${x[0]}-${d?x[1]+"-":""}${x[2]}`,signed=(v,n)=>(v>0?"+":"-")+Math.abs(v).toFixed(n);
const pts=d=>(d>0?"+":"-")+(100*Math.abs(d)).toFixed(2);
const pick=(t,v,l)=>t+l.map(x=>x[1]).join(" "),doing=(t,b)=>{press_.push([t,b]);return `[${t}]`};
const number_=l=>{let v="";return {kids:[],get value(){return v},set value(x){v=String(x)}}};
const chance0=s=>({at:"slider",read:()=>s,enter:b=>b});
const press_=[];async function view(of){if(of==="weekon")return BODY;if(TOLD)return TOLD;throw {refused:"none"}}
"""


def shown(app, folder):
    """What the page says of it, and the steps its buttons would take."""
    html = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("const weekLeft=")
    body = html[i : html.index("// Here a week on ends.", i)]
    try:
        told = view(app, "weektold")
    except Unsupported:
        told = None
    stubs = STUBS.replace("HERE", json.dumps({"sel": {}}))
    stubs = stubs[: stubs.index("const dialogs=")]
    page = PAGE.replace("BODY", json.dumps(view(app))).replace("TOLD", json.dumps(told))
    end = """const k=await weeking(),steps=press_.map(([t,b])=>{try{return [t,typeof b==="function"?b():b]}
 catch(x){return [t,x]}});return JSON.stringify({text:text({kids:k.flat(9)}),steps});"""
    found = _script(stubs + page + body + end, folder)
    for wrong in ("undefined", "NaN", "[object", "null"):
        assert wrong not in found["text"], wrong
    return found["text"], dict(found["steps"])


@pytest.mark.parametrize("which", ["four", "soccer_", "cup_"])
def test_the_page_shows_each_stage_of_it(which, four, whole, cup_, tmp_path):
    place = {"four": four, "soccer_": whole, "cup_": cup_}[which]
    app = dealer(place)
    text, steps = shown(app, tmp_path)
    assert steps["Deal me one"] == {"do": "open"} and "How you do" not in text
    o = open_(app)
    text, steps = shown(app, tmp_path)
    assert o["team"]["name"] in text and "What was known that day" in text
    assert "What moved the forecast" not in text and "Forecast" not in text
    go = f"Say them, and go {o['days']} day{'s' * (o['days'] > 1)} on"
    assert "say first whether you remember" in steps[go]["refused"]
    assert steps["Leave it"] == {"do": "shut"}
    o = first(app, o)
    text, steps = shown(app, tmp_path)
    assert "Nothing of the forecast is told yet" in text and "What happened by" in text
    assert "What moved the forecast" not in text and "Forecast, at first" not in text
    # What is left as it was is kept, and said so.
    kept = {"do": "second", "chance": {"keep": True}}
    kept |= {"amount": {"keep": True}} if o["asks"]["amount"] else {}
    assert steps["Say them, and show me the forecast"] == kept
    second(app, o)
    text, steps = shown(app, tmp_path)
    assert "What moved the forecast" in text and "Forecast, later" in text
    assert "held until you ask how the season ended" in text
    assert "That did not happen" in text and "How the season ended" not in text
    assert steps["Tell me how this season ended"] == {"do": "ends"}
    assert steps["Another one"] == {"do": "open"}
    ends(app)
    text, steps = shown(app, tmp_path)
    assert "How the season ended" in text and "held until" not in text
    assert "Tell me how this season ended" not in steps and "Score at first" in text


def test_the_page_says_a_game_s_chance_is_over_the_strengths_where_seasons_draw_them(
    four, tmp_path
):
    for place, says in ((doubting([four])[0], "over all the strengths a season may draw"),
                        (four, "the chance the game is played with in every season")):  # fmt: skip
        app = dealer(place)
        through(app)
        assert view(app, "weektold")["game"]["how"] == "direct"
        text, _ = shown(app, tmp_path)
        assert says in text
        assert ("in every season" in text) is (place is four) and "every simulated" not in text


def test_the_page_has_it_among_the_parts_of_a_season_gone_by():
    html = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")
    assert '["weekon","A week on"]' in html and "weekon:weeking" in html
    assert 'k==="travel"||k==="blind"||k==="weekon"||k==="develop"?P.travels' in html


def test_a_question_without_a_name_comes_first(four):
    app = dealer(four)
    app.act({"do": "deal"})
    refused("a question without a name is on", app.act, {"do": "open"})
    refused("a question without a name is on", view, app)
