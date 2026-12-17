"""What a preview says is what comes of it: applied, kept, reopened and looked at anywhere."""

import json
import re
import shutil
import subprocess
from dataclasses import replace

import pytest

pytest.importorskip("numpy")

from statseye import Ledger
from statseye.core import Fact, instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.grammar import Action
from statseye.engine.season import server as web
from statseye.engine.season import views
from statseye.engine.season.application import Application, Kept
from statseye.engine.season.places import invented, league
from statseye.engine.season.server import page
from statseye.engine.season.timeline import Records

DRAWS = 400
NIGHT = "2026-11-18T00:35:00Z"
"""Two semifinals are on."""
GAME, OTHER = "1-4-game-2", "2-3-game-2"
CORRECTED = "game-04-1"
"""First told with its sides the wrong way round, and put right a day later."""
TEAMS = ("alder-bay", "brinmouth", "corran", "dunmere")
FORCED = {"force": {OTHER: {"winner": "dunmere"}}}


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    return league(tmp_path_factory.mktemp("four") / "four.sqlite")


@pytest.fixture(scope="module")
def app(place):
    return Application([place])


def at(app, cutoff=NIGHT, **more):
    return app.select({"cutoff": cutoff, "draws": DRAWS, **more})


def data(html):
    return json.loads(re.search(r'id="data">(.*?)</script>', html, re.S).group(1))


def titles(app, s) -> dict:
    """Every team's chance of the title by each page that shows what was put in."""
    told, found = {}, {}
    for view in ("simulate", "team", "explore", "tournament", "ask"):
        found[view] = {}
        for t in TEAMS:
            more = {"question": f"chance of champion({t})"} if view == "ask" else {"team": t}
            if view == "explore":
                more = {}
            told[view] = app.answer(view, s, **more)
            assert told[view]["selection"] == s.to_dict()
            body = told[view]["data"]
            found[view][t] = {
                "simulate": lambda b=body: b["now"]["chance"],
                "team": lambda b=body: next(
                    c["chance"] for c in b["chances"] if c["what"] == "champion"),
                "explore": lambda b=body, t=t: next(
                    r["chances"]["champion"] for r in b["table"] if r["team"] == t),
                "tournament": lambda b=body, t=t: b["reach"][t]["champion"],
                "ask": lambda b=body: b["answers"][-1]["rows"][0]["value"],
            }[view]()  # fmt: skip
    assert len({x["simulation"] for x in told.values()}) == 1
    (look,) = data(page(app, s, "explorer"))["sports"]["basketball"]["season"]["looks"]
    assert look["provenance"]["simulation_id"] == told["simulate"]["simulation"]
    found["in full"] = {t: look["chances"][t]["champion"]["p"] for t in TEAMS}
    return found


def games(app, s) -> dict:
    """The chance of every game that is left, by each page that shows it."""
    found: dict = {}

    def add(page, g):
        if g["status"] != "settled":
            found.setdefault(g["id"], {})[page] = g["odds"]

    for t in TEAMS:
        for g in app.answer("simulate", s, team=t)["data"]["next"]:
            add("simulate", g)
        for g in app.answer("team", s, team=t)["data"]["games"]:
            add("team", g)
    for id in list(found):
        add("outcome", app.answer("outcome", s, id=id)["data"])
    for g in data(page(app, s, "explorer"))["sports"]["basketball"]["coming"]:
        found[g["id"]]["in full"] = dict(zip(("home", "draw", "away"), g["chance"], strict=True))
    return found


def agree(app, s) -> dict:
    """Every page says the same of this selection, and it is what the simulation holds."""
    future, shown = app.world(s).future, titles(app, s)
    right = {t: views._share(future, views._asked(future, t)["champion"])[0] for t in TEAMS}
    for name, held in shown.items():
        assert held == pytest.approx(right, abs=1e-6 if name == "in full" else 0), name
    shown = games(app, s)
    assert any("simulate" in by for by in shown.values())
    assert any("in full" in by for by in shown.values()) or s.scenario
    for id, by in shown.items():
        law = future.plan.ends(id)
        right_ = {k: float(law.chance[law.winner == w].sum())
                  for k, w in (("home", 1), ("draw", 0), ("away", -1))}  # fmt: skip
        assert {"team", "outcome"} <= set(by)
        for name, odds in by.items():
            assert odds == pytest.approx(right_, abs=1e-6 if name == "in full" else 0), (id, name)
    return right


