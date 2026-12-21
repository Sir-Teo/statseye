"""Whole seasons replayed, every kind of prediction held to what came, and how that can fail."""

import json
from dataclasses import replace
from datetime import timedelta
from math import isclose
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")
import numpy as np
from test_engine_season_horizons import unsaid
from test_engine_season_travel import until

from statseye.core import Fact, canonical, instant, stamp
from statseye.engine.future import EventKey
from statseye.engine.grammar import Action
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.season import __main__ as command
from statseye.engine.season import places
from statseye.engine.season import replays as r
from statseye.engine.season import yardstick as y
from statseye.engine.season.application import Application
from statseye.engine.season.ask import World, ask
from statseye.engine.season.horizons import Forecast
from statseye.engine.season.settle import OPEN, YES, came_about
from statseye.engine.season.timeline import Records
from statseye.engine.season.workspace import Scenario
from statseye.engine.trajectory import Attack, Possessions
from statseye.ledger import Ledger

DRAWS = 200


@pytest.fixture(scope="module")
def four(tmp_path_factory):
    return places.league(tmp_path_factory.mktemp("four") / "four.sqlite")


@pytest.fixture(scope="module")
def table(tmp_path_factory):
    return places.exhibit(tmp_path_factory.mktemp("table") / "soccer.sqlite", "soccer")


@pytest.fixture(scope="module")
def moments(four, tmp_path_factory):
    """Every moment of the league of four, as a run would keep them."""
    folder = tmp_path_factory.mktemp("copies")
    return [r.moment(four, at, to, draws=DRAWS, seed=42, folder=folder)
            for at, to in y.moments(four)]  # fmt: skip


# The scores.


def test_an_amount_is_scored_by_how_far_the_chances_were_from_it():
    assert r.ranked([[4.0, 1.0]], 4.0) == 0 and r.ranked([[4.0, 1.0]], 1.0) == 3
    assert r.ranked([[4.0, 1.0]], 9.0) == 5  # Nobody had it. It is as far off as it was.
    assert isclose(r.ranked([[0.0, 0.5], [2.0, 0.5]], 1.0), 0.5)
    rng = np.random.default_rng(3)
    for _ in range(40):  # The same by its other definition: E|X-y| less half of E|X-X'|.
        values = np.sort(rng.choice(np.arange(-9, 10), 5, replace=False)).astype(float)
        p, came = rng.dirichlet(np.ones(5)), float(rng.integers(-12, 13))
        other = p @ abs(values - came) - p @ abs(values[:, None] - values) @ p / 2
        assert isclose(r.ranked(zip(values, p, strict=True), came), other, abs_tol=1e-9)


def test_who_met_is_scored_for_each_tie():
    assert r.pairs({"a b": 1.0, "c d": 1.0}, ["a b", "c d"]) == 0
    assert r.pairs({"a c": 1.0, "b d": 1.0}, ["a b", "c d"]) == 1
    assert isclose(r.pairs({"a b": 0.5, "a c": 0.5}, ["a b"]), 0.25)
    assert isclose(r.pairs({}, ["a b"]), 0.5)
    with pytest.raises(ValueError, match="nobody met"):
        r.pairs({"a b": 1.0}, [])


def test_the_middle_of_a_spread_holds_what_it_says():
    told = [[float(v), 0.1] for v in range(10)]
    assert r.between(told) == (0.0, 8.0, pytest.approx(0.9)) or r.between(told)[2] >= 0.8
    assert r.between([[3.0, 1.0]]) == (3.0, 3.0, 1.0)


# What is asked of everything the engine offers.


def test_everything_the_engine_offers_is_scored_or_said_why_not(moments, table, tmp_path):
    at, to = y.moments(table)[3]
    other = [r.moment(table, at, to, draws=50, seed=1, folder=tmp_path)]
    for held, place in ((moments, None), (other, table)):
        offered = {h["key"] for h in held[0]["issued"]["horizons"]}
        assert offered == {h.horizon for h in r.KINDS.values()} | set(r.ELSEWHERE) | {
            "period", "honours", "seasons"}  # fmt: skip
        kinds = {k: {"scored": 1, "early": 0, OPEN: 0} for k in r.KINDS}
        told = r.rest(held, kinds)
        assert {"period", "honours", "seasons", "player", "day"} <= set(told)
        assert all(told.values()) and r.GAP not in told.values()
        assert ("postseason" in told) == (place is table)
    more = [{"issued": {**moments[0]["issued"], "horizons": [
        {"key": "weather", "status": "supported", "rests": ""}]}}]  # fmt: skip
    assert r.rest(more, kinds) == {"weather": r.GAP}
    fine = {"checks": {"copy": {}}, "rest": {"day": "why"}, "audit": {"findings": []}}
    body = lambda **how: {"failed": [], "seasons": [fine, {**fine, **how}]}  # noqa: E731
    assert r.sound(body()) and not r.sound(body(rest={"weather": r.GAP}))
    assert not r.sound(body(checks={"copy": {}, "day": {"then": "another chance"}}))
    assert not r.sound({**body(), "failed": [{}]})
    # A forecast that was far from what came is no fault of the code. One that adds up to 1.2 is.
    found = lambda *checks: {"findings": [{"check": x} for x in checks]}  # noqa: E731
    assert r.sound(body(audit=found("enough", "calibration", "coverage", "together")))
    for wrong in ("sums", "outcomes", "sides", "inputs", "bounds", "sampling"):
        assert not r.sound(body(audit=found("enough", wrong))), wrong


def test_what_stands_beside_each_kind_is_said_what_it_is(moments):
    for kind, how in r.KINDS.items():
        assert how.beside and set(how.beside) <= set(r.BESIDE), kind
        for held in moments:
            rows = held["after"]["put"] if kind == "put" else held["issued"]["told"].get(kind, [])
            for row in rows:
                told = (
                    [row["chances"]] if "chances" in row else [w for w in row["ways"].values() if w]
                )
                for chances in told:
                    assert set(chances) == {y.FORECAST, *how.beside}, kind
                    for c in chances.values():
                        total = sum(p for _, p in c) if how.counts else sum(c.values())
                        assert kind == "meets" or isclose(total, 1, abs_tol=1e-9), kind