# The way there and back.


@pytest.mark.parametrize("scenario", [None, FORCED], ids=["as it is", "another game put in"])
@pytest.mark.parametrize("cutoff", [NIGHT, "2026-10-28T09:00:00Z"], ids=["live", "corrected"])
def test_from_a_chance_to_another_season_and_back(place, tmp_path, cutoff, scenario):
    """The second night follows the correction of a result, and has a game of it turned."""
    app = Application([place], folder=tmp_path)
    if scenario and cutoff != NIGHT:
        scenario = {"force": {"game-06-2": {"winner": "dunmere"}}}
    start = at(app, cutoff, scenario=scenario)
    began = agree(app, start)
    # A chance, the game that moved it, and the possession that decided that.
    told = app.answer("trace", start, team="dunmere")["data"]
    assert told["now"]["chance"] == began["dunmere"]
    moved = {x["fixture"] for x in told["steps"]}
    id = GAME if cutoff == NIGHT else CORRECTED
    assert id in moved
    rows = app.answer("game", start, id=id, team="dunmere")["data"]["possessions"]
    n = max(rows[10:], key=lambda p: abs(p["by"]))["n"]
    seen = app.answer("possession", start, id=id, n=n, team="dunmere")["data"]
    assert len(seen["ways"]) >= 3 and all(w["why"] is None for w in seen["ways"])
    assert len(seen["kept"]) == (1 if scenario else 0)
    # The chance its seasons begin from is the one the game had at that very moment.
    then = app.select(seen["selection"])
    told = app.world(then).projection.record["live"][id]["chance"]
    assert seen["wins"]["known"] == app.answer("game", then, id=id)["data"]["chance"] == told
    assert len({w["simulation"] for w in seen["ways"]}) == len(seen["ways"])
    for k, way in enumerate(seen["ways"]):
        there = app.select(way["selection"])
        assert there.to_dict() == way["selection"]
        assert there.scenario == start.scenario
        assert app.world(there).after.id == way["simulation"]
        told = app.answer("simulate", there, team="dunmere")["data"]["now"]
        assert told["chance"] == way["after"]
        assert app.answer("outcome", there, id=id)["data"]["odds"]["home"] == way["wins"]
        if k > 1:
            continue
        assert agree(app, there)["dunmere"] == way["after"]
        # Kept, and opened by a program that has worked nothing out yet.
        web.keep(app, {"kind": "scenarios", "name": way["way"], "selection": way["selection"]})
        again = Application([place], folder=tmp_path)
        for opened in (way["selection"], json.loads(json.dumps(way["selection"]))):
            fresh = again.select(opened)
            assert again.world(fresh).after.id == way["simulation"]
        # Put in from the list of those kept, when a later time is selected.
        row = next(r for r in again.answer("scenarios", at(again, cutoff))["data"]["rows"]
                   if r["name"] == way["way"])  # fmt: skip
        assert row["selection"] == way["selection"] and row["simulation"] == way["simulation"]
        assert row["told"]["dunmere"]["chance"] == way["after"]
        assert agree(again, again.select(row["selection"]))["dunmere"] == way["after"]
    # What the changes were measured from is a season one can go to as well.
    base = app.select(seen["selection"])
    assert app.answer("simulate", base, team="dunmere")["data"]["now"]["chance"] == seen["chance"]
    for way in seen["ways"]:
        assert way["after"] - seen["chance"] == pytest.approx(way["change"], abs=1e-12)
    # And back.
    assert agree(app, start) == began
    plain = app.select({**start.to_dict(), "scenario": None})
    assert agree(app, plain) == agree(Application([place]), plain)


def test_a_preview_belongs_to_the_scenario_it_was_asked_with(app):
    """Asked in turn with and without another game put in, by a program that keeps its answers."""
    found = {}
    for scenario in (None, FORCED, {"force": {OTHER: {"winner": "brinmouth"}}}, None, FORCED):
        s = at(app, scenario=scenario)
        told = app.answer("possession", s, id=GAME, n=80, team="dunmere")["data"]
        for w in told["ways"]:
            alone = Application(list(app.places.values()))
            there = alone.select({**s.to_dict(),
                                  "turned": {"game": GAME, "possession": 80, "way": w["way"]}})  # fmt: skip
            assert there.to_dict() == w["selection"]
            right = alone.answer("simulate", there, team="dunmere")["data"]["now"]["chance"]
            assert w["after"] == right
            found.setdefault(w["way"], set()).add(right)
    assert all(len(x) == 3 for x in found.values())


def test_the_turned_possession_is_replaced_and_the_scenario_is_not(app):
    """One possession at a time is turned. A preview asked while one is takes its place."""
    s = at(app, scenario=FORCED, turned={"game": GAME, "possession": 80, "way": "away three"})
    told = app.answer("possession", s, id=GAME, n=76, team="dunmere")["data"]
    for w in told["ways"]:
        assert w["selection"]["turned"] == {"game": GAME, "possession": 76, "way": w["way"]}
        assert w["selection"]["scenario"] == s.scenario.to_dict()
    assert told["selection"]["turned"] is None


def test_what_was_told_at_the_same_moment_is_not_put_down_to_the_possession(app):
    """A rebound comes with the miss. The seasons begin with it, and the possession ends before."""
    apart = 0
    for n in range(20, 81, 5):
        told = app.answer("possession", at(app), id=GAME, n=n)["data"]
        after, known = told["wins"]["after"], told["wins"]["known"]
        base = app.world(app.select(told["selection"]))
        assert known == base.before.plan.ends(GAME).wins()
        missed = told["items"][-1]["kind"] == "attempt"
        assert (abs(after - known) > 1e-3) == missed
        apart += missed
    assert 2 < apart < 12


def test_what_cannot_be_put_together_is_said_before_it_is_chosen(app, place):
    """A result that is rewritten now was not there to rewrite when the possession was over."""
    f = place.read(instant("2026-11-24T12:00:00Z")).season.fixture(GAME)
    lost = f.home if f.result.winner < 0 else f.away
    s = at(app, "2026-11-24T12:00:00Z",
           scenario={"force": {OTHER: {"home": 99, "away": 90, "rewrite": True},
                               GAME: {"winner": lost, "rewrite": True}}})  # fmt: skip
    assert app.world(s).future
    told = app.answer("possession", s, id="game-10-1", n=40, team="dunmere")["data"]
    assert "does not hold at that moment" in told["why"] and told["ways"] == []
    assert told["items"] and told["chance"] is None


def test_a_way_that_cannot_be_played_says_why_and_leaves_the_rest(app, monkeypatch):
    real = Application._went

    def went(self, before, turn, way):
        if way.label == "away miss":
            raise Unsupported("nobody can say")
        return real(self, before, turn, way)

    monkeypatch.setattr(Application, "_went", went)
    fresh = Application(list(app.places.values()))
    ways = fresh.answer("possession", at(fresh), id=GAME, n=80, team="corran")["data"]["ways"]
    held = {w["way"]: w for w in ways}
    out = held.pop("away miss")
    assert "nobody can say" in out["why"] and out["selection"] is None and out["after"] is None
    assert held and all(w["selection"] and w["why"] is None for w in held.values())