def test_what_is_settled_is_not_asked_about(four, table, moments, tmp_path):
    seen = set()
    for (at, _), m in zip(y.moments(four), moments, strict=True):
        told, season = m["issued"]["told"], four.read(at).season
        left = {t for f in season.fixtures if f.remaining and f.stage == "regular" for t in f.sides}
        assert {q["team"] for q in told["record"]} == {q["team"] for q in told["place"]} == left
        for q in told["meets"]:
            ties = [x for x in season.competition.bracket.ties if x.round == q["round"]]
            for chances in q["chances"].values():
                assert all(a < b for a, b in (pair.split() for pair in chances))
                assert isclose(sum(chances.values()), len(ties), abs_tol=1e-9)
            assert min(q["chances"]["alike"].values()) < 1
            seen.add(q["round"])
    assert len(seen) == 2 and not moments[-1]["issued"]["told"]["meets"]
    # Where a game can be drawn, winning all of some is one way in three for each.
    at, to = y.moments(table)[2]
    told = r.moment(table, at, at + 3 * (to - at), draws=50, seed=1, folder=tmp_path)
    sweeps = told["issued"]["told"]["sweep"]
    assert len(sweeps) > 3 and all(
        isclose(q["chances"]["even"][YES], 3 ** -len(q["games"])) for q in sweeps)  # fmt: skip


def test_nothing_that_is_issued_knows_what_came(four, moments, tmp_path):
    """Of records that end there, a moment asks and says the same. The rest is only known later."""
    for k in (1, 5, 8):
        at, to = y.moments(four)[k]
        less = until(four, at, tmp_path / f"{k}.sqlite")
        app = Application([less])
        f = Forecast(app, app.select({"cutoff": stamp(at), "draws": DRAWS, "seed": 42}))
        played = y.play(less, at, draws=DRAWS, seed=42, forecast=f.world)
        first = y.issue(less, at, to, draws=DRAWS, seed=42, played=played)
        told, mine = r.ahead(played.futures, played.season, first["asked"]), moments[k]["issued"]
        assert first["simulations"] == mine["simulations"]
        for kind, rows in told.items():
            assert canonical(rows) == canonical(mine["told"][kind]), kind
        assert mine["used"] <= mine["at"]


# The answers are the application's own.


def test_the_answers_are_those_of_the_application(four, moments):
    k = next(k for k, m in enumerate(moments) if m["issued"]["told"]["wins"])
    at, to = y.moments(four)[k]
    app = Application([four])
    f = Forecast(app, app.select({"cutoff": stamp(at), "draws": DRAWS, "seed": 42}))
    told = moments[k]["issued"]["told"]
    assert moments[k]["issued"]["simulations"][y.FORECAST] == f.future.id
    names = {t.id: t.name for t in f.season.competition.teams}

    def value(what: str) -> float:
        # One game asked by itself is told by the chance it is played with. As a part of two
        # things together it is the count of the same seasons, and that is kept beside it.
        row = ask(World(future=f.future), f"chance of {what}").rows[0]
        return (row.get("sampled") or row)["value"]

    week = {x["team"]: x for x in f.week(at.astimezone(f.zone).date(), (to - at).days)}
    assert len([row for row in told["wins"] if week[row["team"]]["ids"] == row["games"]]) >= 2
    for row in told["wins"]:
        there = week[row["team"]]
        if there["ids"] != row["games"]:
            continue
        assert row["chances"][y.FORECAST] == [
            [v, p] for v, p in zip(there["wins"]["values"], there["wins"]["chances"], strict=True)]  # fmt: skip
        (sweep,) = (q for q in told["sweep"] if q["team"] == row["team"])
        assert isclose(sweep["chances"][y.FORECAST][YES], there["all"]["chance"], abs_tol=1e-12)
        assert isclose(sweep["chances"]["even"][YES], 2 ** -len(row["games"]))
    for row in told["both"][:6]:
        thing = row["what"]
        team = json.dumps(names[row["team"]])
        thing = f"champion({team})" if thing == "champion" else (
            f"reaches({team}, {json.dumps(thing[8:])})")  # fmt: skip
        won = f"beats({team}, {json.dumps(row['game'])})"
        both = value(f"{won} and {thing}")
        assert isclose(row["chances"][y.FORECAST][YES], both, abs_tol=1e-12)
        parts = [value(x) for x in (won, thing)]
        assert row["parts"] == pytest.approx(parts)
        assert isclose(row["chances"]["apart"][YES], parts[0] * parts[1])
        (given,) = (q for q in told["given"] if q["id"] == row["id"].replace("both", "given"))
        assert isclose(given["ways"]["won"][y.FORECAST][YES] * parts[0], both, abs_tol=1e-12)
        lost = given["ways"]["lost"][y.FORECAST][YES] * (1 - parts[0])
        assert isclose(lost + both, parts[1], abs_tol=1e-12)
        assert given["ways"]["drawn"] is None  # Nobody draws here, so no season has it.


def test_results_put_in_are_those_of_the_days_that_followed(four, moments):
    at, to = y.moments(four)[3]
    put = moments[3]["after"]["put"]
    then = four.read(min(to, four.end)).season
    known = [f for f in then.fixtures if f.result is not None and at < f.starts <= to]
    assert put and {q["games"] for q in put} == {len(known)}
    app = Application([four])
    season = four.read(at).season
    scenario = Scenario.of(season, force={f.id: f.result for f in known})
    future = app.world(app.select({"cutoff": stamp(at), "draws": DRAWS, "seed": 42,
                                   "scenario": scenario})).future  # fmt: skip
    plain = app.world(app.select({"cutoff": stamp(at), "draws": DRAWS, "seed": 42})).future
    assert any(q["chances"][y.FORECAST] != q["chances"]["before"] for q in put)
    for q in put:
        team, what = plain.team(q["ask"]["team"]), q["ask"]["what"]
        event = team.champion if what == "champion" else team.reaches(what[8:])
        assert isclose(q["chances"]["before"][YES], plain.estimate(event).probability,
                       abs_tol=1e-12)  # fmt: skip
        team = future.team(q["ask"]["team"])
        event = team.champion if what == "champion" else team.reaches(what[8:])
        assert isclose(q["chances"][y.FORECAST][YES], future.estimate(event).probability,
                       abs_tol=1e-12)  # fmt: skip