def test_a_kept_scenario_is_still_one_file_away(place, tmp_path):
    """Nothing but its name and what is put in is kept, so it is worked out again each time."""
    app = Application([place], folder=tmp_path)
    s = at(app, scenario=FORCED, turned={"game": GAME, "possession": 80, "way": "away three"})
    web.keep(app, {"kind": "scenarios", "name": "both", "selection": s.to_dict()})
    held = Kept(tmp_path).body["scenarios"]["both"]
    assert held["changes"] == FORCED and held["turned"]["possession"] == 80
    other = Application([replace(place, title="opened again")], folder=tmp_path)
    (row,) = other.answer("scenarios", at(other))["data"]["rows"]
    assert row["simulation"] == app.world(s).after.id


# One chance for each game.


def test_a_result_put_in_is_certain_and_what_it_was_is_told_apart(app):
    was = app.answer("outcome", at(app), id=GAME)["data"]["odds"]
    assert 0 < was["home"] < 1
    for side, right in (("alder-bay", (0.0, 0.0, 1.0)), ("corran", (1.0, 0.0, 0.0))):
        s = at(app, scenario={"force": {GAME: {"winner": side}}})
        for page_, by in games(app, s)[GAME].items():
            assert tuple(by.values()) == right, page_
        for told in (
            app.answer("outcome", s, id=GAME)["data"],
            next(g for g in app.answer("simulate", s)["data"]["next"] if g["id"] == GAME),
            next(g for g in app.answer("team", s, team="corran")["data"]["games"]
                 if g["id"] == GAME),
        ):  # fmt: skip
            assert told["was"] == was and told["put"] == {"winner": side}
        # The day and the game's own page tell of it as it was.
        (day,) = [g for g in app.answer("today", s)["data"]["games"] if g["id"] == GAME]
        assert day["odds"] == was == app.answer("game", s, id=GAME)["data"]["odds"]


def test_a_game_that_was_not_touched_has_nothing_to_tell_apart(app):
    s = at(app, scenario=FORCED)
    told = {g["id"]: g for g in app.answer("simulate", s)["data"]["next"]}
    assert told[GAME]["was"] is None and told[OTHER]["was"] and told[GAME]["put"] is None
    assert all(g["was"] is None for g in app.answer("simulate", at(app))["data"]["next"])


def test_a_result_rewritten_stands_beside_the_one_on_record(app):
    s = at(app, scenario={"force": {CORRECTED: {"home": 70, "away": 110, "rewrite": True}}})
    known = app.world(s).season.fixture(CORRECTED).result
    for told in (
        app.answer("outcome", s, id=CORRECTED)["data"],
        next(g for g in app.answer("team", s, team="dunmere")["data"]["games"]
             if g["id"] == CORRECTED),
    ):  # fmt: skip
        assert (told["result"]["home"], told["result"]["away"]) == (70, 110)
        assert (told["recorded"]["home"], told["recorded"]["away"]) == (known.home, known.away)
    assert app.answer("game", s, id=CORRECTED)["data"]["result"]["home"] == known.home
    agree(app, s)
    body = data(page(app, s, "explorer"))["sports"]["basketball"]
    assert any("against what happened" in x for x in body["put"])


def test_the_explorer_in_full_is_the_selected_season_and_says_what_is_in_it(app):
    s = at(app, scenario=FORCED, turned={"game": GAME, "possession": 80, "way": "away three"})
    one, two = (data(page(app, x, "explorer"))["sports"]["basketball"] for x in (at(app), s))
    assert "put" not in one and len(two["put"]) == 2
    assert two["put"][1] == "possession 80 of Alder Bay at Corran is a three for Alder Bay"
    assert one["season"]["looks"][0]["chances"] != two["season"]["looks"][0]["chances"]


def test_the_explorer_holds_no_game_against_a_result_that_was_made_up(app):
    """The actions are those that were played. The result put in is not theirs to agree with."""
    id = app.world(at(app, "2026-11-12T12:00:00Z")).season.settled[-1].id
    for scenario, right in (({}, True), ({id: {"home": 70, "away": 110, "rewrite": True}}, None)):
        s = at(app, "2026-11-12T12:00:00Z", scenario={"force": scenario})
        body = data(page(app, s, "explorer"))["sports"]["basketball"]
        assert next(g for g in body["games"] if g["id"] == id)["agrees"] is right