# A game that is on.


KEY = EventKey("basketball", "a", "b", "c")


def act(n, kind, side=None, points=0, clock=None, period=1, **detail):
    return Action(KEY, n, kind, period=period, clock=clock, side=side, points=points,
                  detail=detail)  # fmt: skip


@pytest.mark.parametrize("what, said", [
    (act(1, "score", "home", 2, 300.0, type="Jump Shot"), "home two"),
    (act(1, "score", "away", 3, 300.0, type="Jump Shot"), "away three"),
    (act(1, "attempt", "away", 0, 300.0, type="Hook Shot"), "away miss"),
    (act(1, "turnover", "home", 0, 300.0, type="Bad Pass"), "home turnover"),
    (act(1, "period_end", None, 0, 0.0), "the period ends"),
    (act(1, "score", "home", 1, 300.0, type="Free Throw - 1 of 2"), r.OTHER),
    (act(1, "attempt", "home", 0, 300.0, type="Free Throw - 1 of 2"), r.OTHER),
])  # fmt: skip
def test_what_was_done_next_is_told_in_the_words_of_the_chances(what, said):
    before = [act(0, "foul", "away", 0, 310.0), act(0, "substitution", "home", 0, 310.0)]
    reading = lambda a: (SimpleNamespace(action=a), None)  # noqa: E731
    assert r.follows(map(reading, [*before, what, act(2, "turnover", "away", 0, 200.0)])) == said
    assert r.follows(map(reading, before)) == r.OTHER


def test_a_game_is_asked_about_after_each_quarter_by_the_play_up_to_there(four, moments):
    rules, end = four.rules, four.read(four.end).season
    asked = [(q, n) for m in moments for q, n in zip(
        m["issued"]["told"]["play"], m["issued"]["told"]["next"], strict=True)]  # fmt: skip
    over = [end.fixture(q["game"]) for m in moments for q in m["issued"]["told"]["game"]]
    assert len(asked) == 3 * len(over) and len({q["id"] for q, _ in asked}) == len(asked)
    whole = sum(rules.sport.periods)
    for k, (q, n) in enumerate(asked):
        period, clock, home, away, side = q["stood"]
        length = rules.sport.periods[0]
        assert (period - 1) * length + length - clock >= whole * (k % 3 + 1) / 4
        assert side in ("home", "away") and q["game"] == n["game"] and q["stood"] == n["stood"]
        assert f"{side} two" in n["chances"][y.FORECAST] and n["chances"][y.FORECAST][r.OTHER] == 0
        assert sum(n["chances"]["even"].values()) == pytest.approx(1)
    came = {k: v for m in moments for k, v in m["after"]["next"].items()}
    assert came.keys() == {n["id"] for _, n in asked} and all(
        came[n["id"]] in n["chances"][y.FORECAST] for _, n in asked)  # fmt: skip
    # Nothing after the moment it is asked at has a part in it.
    f = over[2]
    actions = r._actions(four, f.id)
    for id, then in came.items():
        game, upto = id.split()[1], int(id.split()[2])
        rest = [a for a in r._actions(four, game) if a.sequence > upto]
        first = next(a for a in rest if a.kind in ("score", "attempt", "turnover", "period_end"))
        side = "the period" if first.kind == "period_end" else first.side
        assert then.startswith(side) or then == r.OTHER
        assert ("two" in then, "miss" in then) == (first.points == 2, first.kind == "attempt")
    mine = [q for q, _ in asked if q["game"] == f.id]
    for q in mine:
        upto = int(q["id"].rsplit(" ", 1)[1])
        cut = replace(four, actions=lambda id, upto=upto: SimpleNamespace(
            actions=tuple(a for a in actions if a.sequence <= upto)))  # fmt: skip
        told, _ = r.inside(cut, [f])
        assert q in json.loads(json.dumps(told["play"]))


def test_a_game_that_is_on_is_played_on_by_what_was_known_when_it_began(four, moments, tmp_path):
    end = four.read(four.end).season
    f = max((f for f in end.fixtures if f.result is not None), key=lambda f: f.starts)
    app = Application([four])
    known = Forecast(app, app.select({"cutoff": stamp(f.starts), "draws": 50, "seed": 42}))
    (then,) = (g for g in known.day(f.starts.astimezone(known.zone).date()) if g["id"] == f.id)
    told, _ = r.inside(four, [f])
    assert len(told["play"]) == 3
    for q in told["play"]:
        assert isclose(q["chances"]["before"]["home"], then["chance"]["home"], abs_tol=1e-12)
        assert q["chances"][y.FORECAST] != q["chances"]["alike"]
    # Where the source does not say whose ball it is, the plays do, and it is the same.
    path = tmp_path / "unsaid.sqlite"
    (source,) = four.open().sources
    with Ledger(path) as ledger:
        held = source.ledger.view(source.scope, mode=source.mode).changes(four.end)
        ledger.append([Fact.from_dict(unsaid(x.to_dict())) for x in held], provenance={})
    less = replace(four, open=lambda: Records(four.records.competition, [
        replace(four.open().sources[0], ledger=Ledger(path))]))  # fmt: skip
    other, _ = r.inside(less, [f])
    assert other["play"] == told["play"] and other["next"] == told["next"]