# A possession that ended the game.


def ended(place, facts, path, id, home, away, *, won=()):
    """The same records with one game ended by that score, all its last minute told at once."""
    (source,) = place.records.sources
    acts = [f for f in facts if f.event_id == id and f.kind == "action"]
    over, found = max(f.received_at for f in acts), []
    last = sorted((Action.of(f) for f in acts), key=lambda a: a.sequence)[-LAST:]
    sides = place.records.read(place.end).season.fixture(id).sides
    for f in facts:
        if f.event_id == id and f.kind == "action" and Action.of(f).name in {a.name for a in last}:
            a = replace(Action.of(f), available_at=over)
            if a.name in won:
                a = replace(a, kind="score", points=won[a.name], detail={})
            f = a.fact(f.source)
        if f.event_id == id and f.kind == "result":
            score = dict(zip(sides, (home, away), strict=True))
            f = Fact.from_dict({**f.to_dict(), "value": {"score": score}})
        found.append(f)
    with Ledger(path) as ledger:
        ledger.append(found, provenance={"simulated": True})
    competition = place.records.competition
    return replace(place, open=lambda: Records(competition, [replace(source, ledger=Ledger(path))]))


LAST = 4
"""Actions of a game that are told together with its end."""
CLOSE = "game-04-2"
"""One that was 117-118 with the home side on the ball, and ended so after two misses."""


@pytest.fixture(scope="module")
def histories(place, tmp_path_factory):
    """The close game as it went, and with its last shot going in. Nobody can tell before it."""
    folder = tmp_path_factory.mktemp("histories")
    (source,) = place.records.sources
    facts = list(source.ledger.view(source.scope).changes(place.end))
    missed = ended(place, facts, folder / "missed.sqlite", CLOSE, 117, 118)
    made = ended(place, facts, folder / "made.sqlite", CLOSE, 119, 118, won={"a333": 2})
    return Application([missed]), Application([made])


@pytest.mark.parametrize("scenario", [None, {"force": {"game-06-2": {"winner": "dunmere"}}}])
def test_another_end_knows_nothing_of_the_one_it_replaces(histories, scenario):
    """What was the same until the last shot is the same in every season without it."""
    told = []
    for app in histories:
        s = at(app, scenario=scenario)
        told.append([app, *(app.answer("possession", s, id=CLOSE, n=193, team=t)["data"]
                            for t in TEAMS)])  # fmt: skip
    (one, *left), (two, *right) = told
    assert left[0]["ended"]["home"] == 117 and right[0]["ended"]["home"] == 119
    for a, b in zip(left, right, strict=True):
        assert (a["at"], a["stood"], a["wins"]["before"]) == (
            b["at"],
            b["stood"],
            b["wins"]["before"],
        )
        assert len(a["ways"]) > 3
        for x, y in zip(a["ways"], b["ways"], strict=True):
            assert x["why"] is None and (x["way"], x["chance"]) == (y["way"], y["chance"])
            assert (x["wins"], x["after"]) == (y["wins"], y["after"])
            # And on every page of the season it leads to.
            assert x["selection"] == y["selection"]
        assert a["chance"] != b["chance"]  # What did happen is another thing in each.
    way = left[0]["ways"][0]["selection"]
    assert agree(one, one.select(way)) == agree(two, two.select(way))


def test_no_chance_is_learned_from_the_game_it_is_of(place, app, monkeypatch):
    """Whatever gives the chances is never shown the end of a game that is to end another way."""
    season = app.world(at(app, "2026-11-12T12:00:00Z")).season
    for f in [f for f in season.fixtures if f.status == "settled"][::3]:
        seen = []

        def learned(season, seen=seen):
            seen.append(season)
            return place.provider(season)

        mine = Application([replace(place, provider=learned)])
        s = at(mine, "2026-11-12T12:00:00Z")
        rows = mine.answer("game", s, id=f.id)["data"]["possessions"]
        world = mine.world(s)
        seen.clear()
        turn = mine._turned(place=mine.place(s), cutoff=s.cutoff, game=f.id,
                            possession=rows[-1]["n"])  # fmt: skip
        (shown,) = seen
        assert shown.fixture(f.id).result is None
        # All else is as it was known when the possession was over.
        then = place.read(turn.over).season
        assert [g for g in shown.fixtures if g.id != f.id] == [
            g for g in then.fixtures if g.id != f.id]  # fmt: skip
        # Nor is the game followed with chances that were learned from it.
        seen.clear()
        views._chances(mine, world, world.season.fixture(f.id))
        (shown,) = seen
        assert shown.fixture(f.id).result is None and shown.cutoff == f.starts


def test_a_round_can_be_won_by_the_other_side_after_all(app, place):
    """The last possession of each game that ended a series."""
    season = app.world(at(app, stamp(place.end))).season
    last = {}
    for f in sorted(season.fixtures, key=lambda f: f.starts):
        if f.stage == "playoffs":
            last[frozenset(f.sides)] = f
    assert len(last) == 3
    for f in last.values():
        s = at(app, stamp(place.end))
        n = app.answer("game", s, id=f.id)["data"]["possessions"][-1]["n"]
        turn = app._turned(place, s.cutoff, f.id, n)
        loser = f.away if f.result.winner > 0 else f.home
        told = app.answer("possession", s, id=f.id, n=n, team=loser)["data"]
        assert told["chance"] == 0
        assert told["ways"] and all(w["why"] is None for w in told["ways"])
        for w in told["ways"]:
            world = app.world(app.select(w["selection"]))
            law = turn.ways[w["way"]].law
            assert world.after.plan.live[f.id].to_dict() == law.to_dict()
            open_ = law.wins() if loser == f.home else 1 - law.wins()
            assert w["after"] > 0 or open_ < 0.01
            assert w["wins"] == pytest.approx(law.wins(), abs=1e-12)


# What a game was worth.


def test_what_a_game_is_worth_belongs_to_the_season_that_was_put_in(app):
    """Asked in turn of three seasons that begin from the same one."""
    found = set()
    for winner in (None, "brinmouth", "dunmere"):
        s = at(app, scenario=winner and {"force": {OTHER: {"winner": winner}}})
        told = app.answer("outcome", s, id=GAME, team="corran")["data"]["stake"]
        alone = Application(list(app.places.values()))
        assert told == alone.answer("outcome", s, id=GAME, team="corran")["data"]["stake"]
        row = next(g for g in app.answer("simulate", s, team="corran")["data"]["next"]
                   if g["id"] == GAME)  # fmt: skip
        assert row["stake"] == told
        found.add(told["worth"])
    assert len(found) > 1


def test_a_correction_moves_the_season_and_not_what_the_game_had_been_worth(app):
    found = {}
    for day in (27, 28):
        s = at(app, f"2026-10-{day}T09:00:00Z", draws=4000)
        for t in TEAMS:
            told = app.answer("game", s, id=CORRECTED, team=t)["data"]
            found[day, t] = told["result"], told["stake"]
            # The same on the page where a result is put in.
            assert app.answer("outcome", s, id=CORRECTED, team=t)["data"]["stake"] == told["stake"]
    for t in TEAMS:
        (first, one), (then, two) = found[27, t], found[28, t]
        assert (first["home"], first["away"]) == (then["away"], then["home"])
        assert one == two
        assert one.get("told", first["winner"]) == first["winner"] != then["winner"]
    assert found[28, "dunmere"][1]["worth"] != 0
    f = app.world(s).season.fixture(CORRECTED)
    assert found[28, f.home][1]["worth"] >= 0 >= found[28, f.away][1]["worth"]
    # What the correction did is a step of its own.
    steps = app.answer("trace", s, team="dunmere")["data"]["steps"]
    kinds = [x["kind"] for x in steps if x["fixture"] == CORRECTED]
    assert kinds == ["results", "revisions"]


# A draw is nobody's win.