def test_a_game_is_not_asked_about_twice_at_one_play_nor_while_a_shot_is_in_the_air():
    rules = BASKETBALL_RULES
    length = rules.sport.periods[0]

    def at(*plays):
        acts = [act(0, "period_start", clock=length), *plays]
        told = Possessions(Attack(0.38, 0.12, 0.13), Attack(0.36, 0.12, 0.14)).along(rules, acts)
        return acts, list(told)

    # The quarter is over with the next one's start, when nobody has the ball yet.
    acts, told = at(act(1, "score", "home", 2, 300.0), act(2, "period_end", clock=0.0),
                    act(3, "period_start", period=2, clock=length),
                    act(4, "attempt", "away", 0, 650.0, 2), act(5, "play", "home", 0, 640.0, 2,
                    type="Defensive Rebound", possession="home"))  # fmt: skip
    assert r.stops(rules, told) == [5]
    # A side that missed the first of two free throws has the ball, and is asked about after both.
    acts, told = at(act(1, "period_end", clock=0.0), act(2, "period_start", period=2, clock=length),
                    act(3, "attempt", "home", 0, 600.0, 2, type="Free Throw - 1 of 2"),
                    act(4, "score", "home", 1, 600.0, 2, type="Free Throw - 2 of 2"))  # fmt: skip
    assert told[3][1].possession == "home" and r.stops(rules, told) == [4]
    # One play on file after a gap that has two quarters in it is asked about once.
    acts, told = at(act(1, "period_end", clock=0.0), act(2, "period_start", period=2, clock=length),
                    act(3, "period_end", period=2, clock=0.0),
                    act(4, "period_start", period=3, clock=length),
                    act(5, "score", "home", 2, 600.0, 3))  # fmt: skip
    assert r.stops(rules, told) == [5]


def test_a_game_without_plays_is_counted_and_not_made_up(four, table):
    f = next(f for f in four.read(four.end).season.fixtures if f.result is not None)
    none = replace(four, actions=lambda id: None)
    told, after = r.inside(none, [f])
    assert told == {"play": [], "next": []} and after["missing"] == 1
    lacks = replace(table, lacks={"actions": "not read here"})
    assert r.inside(lacks, [f]) == ({"play": [], "next": []}, {"why": "not read here"})
    assert BASKETBALL_RULES is four.rules


# What came.


def test_what_came_is_read_from_the_season_when_it_was_over(four, moments):
    end = r.end_of(four)
    season, met = end
    won = {t: 0 for t in season.competition.ids}
    for f in season.fixtures:
        if f.result is not None and f.stage == "regular":
            won[f.home if f.result.winner == 1 else f.away] += 1
    graded = {}
    for m in moments:
        for kind, rows in (*m["issued"]["told"].items(), ("put", m["after"]["put"])):
            for q in rows:
                graded.setdefault(kind, []).append((q, r.came(kind, q, end, m["after"])))
    for q, way in graded["record"]:
        assert way == won[q["team"]]
    assert sorted({way for _, way in graded["place"]}) == [1, 2, 3, 4]
    for q, way in graded["margin"]:
        f = season.fixture(q["game"])
        assert way == f.result.home - f.result.away
    for q, way in graded["wins"]:
        mine = [season.fixture(g) for g in q["games"]]
        count = sum((f.result.winner == 1) == (f.home == q["team"]) for f in mine)
        assert way == count
        (sweep,) = {
            w for s, w in graded["sweep"] if s["games"] == q["games"] and s["team"] == q["team"]
        }
        assert (sweep == YES) == (count == len(mine))
    for q, way in graded["both"]:
        f = season.fixture(q["game"])
        happened = came_about(season, q["team"], q["what"]) == YES
        assert (way == YES) == (happened and (f.result.winner == 1) == (f.home == q["team"]))
    for q, way in graded["play"]:
        assert (way == "home") == (season.fixture(q["game"]).result.winner == 1)
    for round, held in met.items():
        there = {
            t for t in season.competition.ids if came_about(season, t, f"reaches {round}") == YES
        }
        assert {t for x in held for t in x.split()} == there
    assert {w for _, way in graded["meets"] for w in way} == {x for v in met.values() for x in v}


def test_what_is_not_settled_yet_came_to_nothing(four, moments):
    when = [at for at, _ in y.moments(four)]
    k = next(k for k, at in enumerate(when) if k and {
        f.stage for f in four.read(at).season.fixtures if f.remaining} == {"playoffs"})  # fmt: skip
    end = r.end_of(replace(four, end=when[k]))
    rounds = list(end[1])
    assert [bool(end[1][x]) for x in rounds] == [True, False] and len(end[1][rounds[0]]) == 2
    (last,) = (
        q for m in moments[:1] for q in m["issued"]["told"]["meets"] if q["round"] == rounds[1]
    )
    assert r.came("meets", last, end, {}) == OPEN
    team = end[0].competition.ids[0]
    ahead = next(f for f in four.read(when[0]).season.fixtures if f.remaining)
    begun = r.end_of(replace(four, end=when[0]))
    for kind in ("margin", "total", "play", "wins", "sweep", "both", "given"):
        row = {"game": ahead.id, "team": ahead.home, "what": "champion"}
        row |= {"games": [ahead.id]} if kind in ("wins", "sweep") else {}
        assert r.came(kind, row, begun, {}) == OPEN, kind
    for kind in ("record", "place"):
        assert r.came(kind, {"team": team}, begun, {}) == OPEN
        assert r.came(kind, {"team": team}, end, {}) != OPEN  # The table is over by then.


def test_a_season_that_is_not_over_is_not_scored_by_what_is_settled(table, tmp_path):
    when = y.moments(table)
    held = [r.moment(table, *when[k], draws=50, seed=1, folder=tmp_path) for k in (-3, -2)]
    told = r.grade(held, table)
    for kind in ("season", "record", "place", "both", "given", "put"):
        k = told["kinds"][kind]
        assert k["scored"] == 0 and k[OPEN] > 0 and told["rest"][kind] == "it is not over", kind
        assert k.get("held") is None
    assert told["kinds"]["game"]["scored"] > 0 and told["kinds"]["total"]["scored"] > 0
    assert "failed" != told["audit"]["verdict"]


def test_it_is_scored_as_the_yardstick_scores_it(four, moments):
    told = r.grade(moments, four)
    same = y.grade([y.issue(four, at, to, draws=DRAWS) for at, to in y.moments(four)], four)
    for kind in ("game", "week"):
        for key in ("scored", "scores", "apart", "bins", "gain"):
            assert told["kinds"][kind][key] == same["kinds"][kind][key], (kind, key)
    assert told["kinds"]["round"]["scores"] == same["kinds"]["season"]["scores"]
    for kind, how in r.KINDS.items():
        k = told["kinds"][kind]
        if how.once:  # One season, so no error is given of what hangs on it.
            assert all(x["error"] is None and x["clear"] is None for x in k["apart"].values())
    assert (
        r.KINDS["given"].once
        and told["kinds"]["given"]["scored"] == told["kinds"]["both"]["scored"]
    )
    assert not any(told["checks"].values()) and told["refused"] == {}
    assert told["moments"] == len(moments) == 10 and told["plays"] == 0


def test_the_ranges_say_how_often_they_held_what_came(four, moments):
    told = r.grade(moments, four)["kinds"]
    end = r.end_of(four)
    for kind, how in r.KINDS.items():
        assert ("held" in told[kind]) == bool(how.counts)
    rows = [(q, r.came("margin", q, end, m["after"])) for m in moments
            for q in m["issued"]["told"]["margin"]]  # fmt: skip
    said, held = told["margin"]["held"][y.FORECAST]
    inside = 0
    for q, way in rows:
        low, high, _ = r.between(q["chances"][y.FORECAST])
        inside += low <= way <= high
    assert isclose(held, inside / len(rows)) and 0.8 <= said < 0.95
    assert told["total"]["held"] is None  # The chances here are of the margin alone.
    sure = [("a", {"x": [[1.0, 1.0]], "y": [[v, 0.1] for v in range(10)]}, w) for w in (1.0, 5.0)]
    assert r._held(sure, "xy") == {"x": [1.0, 0.5], "y": [pytest.approx(0.9, abs=0.101), 1.0]}


def test_a_game_that_may_not_be_played_is_not_asked_how_a_season_goes_with_it(four, monkeypatch):
    at, _ = y.moments(four)[2]
    app = Application([four])
    f = Forecast(app, app.select({"cutoff": stamp(at), "draws": DRAWS, "seed": 42}))
    g = next(g for g in f.season.fixtures if g.remaining)
    title, asked = (
        f.future.team(g.home).champion,
        [{"game": g.id, "chances": {"forecast": {"home": 1}}}],
    )
    assert r._ways(f.future, g.id, g.home, title) is not None and len(r._sampled(f, asked)) == 1
    # As a game of a series is that is played only if it is needed.
    monkeypatch.setattr(type(f.future), "plays_fixture",
                        lambda self, id: self.wins_fixture(id, g.home))  # fmt: skip
    seasons = f._seasons
    monkeypatch.setattr(f, "_seasons", lambda *a: {**seasons(*a), "plays": 0.5}, raising=False)
    assert r._ways(f.future, g.id, g.home, title) is None and r._sampled(f, asked) == []


def test_a_way_that_no_season_went_is_counted_and_not_scored(four, moments):
    held = json.loads(json.dumps(moments))
    end = four.read(four.end).season
    (one, *_) = [q for q in held[2]["issued"]["told"]["given"]]
    f = end.fixture(one["game"])
    way = "won" if (f.result.winner == 1) == (f.home == one["team"]) else "lost"
    one["ways"][way] = None
    was, now = (r.grade(x, four)["kinds"]["given"] for x in (moments, held))
    assert (now["absent"], now["scored"]) == (was["absent"] + 1, was["scored"] - 1)


def test_the_audit_is_of_what_was_said_and_can_fail(four, moments):
    end = r.end_of(four)
    case = r.case(moments, four, end)
    games = [x for x in case.rows if x.question.startswith("ends ")]
    assert len(games) == 2 * len({x.unit for x in games}) and len(case.spans) > 20
    assert all(x.used <= x.issued <= x.begins <= x.known for x in case.rows)
    assert {x.cluster for x in case.rows if x not in games} == {
        f"{end[0].competition.key} {end[0].competition.season}"}  # fmt: skip
    assert r.grade(moments, four)["audit"]["verdict"] == "insufficient"
    # Of a season that is not over, only what is.
    early = replace(four, end=y.moments(four)[3][0])
    part = r.case(moments[:5], early, r.end_of(early))
    over = {f.id for f in four.read(early.end).season.fixtures if f.result is not None}
    assert part.rows and {x.unit for x in part.rows} <= over
    assert 0 < len(part.spans) < len(r.case(moments[:5], four, end).spans)
    held = json.loads(json.dumps(moments))
    held[1]["issued"]["told"]["game"][0]["chances"][y.FORECAST]["home"] += 0.2
    told = r.grade(held, four)["audit"]
    assert told["verdict"] == "failed" and ("sums" in {x["check"] for x in told["findings"]})
    # Two things cannot both be likelier than one of them.
    both = json.loads(json.dumps(moments))
    for q in both[1]["issued"]["told"]["both"]:
        p = min(q["parts"]) + 0.1
        q["chances"][y.FORECAST] = {YES: p, "no": 1 - p}
    told = r.grade(both, four)["audit"]
    assert told["verdict"] == "failed"
    assert {x["kind"] for x in told["findings"] if x["check"] != "enough"} == {"dependencies"}
    late = json.loads(json.dumps(moments))
    late[1]["issued"]["used"] = stamp(instant(late[1]["issued"]["at"]) + timedelta(hours=1))
    assert "inputs" in {x["check"] for x in r.grade(late, four)["audit"]["findings"]}