@pytest.fixture(scope="module")
def soccer(tmp_path_factory):
    app = Application(invented(tmp_path_factory.mktemp("soccer"), ["soccer"]))
    return app, app.select({"draws": 200})


def javascript(source: str, folder) -> str:
    """What a script returns, run by whichever engine is to hand."""
    file = folder / "run.js"
    if shutil.which("node"):
        file.write_text(f"(async()=>{{{source}}})().then(x=>process.stdout.write(String(x)))")
        command = ["node", str(file)]
    elif shutil.which("osascript"):
        # It waits for no promise, so nothing in the source may have to be waited for.
        file.write_text(f"(()=>{{{re.sub('async|await', '', source)}}})()")
        command = ["osascript", "-l", "JavaScript", str(file)]
    else:
        pytest.skip("nothing here runs JavaScript")
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()


STUBS = """
const el=(tag,options,...children)=>children.flat(9).filter(x=>x!=null&&x!==false);
const same=x=>x,gameLink=same,md=same,hm=same,pct=x=>x,cells=same,cap=same,name=same,what_=same;
const teamPick=same,card=same,gamePick=same,match=g=>g.id,button=same,link=same,moved=same,way=same;
const num=same,person=same,worth_=s=>s.worth,quiet=same,note=same,bad=same,chance=same,full_=same;
const section=(title,text,...more)=>more,force=same,plural=same;
const C={field:null},tables=[],table=(head,rows)=>{tables.push([head,rows]);return rows};
"""


def drawn(told, function: str, here: dict, folder) -> list:
    """The tables a part of the real page makes of what a view told."""
    code = web.shell().rsplit("<script>", 1)[1]
    start = code.index(f"async function {function}()")
    body = code[start : code.index("\nasync function", start + 1)]
    source = (f"{STUBS}const here={json.dumps(here)},view=async()=>({json.dumps(told)});{body}\n"
              f"await {function}();return JSON.stringify(tables)")  # fmt: skip
    return json.loads(javascript(source, folder))


def test_the_other_sides_chance_leaves_the_draw_out(soccer, tmp_path):
    app, s = soccer
    future = app.world(s).future
    f = next(f for f in future.season.remaining)
    law = future.plan.ends(f.id)
    assert law.level and law.turned().wins() < 1 - law.wins() - 0.1
    for team, right in ((f.home, law.wins()), (f.away, law.turned().wins())):
        told = app.answer("team", s, team=team)["data"]
        tables = drawn(told, "team", {"team": team}, tmp_path)
        rows = next(rows for head, rows in tables if head[-1] == "Chance")
        assert next(r[-1] for r in rows if f.id in r[0]) == pytest.approx(right, abs=1e-15)
    told = app.answer("simulate", s, team=f.home)["data"]
    tables = drawn(told, "rest", {"team": f.home, "sel": {}}, tmp_path)
    (head, rows), = [t for t in tables if "Away win" in t[0]]  # fmt: skip
    for g, row in zip(told["next"], rows, strict=True):
        cells = dict(zip(head, row, strict=True))
        shown = [cells[k][0] for k in ("Home win", "Draw", "Away win")]
        assert shown == list(g["odds"].values()) and sum(shown) == pytest.approx(1)


def test_every_page_has_the_draw_of_a_soccer_game(soccer):
    app, s = soccer
    told = app.answer("simulate", s)["data"]["next"]
    (one,) = data(page(app, s, "explorer"))["sports"].values()
    for g in one["coming"]:
        own = next(x for x in told if x["id"] == g["id"])["odds"]
        assert list(own.values()) == pytest.approx(g["chance"], abs=1e-6) and own["draw"] > 0.1
    drawn_ = app.select({**s.to_dict(), "scenario": {"force": {told[0]["id"]: {"winner": None}}}})
    got = app.answer("outcome", drawn_, id=told[0]["id"])["data"]
    assert got["odds"] == {"home": 0.0, "draw": 1.0, "away": 0.0} and got["was"] == told[0]["odds"]