# What holds whatever came.


def test_what_is_to_hold_is_found_where_it_does_not(four, moments, tmp_path, monkeypatch):
    at, to = y.moments(four)[4]
    assert all(m["checks"] == {"copy": "", "together": "", "day": ""} for m in moments)
    whole = r.pared
    ask = dict(draws=50, seed=1)
    monkeypatch.setattr(r, "pared", lambda p, at, path: whole(p, at - timedelta(days=3), path))
    (tmp_path / "a").mkdir()
    told = r.moment(four, at, to, **ask, folder=tmp_path / "a")["checks"]
    assert "the simulation is another" in told["copy"] and not told["together"]
    monkeypatch.setattr(r, "pared", whole)
    monkeypatch.setattr(Forecast, "together", lambda self: {"checks": [
        {"what": "each team's wins are the games it wins", "looked": "50 seasons",
         "status": "does not hold"}, {"what": "x", "looked": "y", "status": "holds"}]})  # fmt: skip
    day = Forecast.day
    monkeypatch.setattr(Forecast, "day", lambda self, d: [
        {**g, "chance": {**g["chance"], "home": 0.5}} for g in day(self, d)])  # fmt: skip
    (tmp_path / "b").mkdir()
    told = r.moment(four, at, to, **ask, folder=tmp_path / "b")["checks"]
    assert told["copy"] == "" and "another chance in their day's view" in told["day"]
    assert told["together"] == "each team's wins are the games it wins: 50 seasons"


# A run.


LEAGUE = ("invented", "basketball")


def test_a_run_goes_on_where_it_was_and_is_the_same_however_it_is_shared(tmp_path, moments):
    ask = dict(draws=DRAWS, seed=42, most=3)
    one = r.run([LEAGUE], tmp_path / "a", workers=3, **ask)
    two = r.run([LEAGUE], tmp_path / "b", workers=1, **ask)
    files = [sorted((tmp_path / x).rglob("*.json.gz")) for x in "ab"]
    assert len(files[0]) == 3 and [p.read_bytes() for p in files[0]] == [
        p.read_bytes() for p in files[1]]  # fmt: skip
    assert one["made"] == 3 and one["sound"] and one["seasons"][0]["since"] is None
    assert one["seasons"] == two["seasons"] and one["seasons"][0]["of"] == 3
    held = r.read(files[0][0])
    assert held["id"] == next(m["id"] for m in moments if m["issued"]["at"] == held["issued"]["at"])
    files[0][1].unlink()  # As if it had been stopped.
    when = files[0][0].stat().st_mtime_ns
    again = r.run([LEAGUE], tmp_path / "a", workers=1, **ask)
    assert again["made"] == 1 and again["seasons"] == one["seasons"]
    assert files[0][0].stat().st_mtime_ns == when
    assert r.run([LEAGUE], tmp_path / "a", workers=1, **ask)["made"] == 0
    words = r.words(again)
    assert "3 of 3 moments" in words and "holds at all 3 moments" in words
    assert "Everything that is to hold whatever came did." in words and r.NEVER in words


def test_other_code_is_compared_with_by_every_answer(tmp_path):
    ask = dict(draws=50, seed=7, workers=2, most=2)
    was = r.run([LEAGUE], tmp_path, **ask)
    (root,) = tmp_path.iterdir()
    old = root.rename(tmp_path / f"{'0' * 12}-50-7")
    told = json.loads((old / "report.json").read_text())
    told |= {"code": "0" * 64, "commit": None, "finished": "2026-01-01T00:00:00.000000Z"}
    (old / "report.json").write_text(json.dumps(told))
    (tmp_path / f"{'1' * 12}-50-8").mkdir()  # Of another seed, which says nothing of this one.
    (tmp_path / f"{'1' * 12}-50-8" / "report.json").write_text(json.dumps(
        {**told, "code": "1" * 64, "finished": "2026-06-01T00:00:00.000000Z"}))  # fmt: skip
    # An older run of the same, which the newer one is taken before.
    (tmp_path / f"{'f' * 12}-50-7").mkdir()
    (tmp_path / f"{'f' * 12}-50-7" / "report.json").write_text(json.dumps(
        {**told, "code": "f" * 64, "finished": "2025-06-01T00:00:00.000000Z"}))  # fmt: skip
    (season,) = r.run([LEAGUE], tmp_path, **ask)["seasons"]
    since = season["since"]
    assert since["code"] == "0" * 64 and all(
        x["moved"] == x["new"] == x["gone"] == 0 for x in since["kinds"].values())  # fmt: skip
    assert sum(x["same"] for x in since["kinds"].values()) > 50
    assert "and that is all of them" in "\n".join(r._moved(since))
    path = next(p for p in sorted(old.rglob("*.json.gz")))
    body = r.read(path)
    first = body["issued"]["told"]["game"][0]["chances"][y.FORECAST]
    first["home"], first["away"] = first["home"] - 0.25, first["away"] + 0.25
    body["issued"]["told"]["margin"].pop()
    # One of the ways a game may go is a part of an answer, and it counts where only that moved.
    one = next(w for q in body["issued"]["told"]["given"] for w in q["ways"].values() if w)
    one[y.FORECAST] = {k: p + (0.125 if k == "yes" else -0.125) for k, p in one[y.FORECAST].items()}
    r.write(path, body)
    (season,) = (body := r.run([LEAGUE], tmp_path, **ask))["seasons"]
    since = season["since"]
    game = since["kinds"]["game"]
    assert game["moved"] == 1 and isclose(game["most"], 0.25) and body["sound"]
    assert since["kinds"]["margin"]["new"] == 1
    given = since["kinds"]["given"]
    assert given["moved"] == 1 and isclose(given["most"], 0.125)
    # Both scores are over what both were asked, worked out from what each said.
    assert since["scores"]["game"]["rows"] == season["kinds"]["game"]["scored"]
    assert isclose(since["scores"]["game"]["is"], season["kinds"]["game"]["scores"][y.FORECAST])
    assert since["scores"]["game"]["was"] != since["scores"]["game"]["is"]
    assert since["scores"]["margin"]["rows"] == season["kinds"]["margin"]["scored"] - 1
    said = r.words(body)
    assert "game: 1 moved, by 0.2500 at most" in said and "in both the score was" in said
    assert was["seasons"][0]["since"] is None
    assert r._by({}, {}) == 0 and r._by([[1.0, 0.5], [2.0, 0.5]], [[1.0, 0.5], [3.0, 0.5]]) == 0.5


def runs(folder, one, two):
    """Two runs of one league over different moments, the first as if by other code."""
    ask = dict(draws=50, seed=7, workers=1)
    first = r.run([LEAGUE], folder, most=one, **ask)
    (root,) = folder.iterdir()
    old = root.rename(folder / f"{'0' * 12}-50-7")
    return first["seasons"][0], old, lambda: r.run([LEAGUE], folder, most=two, **ask)["seasons"][0]


def test_runs_of_different_moments_are_not_said_to_be_the_same(tmp_path):
    for name, one, two in (("more", 1, 2), ("fewer", 2, 1)):
        (folder := tmp_path / name).mkdir()
        was, _, again = runs(folder, one, two)
        now = again()
        since, word = now["since"], "new" if one < two else "gone"
        (at,) = set(now["asked"]) ^ set(was["asked"])
        other = "gone" if word == "new" else "new"
        assert since["moments"] == {"both": 1, word: [at], other: [], "failed": [],
                                    "had_failed": []}  # fmt: skip
        told = "\n".join(r._moved(since))
        assert "that is all of them" not in told and f"1 {word}: {at[:16]}" in told
        more, less = (now, was) if word == "new" else (was, now)
        for kind, x in since["kinds"].items():
            assert x["moved"] == x["other"] == x[other] == 0
            asked = [sum(s["kinds"][kind][w] for w in ("scored", "early", "open", "void", "refused",
                                                       "absent")) for s in (more, less)]  # fmt: skip
            assert x[word] == asked[0] - asked[1] and x["same"] == asked[1]
        # The scores are of what both have, though each run has a score of its own over more or less.
        for kind, s in since["scores"].items():
            assert s["rows"] == less["kinds"][kind]["scored"] and s["was"] == s["is"]
            assert isclose(s["is"], less["kinds"][kind]["scores"][y.FORECAST])
        assert since["scores"]["game"]["rows"] < more["kinds"]["game"]["scored"]


def test_a_moment_that_could_not_be_made_and_a_question_that_is_another_are_told(tmp_path):
    _, old, again = runs(tmp_path, 2, 2)
    paths = sorted(old.rglob("*.json.gz"))
    body = r.read(paths[1])
    body["issued"]["told"]["game"][0]["game"] = "another"
    body["issued"]["told"]["game"][0]["chances"][y.FORECAST]["home"] = 0.0
    body["issued"]["told"]["margin"][0]["over"] = (
        "the first half"  # What came is there all the same.
    )
    r.write(paths[1], body)
    paths[0].unlink()  # It had failed, and the report of then says that it was asked for.
    since = again()["since"]
    at = [f"{x.name[:13]}:{x.name[13:15]}" for x in paths]
    assert since["moments"]["both"] == 1 and since["moments"]["new"] == []
    assert [x[:16] for x in since["moments"]["had_failed"]] == at[:1]
    game = since["kinds"]["game"]
    assert (game["other"], game["moved"]) == (1, 0) and game["new"] > 0
    # What is asked otherwise is in neither score.
    assert since["scores"]["game"]["rows"] == game["same"]
    assert since["kinds"]["margin"]["other"] == 1
    assert since["scores"]["margin"]["rows"] == since["kinds"]["margin"]["same"]
    told = "\n".join(r._moved(since))
    assert "1 could not be made then" in told and "1 asked otherwise" in told
    # The other way round: what there is now was not made.
    whole = {k: v for k, v in since["moments"].items()}
    assert whole["failed"] == []
    root = next(p for p in tmp_path.iterdir() if p != old)
    (name,) = [p.name for p in root.iterdir() if p.is_dir()]
    place = places.league(tmp_path / "again.sqlite")
    held = [r.read(p) for p in sorted((root / name).glob("*.json.gz"))]
    when = [x["issued"]["at"] for x in held]
    less = r.since(tmp_path, root, name, held[1:], when, r.end_of(place))
    assert less["moments"]["failed"] == when[:1]
    assert "could not be made now" in "\n".join(r._moved(less))


def test_two_runs_that_lack_the_same_moment_are_not_called_the_same():
    none = dict.fromkeys(("same", "moved", "new", "gone", "other"), 0) | {"most": 0.0}
    told = {"commit": None, "code": "c" * 64, "kinds": {"game": none | {"same": 3}}, "scores": {},
            "moments": {"both": 1, "new": [], "gone": [], "failed": [], "had_failed": []}}  # fmt: skip
    assert "that is all of them" in "\n".join(r._moved(told))
    told["moments"] |= {"failed": ["2026-01-01T00:00"], "had_failed": ["2026-01-01T00:00"]}
    assert "that is all of them" not in "\n".join(r._moved(told))


def test_a_run_of_an_older_version_is_taken_for_what_it_has(tmp_path):
    """It does not say what it was asked of."""
    _, old, again = runs(tmp_path, 1, 2)
    told = json.loads((old / "report.json").read_text())
    (at,) = told["seasons"][0].pop("asked")
    told["failed"] = [{"title": told["seasons"][0]["title"], "at": "2026-01-01T00:00:00.000000Z",
                       "failed": "x"}]  # fmt: skip
    (old / "report.json").write_text(json.dumps(told))
    moments = again()["since"]["moments"]
    assert moments["both"] == 1 and len(moments["new"]) == 1 and at not in moments["new"]
    assert moments["gone"] == moments["had_failed"] == ["2026-01-01T00:00:00.000000Z"]


def test_what_goes_wrong_is_found_and_not_kept(tmp_path, monkeypatch):
    place = places.league(tmp_path / "four.sqlite")
    at, to = y.moments(place)[0]
    monkeypatch.setattr(y, "_own", lambda recipe: place)
    monkeypatch.setattr(r, "_OWN", {"code": "another"})
    told = r._moment(LEAGUE, at, to, 50, 1)
    assert told["failed"] == r.CHANGED and told["at"] == stamp(at)

    def breaks(*args, **how):
        raise RuntimeError("a fault")

    monkeypatch.setattr(r, "moment", breaks)
    told = r._moment(LEAGUE, at, to, 50, 1)
    assert "a fault" in told["failed"]
    body = {"code": "c" * 64, "commit": None, "changed": None, "draws": 50, "seed": 1,
            "seasons": [], "failed": [{"title": "A league", **told}]}  # fmt: skip
    body["sound"] = r.sound(body)
    assert not body["sound"] and "FAILED at" in r.words(body) and "NOT SOUND" in r.words(body)


def test_a_season_is_found_by_the_bytes_of_its_files(tmp_path):
    data, plays = tmp_path / "data", tmp_path / "plays"
    data.mkdir(), plays.mkdir()
    for name in ("schedule-2026.parquet", "schedule-2025.parquet", "schedule-2024.parquet"):
        (data / name).write_bytes(name.encode())
    (plays / "20260101.gz").write_bytes(b"a")
    recipe = ("nba", "2026", str(data), [str(plays)])
    was = r.inputs(recipe)
    (plays / "20261101.gz").write_bytes(b"b")  # A night of the season after.
    (data / "schedule-2024.parquet").write_bytes(b"c")  # Too long ago to have a part in it.
    assert r.inputs(recipe) == was
    (plays / "20260101.gz").write_bytes(b"d")
    now = r.inputs(recipe)
    (data / "schedule-2025.parquet").write_bytes(b"e")
    assert len({was, now, r.inputs(recipe), r.inputs(LEAGUE), r.inputs(("soccer", str(data))),
                r.inputs(("tennis", str(data)))}) == 6  # fmt: skip


# The command.


def test_the_command(tmp_path, capsys, monkeypatch):
    ask = ["replays", "--sport", "basketball", "--into", str(tmp_path / "a"), "--most", "2",
           "--draws", "50", "--workers", "2"]  # fmt: skip
    assert command.main(ask) == 0
    assert "An invented league of four: 2 of 2 moments" in capsys.readouterr().out
    assert command.main([*ask, "--every", "0"]) == 0
    assert "nothing has changed, and all of it is there" in capsys.readouterr().out
    more = [*ask[:4], str(tmp_path / "b"), *ask[5:], "--every", "0"]
    assert command.main(more) == 0 and "2 of 2 moments" in capsys.readouterr().out
    monkeypatch.setattr(r, "sound", lambda body: False)
    assert command.main(ask) == 1
    for wrong in (ask[:1] + ask[3:], [*ask, "--most", "0"], [*ask, "--every", "-1"]):
        assert command.main(wrong) == 2
    ran, slept = [], []

    def once(what, check):
        ran.append(what)
        if len(ran) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(command.subprocess, "run", once)
    monkeypatch.setattr(command.time, "sleep", slept.append)
    assert command.main([*ask, "--every", "2.5"]) == 0
    # Each is a process of its own, told to look once, so it is the code as it then is.
    assert len(ran) == 3 and ran[0][3:] == [*ask, "--every", "2.5", "--every", "0"]
    assert len(slept) == 2 and all(140 < s <= 150 for s in slept)


def test_the_chance_of_both_is_of_the_same_seasons_as_each_by_itself(monkeypatch):
    """A table that cannot be put in order leaves a season out of what is asked of it. The chance
    of a win and of something else too is then counted of the seasons that are left, as the
    chance of that thing is, and is never above it."""
    from types import SimpleNamespace

    from statseye.engine.season import replays as module

    every = frozenset(range(8))

    class Event:
        def __init__(self, yes, known=every):
            self.yes, self.known = frozenset(yes) & frozenset(known), frozenset(known)

        def __and__(self, other):
            return Event(self.yes & other.yes, self.known & other.known)

        def __or__(self, other):
            return Event(self.yes | other.yes, self.known & other.known)

        def __invert__(self):
            return Event(self.known - self.yes, self.known)

    class Seasons:
        def __init__(self, kept=every):
            self.kept, self.season = kept, None

        def estimate(self, e):
            of = e.known & self.kept
            return SimpleNamespace(probability=len(e.yes & of) / len(of))

        def given(self, e):
            return Seasons(self.kept & e.yes)

        def plays_fixture(self, game):
            return Event(every)

        def wins_fixture(self, game, team):
            return Event({0, 1, 2, 3} if team == "a" else {4, 5})

    monkeypatch.setattr(module, "listed", lambda season, game: SimpleNamespace(home="a", away="b"))
    # It holds in one season that was won, and one other that was won has no order to its table.
    thing = Event({0}, every - {3})
    found, whole, both, sure = module._ways(Seasons(), "game", "a", thing)
    assert (whole, both, sure) == (1 / 7, 1 / 7, 3 / 7)
    won, given = found["won"]
    assert (won, given) == (4 / 8, 1 / 3) and won * given > whole  # As it was told before.
    assert max(0.0, sure + whole - 1) <= both <= min(sure, whole)
    # Where the season that is left out was not won, a win of every season is below both.
    always = Event(every - {7}, every - {7})
    found, whole, both, sure = module._ways(Seasons(), "game", "a", always)
    assert (whole, both, sure) == (1.0, 4 / 7, 4 / 7) and found["won"][0] < both
    assert max(0.0, sure + whole - 1) <= both <= min(sure, whole)
