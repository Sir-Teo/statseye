"""What has to be true for somebody's chance to be right: every figure of the engine's is Ask's, every
view is held against weighing the seasons by hand, and every error against drawing them again."""

import json
import re
from math import log, sqrt
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from test_engine_season_current import night
from test_engine_season_edition import _script
from test_engine_season_insight import UNEVEN, semis, toy
from test_engine_season_insight import small as league_of
from test_engine_season_predictions import (
    AFTER,
    SOCCER,
    STUBS,
    TABLE,
    TENNIS,
    A,
    B,
    C,
    D,
    app,
    figures,
    pick,
    watched,
)

from statseye.engine.future import Unsupported
from statseye.engine.query import Event
from statseye.engine.season import Bracket, Seed, Tie, knockout
from statseye.engine.season import beliefs as module
from statseye.engine.season.__main__ import main
from statseye.engine.season.ask import World, ask, event
from statseye.engine.season.beliefs import (
    DESPITE,
    FAR,
    LEAST,
    ONCE,
    SOON,
    SURE,
    YOURS,
    _as_is,
    _both,
    _Cells,
    _despite,
    _least,
    _needed,
    _not,
    _reach,
    _run,
    _soon,
    _View,
    believe,
    chance,
)
from statseye.engine.season.dashboard import SEEN
from statseye.engine.season.fates import _fates, _value, never
from statseye.engine.season.insight import _asks
from statseye.engine.season.predictions import _Asker
from statseye.engine.season.providers import Matrix
from statseye.engine.season.server import respond

__all__ = ["app", "night", "watched"]  # Used by name, as fixtures.

TITLE = f"champion({C})"


@pytest.fixture(scope="module")
def every():
    """A small season, every way it can go."""
    return league_of(rules=toy(bracket=semis())).simulate(
        provider=Matrix(UNEVEN, neutral="average"), exact=True)  # fmt: skip


def cells_of(app, s, thing, reason):
    future = app.world(s).future
    world = World(future=future)
    return _Cells(future, event(world, thing)[1], event(world, reason)[1])


def asked(app, s, text, **more):
    """What Ask has of it, as a count of the seasons. One game by itself is told there by the
    chance it is played with, and its count beside that. A view weighs seasons, so it has the count."""
    row = app.answer("ask", s, question=text, **more)["data"]["answers"][-1]["rows"][0]
    return row | (row.get("sampled") or {})


def view(d, key):
    return next(v for v in d["views"] if v["key"] == key)


# A chance, as it is said.


@pytest.mark.parametrize(("text", "low", "high"), [
    ("50%", 0.5, 0.5), ("0.5", 0.5, 0.5), (0.35, 0.35, 0.35), (" 12.5 % ", 0.125, 0.125),
    ("about 40 percent", 0.4, 0.4), (".2", 0.2, 0.2), ("40-60%", 0.4, 0.6), ("40% to 60%", 0.4, 0.6),
    ("between 40% and 60%", 0.4, 0.6), ("0.4–0.6", 0.4, 0.6), ("at least 50%", 0.5, 1.0),
    ("more than 0.5", 0.5, 1.0), ("> 70%", 0.7, 1.0), ("under 20%", 0.0, 0.2), ("≤5%", 0.0, 0.05),
    ("More likely than not", 0.5, 1.0), ("a coin flip", 0.5, 0.5), ("50/50", 0.5, 0.5), ("0", 0, 0),
    ("100%", 1.0, 1.0),
])  # fmt: skip
def test_a_chance_is_read_as_it_is_said(text, low, high):
    assert chance(text) == pytest.approx((low, high))


@pytest.mark.parametrize(("text", "why"), [
    ("50", "Say 50%"), ("120%", "no chance"), ("60-40%", "ends below"), ("likely", "not read"),
    ("", "not read"), ("-5%", "not read"), ("50% or so", "not read"), ("1.5", "Say 1.5%"),
])  # fmt: skip
def test_a_chance_that_could_be_two_things_is_refused(text, why):
    with pytest.raises(ValueError, match=why):
        chance(text)


# The engine's figures.


@pytest.mark.parametrize(("case", "thing", "said", "because"), [
    (TABLE, TITLE, "45%", f"beats({C}, next)"), (TABLE, f"reaches({A}, final)", "20%", None),
    (SOCCER, f"finishes({B}, champion)", "50%", f"beats({B}, next)"),
    (SOCCER, f"finishes({B}, champion)", "5%", None), (TENNIS, "champion(player-09)", "2%", None),
])  # fmt: skip
def test_every_figure_of_the_engines_is_the_one_ask_gives(app, case, thing, said, because):
    s = pick(app, case, draws=4000)
    d = app.answer("believe", s, thing=thing, chance=said, because=because)["data"]
    rows = d["rungs"]["rows"] + ([d["reason"]] if because else [])
    given = {id(r["with_it"]): r["event"] for r in rows}
    given |= {id(r["without_it"]): r["opposite"] for r in rows}
    checked = 0
    for x in figures(d):
        text = f"chance of {x['event']}" if "event" in x else f"average of {x['of']}"
        text += f" given {given[id(x)]}" if "was" in x else ""
        row = asked(app, s, text)
        of_ask = x.get("asked", x)  # What is set beside a view is of the view's seasons.
        assert (of_ask["value"], of_ask["error"]) == (row["value"], row["error"]), text
        assert of_ask["seasons"] == row["support"]["answered"], text
        if of_ask["seasons"] == x["seasons"]:
            assert (x["value"], x["error"]) == (row["value"], row["error"]), text
        checked += 1
    assert checked > 12
    assert d["now"]["simulation"] == app.world(s).future.id


def test_a_published_prediction_is_worked_back_from_in_its_own_seasons(watched, monkeypatch):
    app, name = watched
    monkeypatch.setattr(module, "SEEN", 20)  # These were published with few seasons.
    s = app.select()
    d = app.answer("believe", s, thing=TITLE, chance="60%", at=name)["data"]
    assert d["now"]["name"] == name
    assert d["thing"]["value"] == asked(app, s, f"chance of {TITLE}", at=name)["value"]
    for r in d["rungs"]["rows"]:
        row = asked(app, s, f"chance of {TITLE} given {r['event']}", at=name)
        assert r["with_it"]["value"] == row["value"]


def test_what_is_put_in_is_in_all_of_it(app):
    s = pick(app, TABLE)
    put = pick(app, TABLE, scenario={"force": {"game-10-1": {"winner": A}}})
    plain, d = (believe(app, x, f"first({A})", "60%") for x in (s, put))
    assert d["now"]["put_in"] and d["thing"]["value"] != plain["thing"]["value"]
    for said, x in ((plain, s), (d, put)):
        assert said["thing"]["value"] == asked(app, x, f"chance of first({A})")["value"]


# How far a reason goes.


def _told(value, error):
    return {"value": value, "error": error}


def test_how_likely_a_reason_must_be_has_every_chance_the_seasons_do_not_speak_against():
    a, b, t = _told(0.6, 0.02), _told(0.3, 0.01), 0.5
    n = _needed(t, a, b)
    assert n["value"] == pytest.approx(2 / 3)
    for q in (n["low"], n["high"]):
        off = q * 0.6 + (1 - q) * 0.3 - t
        assert abs(off) == pytest.approx(1.96 * sqrt((q * 0.02) ** 2 + ((1 - q) * 0.01) ** 2))
    assert n["low"] < n["value"] < n["high"]
    assert n["high"] - n["value"] > n["value"] - n["low"]  # The nearer to its limit, the wider.
    exact = _needed(t, _told(0.6, 0), _told(0.3, 0))
    assert exact["low"] == pytest.approx(exact["high"]) == pytest.approx(exact["value"])
    assert _needed(0.61, a, b) is None and _needed(0.29, a, b) is None
    assert _needed(0.599, a, b)["high"] == 1.0


@pytest.mark.parametrize(
    ("t", "reach"), [(0.40, "can"), (0.59, "close"), (0.61, "close"), (0.75, "cannot")]
)
def test_whether_a_reason_could_do_it_is_said_only_where_it_is_clear(monkeypatch, app, t, reach):
    s = pick(app, TABLE)
    asker = _Asker(app.world(s).future)
    reason = f"beats({C}, next)"
    real = asker.__class__.__call__

    def said(self, what, of, given=None):
        row = real(self, what, of, given)
        if given:
            row |= _told(0.6, 0.02) if given == reason else _told(0.3, 0.01)
        return row

    monkeypatch.setattr(asker.__class__, "__call__", said)
    got = _reach(asker, TITLE, reason, t, True)
    assert got["reach"] == reach and got["towards"]
    assert got["most"] == {"value": 0.6, "error": 0.02, "certain": True}
    assert (got["needs"] is None) == (t > 0.6)
    # Below what the seasons have, the most it can do is to be sure not to happen.
    down = _reach(asker, TITLE, reason, 0.2, False)
    assert down["most"] == {"value": 0.3, "error": 0.01, "certain": False}
    assert down["reach"] == "cannot" and not down["towards"]


def test_a_reason_that_does_nothing_clear_is_not_worked_back_from(app):
    s = pick(app, SOCCER)
    other = "beats(norrow, next)"  # Neither for the title nor against one who is.
    d = believe(app, s, f"finishes({B}, champion)", "45%", because=other)
    r = d["reason"]
    assert abs(r["apart"]) <= 3 * r["apart_error"]
    assert (r["reach"], r["needs"]) == ("nothing", None)
    assert d["built_on"]["event"] != r["event"]  # A run is looked for instead.


def test_a_certain_reason_that_falls_short_leaves_the_rest_to_explain(app):
    s = pick(app, SOCCER, draws=4000)
    thing, reason = f"finishes({B}, champion)", f"beats({B}, next)"
    d = believe(app, s, thing, "45%", because=reason)
    r = d["reason"]
    with_it = asked(app, s, f"chance of {thing} given {reason}")["value"]
    assert r["reach"] == "cannot" and r["most"]["value"] == with_it < 0.45
    assert r["needs"] is None and r["sure"] is None
    sure = believe(app, s, thing, "45%", because=reason, sure="80%")["reason"]
    without = asked(app, s, f"chance of {thing} given not {reason}")["value"]
    assert sure["implied"]["value"] == pytest.approx(0.8 * with_it + 0.2 * without)
    assert sure["left"] == pytest.approx(0.45 - sure["implied"]["value"]) and sure["left_clear"]
    a, b = r["with_it"]["error"], r["without_it"]["error"]
    assert sure["implied"]["error"] == pytest.approx(sqrt((0.8 * a) ** 2 + (0.2 * b) ** 2))
    # As sure of it as the seasons are, one is where they are.
    p = asked(app, s, f"chance of {reason}")["value"]
    same = believe(app, s, thing, "45%", because=reason, sure=str(p))["reason"]
    assert same["implied"]["value"] == pytest.approx(d["thing"]["value"])


@pytest.mark.parametrize(("case", "thing", "t"), [
    (SOCCER, f"finishes({B}, champion)", 0.5), (SOCCER, f"finishes({B}, champion)", 0.02),
        (SOCCER, f"finishes({B}, champion)", 0.08),
    (TABLE, f"first({A})", 0.7),
])  # fmt: skip
def test_of_each_length_the_run_that_asks_least_is_the_one_told(app, case, thing, t):
    s = pick(app, case)
    future = app.world(s).future
    asker, team = _Asker(future), B if case == SOCCER else A
    now = asker("chance", thing)["value"]
    up, left = t > now, len(future.team(team).games_left())
    made = event(asker.world, thing)[1]
    for n in {min(3, left), min(5, left), left}:
        time = "left" if n == left else f"next({n})"
        asks, most = {}, None
        for k in range(1, n + 1) if up else range(n - 1, -1, -1):
            run = f"wins({team}, {time}) {'>=' if up else '<='} {k}"
            seasons = asker("chance", run)
            if min(seasons["with"], future.draws - seasons["with"]) < SEEN:
                continue
            a, b = asker("chance", thing, run), asker("chance", thing, _not(run))
            p, q = seasons["value"], (t - b["value"]) / (a["value"] - b["value"])
            most = run
            if 0 < q < 1 and (a["value"] > b["value"]) == up:
                asks[run] = q * log(q / p) + (1 - q) * log((1 - q) / (1 - p))
        want = min(asks, key=asks.get) if asks else most
        assert _run(asker, team, n, left, made, t, up) == want


def test_the_reasons_come_the_nearest_first_and_none_is_the_thing_itself(app):
    s = pick(app, SOCCER)
    d = believe(app, s, f"finishes({B}, champion)", "50%")
    times = [r["last"] for r in d["rungs"]["rows"]]
    assert times == sorted(times) and [len(r["games"]) for r in d["rungs"]["rows"]] == [1, 3, 5, 8]
    own = f"wins({B}, next(3)) >= 2"
    d = believe(app, s, own, "90%")
    assert own not in [r["event"] for r in d["rungs"]["rows"]]
    t = believe(app, pick(app, TENNIS, draws=4000), "reaches(player-09, semifinals)", "5%")
    rounds = [r["event"] for r in t["rungs"]["rows"]]
    assert rounds == ["reaches(player-09, quarterfinals)"]
    assert t["rungs"]["rows"][0]["without_it"]["value"] == 0


def test_what_is_built_on_is_the_nearest_that_clearly_could_without_being_certain(app):
    def row(reach, q, towards=True):
        return {"reach": reach, "needs": q and {"value": q}, "towards": towards}

    close, sure, can, later = row("close", 0.5), row("can", 0.95), row("can", 0.7), row("can", 0.6)
    assert module._built_on([row("cannot", None), close, sure, can, later]) is can
    assert module._built_on([sure, close]) is close
    assert module._built_on([sure, row("nothing", None)]) is None
    off = row("can", 0.05, towards=False)  # As sure as 95% that it does not happen.
    assert module._built_on([off]) is None and SURE == 0.9
    d = believe(app, pick(app, SOCCER, draws=4000), f"finishes({B}, champion)", "45%")
    want = module._built_on(d["rungs"]["rows"])
    assert d["built_on"]["event"] == want["event"]


# Views.


def test_a_table_counted_by_hand_comes_to_what_is_told():
    """Of 4,000 seasons 500 have the reason, 300 of them with the thing, and 900 of the rest have it:
    60% with it and 25.7% without. For 45% the reason has to be 0.5625 likely, and where it stays at
    12.5% the rest has to come to 0.375 of 0.875."""
    n, ties = np.array([300, 200, 900, 2600]), 1000
    tied = np.arange(5000) >= 4000  # In a thousand more a tie leaves the thing open. None counts.
    reason = np.repeat([True, True, False, False, True], [*n, ties])
    thing = np.repeat([True, False, True, False, True], [*n, ties])
    future = SimpleNamespace(exact=False, _share=np.full(5000, 1 / 5000), columns=None,
                             _unknown=lambda needs: tied if "place" in needs else ~tied & False)  # fmt: skip
    cells = _Cells(future, SimpleNamespace(needs=("place",), holds=lambda _: thing),
                   SimpleNamespace(needs=(), holds=lambda _: reason))  # fmt: skip
    assert (cells.count(cells.reason), cells.count(~cells.reason)) == (500, 3500)
    assert cells.p * 4000 == pytest.approx(n)
    soon, despite = _View(cells, _soon(0.45)), _View(cells, _despite(0.45, True))
    assert soon.q == pytest.approx([0.3375, 0.225, 0.1125, 0.325])
    assert soon.effective == pytest.approx(1454.545, abs=0.001)
    assert despite.q == pytest.approx([0.075, 0.05, 0.375, 0.5])
    assert despite.figure(thing, ~reason)["value"] == pytest.approx(0.375 / 0.875)
    least = _View(cells, _least(0.45))  # 1,200 have the thing: each of them counts 1.5 times.
    assert least.q == pytest.approx([0.1125, 0.2 * 0.55 / 2.8, 0.3375, 2.6 * 0.55 / 2.8])


@pytest.mark.parametrize(
    ("thing", "t"), [(f"finishes({B}, champion)", 0.45), (f"finishes({B}, champion)", 0.1)]
)
def test_each_view_has_the_chance_that_was_said_and_changes_only_what_it_says(app, thing, t):
    s = pick(app, SOCCER, draws=4000)
    d = believe(app, s, thing, str(t))
    (on,) = [r for r in d["rungs"]["rows"] if r["event"] == d["built_on"]["event"]]
    for v in d["views"]:
        assert v["why"] is None
        q, a, b = (v[k]["value"] for k in ("reason", "with_it", "without_it"))
        assert q * a + (1 - q) * b == pytest.approx(t)
    soon, despite = view(d, SOON), view(d, DESPITE)
    assert soon["with_it"]["value"] == pytest.approx(on["with_it"]["value"])
    assert soon["without_it"]["value"] == pytest.approx(on["without_it"]["value"])
    assert soon["reason"]["value"] == pytest.approx(on["needs"]["value"])
    assert despite["reason"]["value"] == pytest.approx(on["now"]["value"])
    kept = "with_it" if on["towards"] else "without_it"
    assert despite[kept]["value"] == pytest.approx(on[kept]["value"])


def test_a_view_is_the_seasons_weighed_by_kind_as_ask_tells_each_kind(app):
    """What a view says of anything is what Ask says of it in each of the four kinds of season,
    each counted as often as the view has it."""
    s = pick(app, SOCCER, draws=4000)
    thing, reason = f"finishes({B}, champion)", f"wins({B}, next(5)) >= 4"
    cells = cells_of(app, s, thing, reason)
    future, world = cells.future, World(future=cells.future)
    kinds = [f"({reason}) and {thing}", f"({reason}) and not {thing}",
             f"not ({reason}) and {thing}", f"not ({reason}) and not {thing}"]  # fmt: skip
    assert [ask(world, f"chance of {k}").value for k in kinds] == pytest.approx(cells.p)
    for to in (_least(0.45), _soon(0.45), _despite(0.45, True), _both(0.6, 0.45)):
        v = _View(cells, to)
        for other in (
            f"beats({B}, next)",
            "finishes(tallgrass, champion)",
            f"wins({A}, left) >= 4",
        ):
            each = [ask(world, f"chance of {other} given {k}").value for k in kinds]
            x = event(world, other)[1].holds(future.columns)
            assert v.mean(x)[0] == pytest.approx(float(np.dot(v.q, each)))
            assert v.mean(x)[0] == pytest.approx(float(v.weight @ x))


def test_nothing_said_of_why_and_what_is_said_stay_as_near_to_the_seasons_as_can_be():
    p, rng = np.array([0.15, 0.1, 0.225, 0.525]), np.random.default_rng(3)
    apart = lambda q: float((q * np.log(q / p)).sum())  # noqa: E731
    t, w = 0.5, 0.6
    least, both = np.array(_least(t)(p)), np.array(_both(w, t)(p))
    assert least[[0, 2]].sum() == pytest.approx(t) and both[[0, 2]].sum() == pytest.approx(t)
    assert both[:2].sum() == pytest.approx(w)
    tied = lambda q: q[0] * q[3] / (q[1] * q[2])  # noqa: E731
    assert tied(both) == pytest.approx(tied(p))
    for x, y in rng.random((500, 2)):
        assert apart(least) <= apart(np.array([t * x, (1 - t) * y, t * (1 - x), (1 - t) * (1 - y)]))
        low, high = max(0, w + t - 1), min(w, t)
        z = low + (high - low) * x
        assert apart(both) <= apart(np.array([z, w - z, t - z, 1 - w - t + z])) + 1e-12
    sure = _both(1.0, t)(p)
    assert sure == pytest.approx([t, 1 - t, 0, 0])


def test_a_reason_the_thing_never_comes_without_cannot_be_the_less_likely_of_the_two(app):
    s = pick(app, TENNIS, draws=4000)
    thing, step = "champion(player-09)", "reaches(player-09, final)"
    d = believe(app, s, thing, "30%", because=step, sure="20%")
    assert "cannot be the likelier" in view(d, YOURS)["why"]
    d = believe(app, s, thing, "30%", because=step, sure="60%")
    v = view(d, YOURS)
    assert v["why"] is None and v["with_it"]["value"] == pytest.approx(0.5)
    assert v["without_it"]["value"] == pytest.approx(0)
    assert [v[k]["error"] for k in ("reason", "with_it", "without_it")] == pytest.approx([0] * 3)
    other = believe(app, s, step, "30%", because=thing, sure="40%")
    assert (
        "it cannot happen without the thing, so it cannot be the likelier"
        in view(other, YOURS)["why"]
    )


def test_one_who_says_how_sure_they_are_is_held_to_just_that(app):
    s = pick(app, SOCCER, draws=4000)
    thing, reason = f"finishes({B}, champion)", f"beats({B}, next)"
    d = believe(app, s, thing, "45%", because=reason, sure="90%")
    assert [v["key"] for v in d["views"]] == [LEAST, YOURS] and d["rungs"] is None
    v = view(d, YOURS)
    assert v["reason"] == {"value": pytest.approx(0.9), "error": pytest.approx(0, abs=1e-9)}
    assert d["pair"] == [YOURS, "engine"]
    (row,) = [r for r in d["tests"]["rows"] if r["event"] == reason]
    assert row["gap"] == pytest.approx(0.9 - row["value"])
    certain = believe(app, s, thing, "45%", because=reason, sure="100%")
    v = view(certain, YOURS)
    assert v["with_it"]["value"] == pytest.approx(0.45) and v["without_it"] is None
    (row,) = [r for r in certain["tests"]["rows"] if r["event"] == reason]
    assert row["then"]["no"][YOURS] is None and row["tells"]["no"] == pytest.approx(0)


def test_every_error_is_what_drawing_the_seasons_again_would_give(app):
    """Of the chance needed, of what else is said and of how far two views are apart: all rest on
    the same seasons, and the weights themselves do."""
    s = pick(app, SOCCER, draws=4000)
    thing, reason = f"finishes({B}, champion)", f"wins({B}, next(5)) >= 4"
    cells = cells_of(app, s, thing, reason)
    world = World(future=cells.future)
    x = event(world, f"beats({B}, next)")[1].holds(cells.future.columns).astype(float)
    makes = {"least": _least(0.45), "soon": _soon(0.45), "despite": _despite(0.45, True),
             "both": _both(0.7, 0.45)}  # fmt: skip
    views = {k: _View(cells, to) for k, to in makes.items()}
    told = {k: v.figure(x)["error"] for k, v in views.items()}
    told["need"] = views["soon"].figure(cells.reason)["error"]
    told["after"] = views["despite"].figure(cells.thing, ~cells.reason)["error"]
    pulls = views["soon"].mean(x)[1] - views["despite"].mean(x)[1]
    told["gap"] = views["soon"].error(pulls)
    rng, n, again = np.random.default_rng(5), len(x), {k: [] for k in told}
    for _ in range(600):
        rows = rng.integers(0, n, n)
        at, y = cells.at[rows], x[rows]
        p = np.bincount(at, minlength=4) / n
        m = np.bincount(at, y, 4) / n / p
        q = {k: np.array(to(p)) for k, to in makes.items()}
        for k in makes:
            again[k].append(q[k] @ m)
        again["need"].append(q["soon"][:2].sum())
        again["after"].append(q["despite"][2] / q["despite"][2:].sum())
        again["gap"].append((q["soon"] - q["despite"]) @ m)
    for k, error in told.items():
        assert error == pytest.approx(np.std(again[k]), rel=0.12), k
    assert told["gap"] < told["soon"] + told["despite"]


def test_one_figure_added_up_in_two_ways_is_one_figure(app):
    """Of every season, and of those that settle it where all do. Else 37.95% is once 37.9 and
    once 38.0 on one page."""
    s = pick(app, SOCCER, draws=4000)
    cells = cells_of(app, s, f"finishes({B}, champion)", f"beats({B}, next)")
    every, parts = np.ones(len(cells.share), bool), (cells.thing, cells.reason, cells.at == 3)
    views = [_View(cells, to) for to in (_as_is, _least(0.45), _both(0.7, 0.45), _least(1 / 3))]
    for view_ in views:
        for x in parts:
            assert view_.mean(x)[0] == view_.mean(x, every)[0]


def test_the_seasons_as_they_are_is_a_view_too(app):
    cells = cells_of(app, pick(app, SOCCER), f"finishes({B}, champion)", f"beats({B}, next)")
    asis = _View(cells, _as_is)
    told = ask(World(future=cells.future), f"chance of beats({B}, next)").rows[0]
    assert told["how"] == "direct" and told["error"] == 0  # The chance the game is played with.
    told = told["sampled"]  # And what the seasons count out, which is what a view is made of.
    got = asis.figure(cells.reason)
    assert (got["value"], got["error"]) == pytest.approx((told["value"], told["error"]))
    assert asis.effective == pytest.approx(cells.future.draws)


def test_every_way_a_season_can_go_leaves_no_error(every, app, monkeypatch):
    side = SimpleNamespace(future=every, said={}, app=app, selection=SimpleNamespace(id="every"))
    monkeypatch.setattr(module, "_side", lambda *_: side)
    team = every.competition.ids[0]
    now = every.probability(every.team(team).champion)
    d = believe(app, None, f"champion({team})", str(round(now + 0.1, 3)))
    assert d["thing"]["error"] == 0 and d["views"]
    assert [v["key"] for v in d["views"] if v["why"]] == [DESPITE]  # It is won in the final.
    for v in d["views"]:
        if not v["why"]:
            assert v["effective"] is None and v["reason"]["error"] == 0
            assert v["comes_to"] == {"value": pytest.approx(round(now + 0.1, 3)), "error": 0}
    for r in d["rungs"]["rows"]:
        assert r["reach"] in ("can", "cannot")
        if r["needs"]:
            assert r["needs"]["low"] == pytest.approx(r["needs"]["high"])
    assert all(r["gap_error"] == 0 for r in d["tests"]["rows"])


# Every view comes to the chance that was said.


def told_views(d):
    return {v["key"]: v for v in d["views"] if not v["why"]}


CASES = [
    (TABLE, TITLE), (TABLE, f"reaches({C}, final)"), (TABLE, f"not champion({C})"),
    (TABLE, f"first({A})"), (SOCCER, f"finishes({B}, champion)"), (AFTER, f"champion({A})"),
    (TENNIS, "reaches(player-09, semifinals)"), (TENNIS, "champion(seed-1)"),
]  # fmt: skip
REASONS = {
    TABLE: (None, f"reaches({C}, final)", f"beats({C}, next)", f"champion({D})", f"not first({A})"),
    AFTER: (None, f"reaches({A}, final)", f"champion({D})"),
    SOCCER: (None, f"beats({B}, next)", f"not beats({B}, next)", "finishes(tallgrass, champion)"),
    TENNIS: (None, "reaches(player-09, quarterfinals)", "champion(seed-2)"),
}


@pytest.mark.parametrize(("case", "thing"), CASES)
def test_every_view_told_comes_to_the_chance_that_was_said(app, monkeypatch, case, thing):
    """Added up from the weights its seasons were given, and from the figures that are shown. Nothing
    that is told has a figure that is none."""
    made, real = [], module._weighed

    def kept(asker, cells, key, t, on, sure):
        view, row = real(asker, cells, key, t, on, sure)
        made.append((view, row, key, t, on, sure))
        return view, row

    monkeypatch.setattr(module, "_weighed", kept)
    s, seen = pick(app, case, draws=4000, seed=24), 0
    for because in REASONS[case]:
        for said in ("3%", "18%", "45%", "72%", "20% to 36%", "at least 60%"):
            for sure in (None, "5%", "55%", "96%") if because else (None,):
                made.clear()
                try:
                    d = believe(app, s, thing, said, because=because, sure=sure)
                except Unsupported:  # Too few seasons with it, or without.
                    continue
                json.dumps(d, allow_nan=False)
                for view_, row, key, t, on, sure_ in made:
                    if view_ is None:
                        assert row["why"] and row["no"], (because, said, sure)
                        continue
                    seen += 1
                    w, cells = view_.weight, view_.cells
                    assert t == d["taken"] and w.min() >= 0 and w.sum() == pytest.approx(1)
                    assert w[cells.thing].sum() == pytest.approx(t, abs=1e-9)
                    assert row["comes_to"]["value"] == pytest.approx(t, abs=1e-9)
                    if not on:
                        continue
                    q = w[cells.reason].sum()
                    if key in (DESPITE, ONCE):
                        assert q == pytest.approx(cells.p[:2].sum(), abs=1e-9)
                    if sure_ is not None and key == YOURS:
                        assert q == pytest.approx(sure_, abs=1e-9)
                    parts = [(row["reason"]["value"], row["with_it"]),
                             (1 - row["reason"]["value"], row["without_it"])]  # fmt: skip
                    assert sum(x * f["value"] for x, f in parts if f) == pytest.approx(t, abs=1e-9)
                for r in (d["tests"] or {}).get("rows", []):
                    for k, x in r[
                        "views"
                    ].items():  # What it says after either way comes to it too.
                        ways = [
                            (x["value"], r["then"]["yes"][k]),
                            (1 - x["value"], r["then"]["no"][k]),
                        ]
                        if r["asked"]["seasons"] == d["seasons"]["seasons"]:
                            now = sum(p * f["value"] for p, f in ways if f)
                            assert now == pytest.approx(d["taken"], abs=1e-9)
    assert seen > 20


def test_what_cannot_come_without_a_reason_is_not_explained_by_doing_without_it(app):
    """A title is won in the final. Nobody's chance of it can be higher in the seasons in which they
    are not in the final, and that is said, with what may be higher instead."""
    s = pick(app, TABLE, draws=4000)
    d = believe(app, s, TITLE, "30%")
    assert d["built_on"]["event"] == f"reaches({C}, final)"
    assert [v["key"] for v in d["views"]] == [LEAST, SOON, DESPITE, ONCE]
    despite, once = view(d, DESPITE), view(d, ONCE)
    assert (despite["no"], despite["why"]) == ("rules", "by the rules the thing cannot happen without "
                                               "it, so none of the difference can come from there")  # fmt: skip
    assert "reason" not in despite and once["why"] is None
    now = d["seasons"]
    assert once["reason"]["value"] == pytest.approx(now["reason"]["value"])
    assert once["without_it"]["value"] == now["without_it"]["value"] == 0
    assert once["with_it"]["value"] == pytest.approx(0.30 / now["reason"]["value"])
    assert once["with_it"]["value"] > now["with_it"]["value"] + 0.05
    assert view(d, SOON)["with_it"]["value"] == pytest.approx(now["with_it"]["value"])
    # What is compared is what is told, in every part of the answer.
    assert d["pair"] == [SOON, ONCE]
    for r in d["tests"]["rows"] + d["also"]["own"] + d["also"]["others"]:
        assert set(r["views"]) == {LEAST, SOON, ONCE}
    (row,) = [r for r in d["tests"]["rows"] if r["event"] == d["built_on"]["event"]]
    for k in (LEAST, SOON, ONCE):
        assert row["views"][k]["value"] == pytest.approx(view(d, k)["reason"]["value"])
        assert row["then"]["yes"][k]["value"] == pytest.approx(view(d, k)["with_it"]["value"])


def test_a_view_that_does_not_come_to_what_was_said_is_not_told(app, monkeypatch):
    """Whatever made it: here one that is out by a point."""
    s, real = pick(app, SOCCER, draws=4000), module._soon
    monkeypatch.setattr(module, "_soon", lambda t: real(t - 0.01))
    d = believe(app, s, f"finishes({B}, champion)", "44.9%")
    row = view(d, SOON)
    assert row["why"] == "its seasons do not come to the chance that was said"
    assert row["no"] == "room" and "with_it" not in row
    assert d["pair"] == [DESPITE, "engine"]
    assert all(SOON not in r["views"] for r in d["tests"]["rows"])


def test_the_other_explanation_is_told_only_where_the_first_cannot_be(app):
    d = believe(app, pick(app, SOCCER, draws=4000), f"finishes({B}, champion)", "45%")
    assert [v["key"] for v in d["views"]] == [LEAST, SOON, DESPITE]
    assert module._pair({LEAST: 1, SOON: 1, DESPITE: 1}) == [SOON, DESPITE]
    assert module._pair({LEAST: 1, SOON: 1, ONCE: 1}) == [SOON, ONCE]
    assert module._pair({LEAST: 1, SOON: 1}) == [SOON, "engine"]
    assert module._pair({LEAST: 1, YOURS: 1}) == [YOURS, "engine"]
    assert module._pair({LEAST: 1}) == [LEAST, "engine"]


def test_how_often_it_follows_has_a_limit_too(app):
    """A team in two finals in five cannot win the title more often than that by winning it better."""
    s = pick(app, TABLE, draws=4000)
    asker = _Asker(app.world(s).future)
    cells = cells_of(app, s, TITLE, f"reaches({C}, final)")
    most = float(cells.p[:2].sum())
    on = {"event": f"reaches({C}, final)", "towards": True}
    view_, row = module._weighed(asker, cells, ONCE, most + 0.1, on, None)
    assert view_ is None and row["no"] == "room"
    assert f"would come to at most {100 * most:.1f}% that way" in row["why"]
    view_, row = module._weighed(asker, cells, ONCE, most - 0.01, on, None)
    assert row["with_it"]["value"] == pytest.approx((most - 0.01) / most)
    against = {"event": f"not reaches({C}, final)", "towards": False}
    cells = cells_of(app, s, TITLE, f"not reaches({C}, final)")
    view_, row = module._weighed(asker, cells, DESPITE, 0.3, against, None)
    assert view_ is None and "the two cannot both happen" in row["why"]
    view_, row = module._weighed(asker, cells, ONCE, 0.3, against, None)
    assert row["why"] is None and row["without_it"]["value"] == pytest.approx(0.3 / most)
    reason = f"beats({C}, next)"  # And it happens as often as it does when the game is not won.
    cells = cells_of(app, s, TITLE, reason)
    least = float(cells.p[2])
    on = {"event": reason, "towards": True}
    _, row = module._weighed(asker, cells, ONCE, least / 2, on, None)
    assert row["no"] == "room" and f"at least {100 * least:.1f}% that way" in row["why"]
    most = float(1 - cells.p[1])  # Won in every season without it, and as before with it.
    _, row = module._weighed(asker, cells, DESPITE, (1 + most) / 2, on, None)
    assert row["no"] == "room" and f"at most {100 * most:.1f}% that way" in row["why"]
    _, row = module._weighed(asker, cells, DESPITE, float(cells.p[0]) / 2, on, None)
    assert f"at least {100 * cells.p[0]:.1f}% that way" in row["why"]


# Two chances that go together, or do not.


PATTERNS = [k for k in range(15)]
"""Which of the four kinds there are no seasons of, as bits: every pattern but all four."""
GRID = (0.0, 0.1, 0.3, 0.45, 0.55, 0.7, 0.9, 1.0)


@pytest.mark.parametrize("empty", PATTERNS)
def test_two_chances_are_taken_just_where_some_weighing_has_both(empty):
    """Held against looking for one: how likely both are can only be 0, all of either, or what is
    over 100%, or lie between two of these."""
    none = [k for k in range(4) if empty >> k & 1]
    p = np.array([0.1, 0.2, 0.3, 0.4]) * [k not in none for k in range(4)]
    p = p / p.sum()
    cells = SimpleNamespace(p=p, at=np.arange(4), share=p, future=SimpleNamespace(exact=False),
                            thing=np.array([True, False, True, False]),
                            reason=np.array([True, True, False, False]))  # fmt: skip
    for s in GRID:
        for t in GRID:
            ends = [0.0, s, t, s + t - 1]
            tries = ends + [(a + b) / 2 for a in ends for b in ends]
            table = lambda x: np.array([x, s - x, t - x, 1 - s - t + x])  # noqa: E731,B023
            fits = [x for x in tries if table(x).min() > -1e-12
                    and all(abs(table(x)[k]) < 1e-12 for k in none)]  # fmt: skip
            try:
                v = _View(cells, _both(s, t))
            except module._Unfit as why:
                assert not fits and why.empty and set(why.empty) <= set(none), (none, s, t)
                continue
            assert fits, (none, s, t)
            assert v.comes_to(t, s) and np.isfinite(v.turn).all() and np.isfinite(v.effective)
            assert all(v.q[k] == 0 for k in none)
            assert v.weight @ cells.thing == pytest.approx(t)
            assert v.weight @ cells.reason == pytest.approx(s)
            if not none and 0 < s < 1 and 0 < t < 1:
                odds = lambda q: q[0] * q[3] / (q[1] * q[2])  # noqa: E731
                assert odds(v.q) == pytest.approx(odds(p))


def test_either_chance_may_be_said_the_other_way_round():
    rng = np.random.default_rng(8)
    for _ in range(200):
        p = rng.dirichlet(np.ones(4) * 0.4) * (rng.random(4) > 0.25)
        if not p.sum():
            continue
        p, (s, t) = p / p.sum(), rng.random(2)

        def told(p, s, t):
            try:
                return np.array(_both(s, t)(p.astype(complex))).real
            except module._Unfit as why:
                return why.empty

        here = told(p, s, t)
        for turn, s_, t_ in (([1, 0, 3, 2], s, 1 - t), ([2, 3, 0, 1], 1 - s, t),
                             ([3, 2, 1, 0], 1 - s, 1 - t)):  # fmt: skip
            other = told(p[turn], s_, t_)
            if isinstance(here, tuple):
                assert {turn[k] for k in here} == set(other)
            else:
                assert other == pytest.approx(here[turn], abs=1e-9)


def test_two_numbers_next_to_each_other_do_not_lose_their_difference():
    p = np.array([1e-7, 0.5, 0.4999998, 1e-7])  # Tied to each other as loosely as can be.
    for s, t in ((0.9, 0.9), (0.99, 0.6), (0.2, 0.3)):
        q = np.array(_both(s, t)(p))
        assert q.min() > 0 and q[0] * q[3] / (q[1] * q[2]) == pytest.approx(
            p[0] * p[3] / (p[1] * p[2]), rel=1e-6)  # fmt: skip


@pytest.mark.parametrize(("thing", "t", "reason", "sure", "why"), [
    (TITLE, "45%", f"champion({B})", "70%", "the two cannot both happen, so the two chances cannot "
     "come to more than 100% together, and these come to 115%"),
    (f"not champion({C})", "52%", f"reaches({C}, final)", "22%", "one of the two has to happen, so the "
     "two chances cannot come to less than 100% together, and these come to 74%"),
    (TITLE, "45%", f"reaches({C}, final)", "30%", "so the thing cannot be the likelier of the two"),
    (f"reaches({C}, final)", "40%", TITLE, "60%", "so it cannot be the likelier of the two"),
])  # fmt: skip
def test_two_chances_that_cannot_both_be_are_refused_and_neither_is_changed(
    app, thing, t, reason, sure, why
):
    d = believe(app, pick(app, TABLE, draws=4000), thing, t, because=reason, sure=sure)
    v = view(d, YOURS)
    assert v["no"] == "rules" and v["why"].startswith("by the rules ") and why in v["why"]
    assert "does not show" not in v["why"] and "effective" not in v
    assert (d["taken"], d["reason"]["sure"]) == (pytest.approx(chance(t)[0]), chance(sure)[0])
    assert d["pair"] == [LEAST, "engine"]
    for r in d["tests"]["rows"] + d["also"]["own"] + d["also"]["others"]:
        assert set(r["views"]) == {LEAST}


def test_two_teams_may_share_every_title_between_them(app):
    s = pick(app, TABLE, draws=4000)
    d = believe(app, s, TITLE, "45%", because=f"champion({B})", sure="55%")
    v = view(d, YOURS)
    assert (
        v["why"] is None
        and v["with_it"]["value"] == 0
        and v["without_it"]["value"] == pytest.approx(1)
    )
    for r in d["also"]["others"]:  # And nobody else has any.
        if r["team"] != B:
            assert r["views"][YOURS]["value"] == pytest.approx(0, abs=1e-12)
    assert "one of the two" not in json.dumps(d["views"])


def test_the_same_said_the_other_way_round_is_no_reason(app):
    for sure in (None, "60%", "70%"):
        d = believe(
            app, pick(app, TABLE, draws=4000), TITLE, "30%", because=f"not {TITLE}", sure=sure
        )
        assert "the same said the other way round" in d["reason"]["why"]
        assert YOURS not in [v["key"] for v in d["views"]]


def test_what_only_these_seasons_lack_is_not_said_to_be_against_the_rules(app, monkeypatch):
    monkeypatch.setattr(module, "never", lambda *_: False)
    s = pick(app, TABLE, draws=4000, seed=25)
    d = believe(app, s, TITLE, "30%")
    v = view(d, DESPITE)
    assert v["no"] == "seasons" and v["why"] == (
        "in none of these seasons does the thing happen without it, so none of the difference can come "
        "from there. That no season here has it does not show that it cannot be")  # fmt: skip
    v = view(believe(app, s, TITLE, "45%", because=f"champion({B})", sure="70%"), YOURS)
    assert v["no"] == "seasons" and v["why"].startswith("in none of these seasons do both happen")


# What the rules alone rule out.


@pytest.mark.parametrize("case", [TABLE, AFTER, SOCCER, TENNIS])
def test_every_season_played_goes_one_of_the_ways_there_are(app, case):
    """Were a way missing, something could be called ruled out that is not."""
    future = app.world(pick(app, case)).future
    rules, bracket = future.competition, future.plan.bracket
    groups = {} if rules.ranking is None else {
        t: (g, len(ts)) for g, ts in rules.groups(rules.ranking.level).items() for t in ts}  # fmt: skip
    whats = [f"in:{r}" for r in bracket.rounds] + ["champion"] if bracket else []
    whats += ["seed", *(f"place:{x}" for x in rules.places)] if groups else []
    for team in rules.ids:
        keys = [("team", team, w) for w in whats]
        closed = ~future._unknown(keys) & (future._share > 0)
        rows = np.stack([np.asarray(future.columns[k])[closed] for k in keys], 1)
        ways = {tuple(_value(rules, bracket, f, w) for w in whats)
                for f in _fates(bracket, *groups.get(team, (None, 0)), team)}  # fmt: skip
        assert {tuple(int(x) for x in r) for r in np.unique(rows, axis=0)} <= ways, team


def test_what_the_rules_rule_out_is_never_played_and_what_is_played_never_is(app):
    soccer = app.world(pick(app, SOCCER)).future
    table, tennis = (app.world(pick(app, c)).future for c in (TABLE, TENNIS))
    out = [(table, f"champion({A}) and champion({B})"), (table, f"champion({A}) and not reaches({A}, final)"),
           (table, f"first({A}) and not seed({A}) <= 2"), (table, f"champion({A}) and seed({A}) > 4"),
           (table, f"seed({A}) = 1 and seed({B}) = 1"), (tennis, "champion(seed-1) and champion(seed-2)"),
           (tennis, "reaches(player-09, final) and not reaches(player-09, semifinals)"),
           # They meet in the first round, so only one of them goes on.
           (tennis, "reaches(player-20, round_of_16) and reaches(player-21, round_of_16)"),
           (soccer, f"finishes({A}, champion) and finishes({B}, champion)"),
           (soccer, f"finishes({A}, champion) and finishes({A}, relegated)")]  # fmt: skip
    may = [(table, f"reaches({A}, final) and reaches({B}, final)"), (table, f"champion({A}) and seed({A}) = 4"),
           (table, f"champion({A}) and not first({A})"), (tennis, "reaches(seed-1, final) and champion(seed-2)"),
           (soccer, f"finishes({A}, relegated) and finishes({B}, relegated)"),
           # These rest on more than the table and the bracket, or on three teams.
           (table, f"champion({A}) and wins({A}, left) >= 99"),
           (table, f"reaches({A}, final) and reaches({B}, final) and reaches({C}, final)")]  # fmt: skip
    for expected, rows in ((True, out), (False, may)):
        for future, text in rows:
            e = event(World(future=future), text)[1]
            assert never(future, e) is expected, text
            if expected:
                held = e.holds(future.columns) & ~future._unknown(e.needs)
                assert not held[future._share > 0].any(), text


def test_nobody_loses_a_tie_that_has_no_other_side():
    """Three in a draw of four: the first has a bye, and is in the final whatever happens. Two who
    meet do not both lose, so of two in the final one wins it."""
    draw = knockout(["a", None, "b", "c"])
    rules = SimpleNamespace(ranking=None, places={})
    future = SimpleNamespace(competition=rules, plan=SimpleNamespace(bracket=draw))
    has = lambda t, k, n=1: Event(k, {("team", t, k)}, lambda c: c["team", t, k] == n)  # noqa: E731
    final, won = ({t: has(t, k) for t in "abc"} for k in ("in:final", "champion"))
    assert never(future, ~final["a"]) and not never(future, ~final["b"])
    assert never(future, ~final["b"] & ~final["c"]) and never(future, final["b"] & final["c"])
    assert never(future, final["a"] & final["b"] & ~won["a"] & ~won["b"])
    assert not never(future, final["a"] & final["b"] & ~won["a"])
    # What is not of the bracket is not known of, and that is no proof that it cannot be.
    assert not never(future, has("a", "wins", -1))


# Several chances, and a reason that comes to one of them.


@pytest.mark.parametrize(("said", "within", "end"), [
    ("{low} to {high}", True, None), ("{low} to {mid}", False, "{mid}"),
    ("at least {high}", False, "{high}"), ("under {low}", False, "{low}"),
    ("at least {low}", True, None), ("{high} to {top}", False, "{high}"), ("{high}", False, "{high}"),
])  # fmt: skip
def test_a_reason_is_held_against_every_chance_that_was_said(app, said, within, end):
    s, reason = pick(app, TABLE, draws=4000), f"reaches({C}, final)"
    implied = believe(app, s, TITLE, "90%", because=reason, sure="85%")["reason"]["implied"]
    q = implied["value"]
    ends = {"low": q - 0.12, "mid": q - 0.07, "high": q + 0.08, "top": q + 0.2}
    words = {k: f"{v:.6f}" for k, v in ends.items()}
    d = believe(app, s, TITLE, said.format(**words), because=reason, sure="85%")
    r = d["reason"]
    assert r["implied"] == implied and r["within"] is within
    if within:
        assert (r["left"], r["left_clear"]) == (0, False)
        assert d["taken"] == pytest.approx(q)  # What was said of the reason comes to this one.
        v = view(d, YOURS)
        assert v["with_it"]["value"] == pytest.approx(
            r["with_it"]["value"]
        )  # So nothing else differs.
        assert v["without_it"]["value"] == pytest.approx(r["without_it"]["value"], abs=1e-9)
    else:
        bound = float(end.format(**words))
        assert r["left"] == pytest.approx(bound - q) and r["left_clear"]
        assert d["taken"] == pytest.approx(bound)
    assert d["low"] <= d["taken"] <= d["high"]


def test_without_how_sure_one_is_the_nearest_to_the_seasons_is_worked_with(app):
    s = pick(app, TABLE, draws=4000)
    d = believe(app, s, TITLE, "25% to 60%", because=f"reaches({C}, final)")
    assert d["taken"] == d["nearest"] == pytest.approx(0.25)
    assert all(d["reason"][k] is None for k in ("implied", "within", "left", "left_clear"))
    d = believe(app, s, TITLE, "25% to 60%", because=f"reaches({C}, final)", sure="100%")
    assert d["nearest"] == pytest.approx(0.25) and d["taken"] > 0.3
    with_it = d["reason"]["with_it"]["value"]
    assert d["reason"]["needs"]["value"] * with_it == pytest.approx(0.25)  # To be at the nearest.


# One row is of the same seasons throughout.


def test_whatever_stands_side_by_side_can_be_taken_from_each_other(app):
    """Ties leave some seasons open, so that the engine's own figure of something is of more of them
    than the views are. What is shown beside them is of theirs, and Ask's is kept apart."""
    s = pick(app, TABLE, draws=4000)
    for more in ({"because": f"beats({C}, next)", "sure": "65%"}, {}, {"because": f"first({A})"}):
        d = believe(app, s, TITLE, "30%", **more)
        future = app.world(s).future
        reason = d["built_on"]["event"]
        cells = cells_of(app, s, TITLE, reason)
        assert d["seasons"]["open"] > 0
        assert d["seasons"]["seasons"] + d["seasons"]["open"] == future.draws
        apart = 0
        for r in d["tests"]["rows"] + d["also"]["own"] + d["also"]["others"]:
            of = r.get("event") or r["of"]
            world = World(future=future)
            if "event" in r:
                e = event(world, of)[1]
                x = e.holds(future.columns)
            else:
                held = future.team(C)
                e = held.wins if of == f"wins({C})" else held.wins_left() if "left" in of else (
                    held.wins_next(int(of.split("next(")[1].split(")")[0])))  # fmt: skip
                x = e.values(future.columns)
            known = ~future._unknown(e.needs) & (cells.share > 0)
            assert r["seasons"] == known.sum()
            assert r["value"] == pytest.approx(x[known].mean())
            assert r["error"] == pytest.approx(x[known].std() / sqrt(known.sum()), rel=1e-3)
            if "event" in r:
                assert r["with"] == x[known].sum()
            assert r["asked"]["seasons"] >= r["seasons"]
            apart += r["asked"]["seasons"] != r["seasons"]
            for v in r["views"].values():
                if "by" in v:
                    assert v["value"] - r["value"] == pytest.approx(v["by"], abs=1e-12)
        assert apart
        for r in d["tests"]["rows"]:
            sides = {"engine": r["value"]} | {k: v["value"] for k, v in r["views"].items()}
            one, two = (sides[k] for k in d["pair"])
            assert one - two == pytest.approx(r["gap"], abs=1e-12)
            assert r["tells"]["yes"] == pytest.approx(one / (one + two))
        now = d["seasons"]
        for k, inside in (("with_it", cells.reason), ("without_it", ~cells.reason)):
            held = inside & (cells.share > 0)
            assert now[k]["value"] == pytest.approx(cells.thing[held].mean())
        assert now["chance"]["value"] == pytest.approx(cells.thing[cells.share > 0].mean())


def test_a_result_that_both_leave_out_speaks_for_neither(app):
    s = pick(app, TABLE, draws=4000)
    asker = _Asker(app.world(s).future)
    cells = cells_of(app, s, TITLE, f"champion({B})")
    one, two = _View(cells, _both(0.0, 0.45)), _View(cells, _both(0.0, 0.3))
    asis = _View(cells, _as_is)
    t = module._tests(asker, asis, {"one": one, "two": two}, ["one", "two"], [f"champion({B})"])
    (row,) = t["rows"]
    assert row["tells"]["yes"] is None and row["tells"]["no"] == 0.5
    assert row["then"]["yes"]["one"] is None and (row["gap"], row["clear"]) == (0, False)


def test_which_runs_were_looked_at_is_said(app):
    s = pick(app, SOCCER, draws=4000)
    d = believe(app, s, f"finishes({B}, champion)", "45%")
    assert d["looked"] == {"runs": [1, 3, 5], "left": 8}
    assert [len(r["games"]) for r in d["rungs"]["rows"]] == [1, 3, 5, 8]
    # One of a length that was not looked at may do, and may be sooner: none is called the soonest.
    r = believe(app, s, f"finishes({B}, champion)", "45%", because=f"wins({B}, next(4)) >= 4")[
        "reason"
    ]
    assert r["needs"] and len(r["games"]) == 4


# Where one would find out, and what else is said.


def test_a_result_to_come_says_how_far_apart_two_views_are_and_what_it_speaks_for(app):
    s = pick(app, SOCCER, draws=4000)
    thing = f"finishes({B}, champion)"
    d = believe(app, s, thing, "45%")
    assert d["pair"] == [SOON, DESPITE]
    rows = d["tests"]["rows"]
    assert [r["last"] for r in rows] == sorted(r["last"] for r in rows)
    assert d["built_on"]["event"] in [r["event"] for r in rows]
    for r in rows:
        one, two = (r["views"][k]["value"] for k in d["pair"])
        assert r["gap"] == pytest.approx(one - two)
        assert r["clear"] == (abs(r["gap"]) > 3 * r["gap_error"])
        assert r["tells"]["yes"] == pytest.approx(one / (one + two))
        assert r["tells"]["no"] == pytest.approx((1 - one) / (2 - one - two))
        for k in (LEAST, SOON, DESPITE):  # What each would say after it comes to what it says now.
            q = r["views"][k]["value"]
            yes, no = (r["then"][w][k]["value"] for w in ("yes", "no"))
            assert q * yes + (1 - q) * no == pytest.approx(0.45)
        after = asked(app, s, f"chance of {thing} given {r['event']}")
        assert r["then"]["yes"]["engine"]["value"] == pytest.approx(after["value"])
        assert r["then"]["yes"]["engine"]["error"] == pytest.approx(after["error"], rel=1e-6)
    cells = cells_of(app, s, thing, d["built_on"]["event"])  # Both rest on the same seasons.
    soon, despite = _View(cells, _soon(0.45)), _View(cells, _despite(0.45, True))
    for r in rows:
        inside = event(World(future=cells.future), r["event"])[1].holds(cells.future.columns)
        apart = soon.mean(inside)[1] - despite.mean(inside)[1]
        assert r["gap_error"] == pytest.approx(soon.error(apart))
    first = next(r for r in rows if abs(r["gap"]) >= FAR and r["clear"])
    assert d["tests"]["first"] == first["event"] != rows[0]["event"]
    assert abs(rows[0]["gap"]) < FAR


def test_the_results_to_come_are_the_same_for_everybody_and_in_order_of_time(app):
    """More wins than it has in most seasons, of its next games: picked by that alone."""
    s = pick(app, SOCCER, draws=4000)
    d = believe(app, s, f"finishes({B}, champion)", "45%", because=f"wins({B}, left) >= 6")
    rows = d["tests"]["rows"]
    assert [r["event"].split(") >=")[0] for r in rows] == [
        f"beats({B}, next)", f"wins({B}, next(3)", f"wins({B}, next(5)", f"wins({B}, left"]  # fmt: skip
    assert [r["last"] for r in rows] == sorted(r["last"] for r in rows)
    for r in rows[1:3]:
        run, k = r["event"].split(" >= ")
        assert r["value"] <= 0.5 < asked(app, s, f"chance of {run} >= {int(k) - 1}")["value"]
    other = believe(app, s, f"finishes({B}, champion)", "10%", because=f"wins({B}, left) <= 3")
    assert [r["event"] for r in other["tests"]["rows"]][:3] == [r["event"] for r in rows][:3]


def test_no_two_results_are_of_the_very_same_games(app):
    s, reason = pick(app, SOCCER, draws=4000), f"wins({B}, next(3)) >= 1"
    d = believe(app, s, f"finishes({B}, champion)", "30%", because=reason, sure="99%")
    rows = d["tests"]["rows"]
    assert reason in [r["event"] for r in rows]  # And not the usual one of those three games too.
    assert len({tuple(r["games"]) for r in rows}) == len(rows) >= 3


def test_where_no_result_tells_them_apart_that_is_said(app):
    s = pick(app, SOCCER, draws=4000)
    # Nothing is said of why, so every result to come is a little likelier or less.
    d = believe(app, s, f"finishes({B}, champion)", "30%", because=f"beats({B}, next)", sure="61%")
    assert d["tests"]["first"] is None
    d = believe(app, s, f"beats({B}, next)", "80%")
    assert d["pair"] == [LEAST, "engine"] and d["team"] is None
    assert "not of one team" in d["rungs"]["why"] and d["tests"]["why"]


def test_what_is_taken_from_one_team_goes_to_another(app):
    s = pick(app, SOCCER, draws=4000)
    thing, t = f"finishes({B}, champion)", 0.45
    d = believe(app, s, thing, str(t))
    cells = cells_of(app, s, thing, d["built_on"]["event"])
    for key, to in ((LEAST, _least(t)), (SOON, _soon(t)), (DESPITE, _despite(t, True))):
        v = _View(cells, to)
        title = {x: v.mean(a["champion"].holds(cells.future.columns))[0]
                 for x, a in _asks(cells.future).items()}  # fmt: skip
        assert sum(title.values()) == pytest.approx(1) and title[B] == pytest.approx(t)
        for r in d["also"]["others"]:
            assert r["views"][key]["value"] == pytest.approx(title[r["team"]])
            assert r["views"][key]["by"] == pytest.approx(title[r["team"]] - r["value"])
    most = [max(abs(x["by"]) for x in r["views"].values()) for r in d["also"]["others"]]
    assert most == sorted(most, reverse=True) and d["also"]["looked"] == 19
    asis, makes = (
        _View(cells, _as_is),
        {LEAST: _least(t), SOON: _soon(t), DESPITE: _despite(t, True)},
    )
    moves = []
    for x, a in _asks(cells.future).items():
        won = a["champion"].holds(cells.future.columns)
        by = {k: _View(cells, to).mean(won)[0] - asis.mean(won)[0] for k, to in makes.items()}
        moves += [max(map(abs, by.values()))] if x != B else []
    assert most == pytest.approx(sorted(moves, reverse=True)[:4]) and most[-1] > 0.03
    assert thing not in [r.get("event") for r in d["also"]["own"]]
    left, whole = (next(r for r in d["also"]["own"] if r.get("of") == f"wins({B}{x})")
                   for x in (", left", ""))  # fmt: skip
    for k in (LEAST, SOON, DESPITE):
        assert left["views"][k]["by"] == pytest.approx(whole["views"][k]["by"])
    assert left["views"][SOON]["by"] > left["views"][DESPITE]["by"] > 0
    wins = cells.future.team(B).wins_left().values(cells.future.columns)
    for k, to in makes.items():  # Of the same seasons with and without, so less than of either.
        pulls = _View(cells, to).mean(wins)[1] - asis.mean(wins)[1]
        assert left["views"][k]["by_error"] == pytest.approx(asis.error(pulls))


def test_a_chance_that_is_certain_either_way_is_no_news_of_a_view(app):
    s = pick(app, SOCCER)
    d = believe(app, s, f"finishes({B}, champion)", "45%")
    assert asked(app, s, f"chance of finishes({B}, relegated)")["value"] == 0
    assert not [r for r in d["also"]["own"] if "relegated" in r.get("event", "")]


# What is believed, and what is not worked back from.


def test_one_who_says_what_the_seasons_have_has_nothing_to_explain(app):
    s = pick(app, SOCCER, draws=4000)
    thing = f"finishes({B}, champion)"
    now = asked(app, s, f"chance of {thing}")
    near = now["value"] + 2 * now["error"]
    for said in (str(now["value"]), str(near), "at least 5%", "10% to 40%"):
        d = believe(app, s, thing, said)
        assert d["agrees"] and d["views"] == [] and d["rungs"] is None and d["tests"] is None
    assert not believe(app, s, thing, str(now["value"] + 4 * now["error"]))["agrees"]
    # One who is surer of a reason still thinks otherwise.
    d = believe(app, s, thing, str(now["value"]), because=f"beats({B}, next)", sure="90%")
    assert d["agrees"] and view(d, YOURS)["with_it"]["value"] < d["reason"]["with_it"]["value"]


def test_of_several_chances_the_nearest_is_worked_back_from(app):
    s, thing = pick(app, SOCCER), f"finishes({B}, champion)"
    for said, t, up in (("at least 45%", 0.45, True), ("45% to 70%", 0.45, True),
                        ("under 10%", 0.1, False)):  # fmt: skip
        d = believe(app, s, thing, said)
        assert (d["taken"], d["up"]) == (pytest.approx(t), up)
        one = believe(app, s, thing, str(t))
        assert d["views"] == one["views"] and d["rungs"] == one["rungs"]
        assert {"least", "soon"} <= {v["key"] for v in d["views"]}


def test_for_a_lower_chance_the_runs_are_bad_ones(app):
    d = believe(app, pick(app, SOCCER, draws=4000), f"finishes({B}, champion)", "5%")
    runs = [r["event"] for r in d["rungs"]["rows"]]
    assert runs[0] == f"not beats({B}, next)" and all("<=" in r for r in runs[1:])
    assert all(r["with_it"]["value"] < r["without_it"]["value"] for r in d["rungs"]["rows"])


@pytest.mark.parametrize(("case", "more", "why"), [
    (TABLE, {"thing": TITLE, "chance": "100%"}, "nothing to weigh"),
    (TABLE, {"thing": TITLE, "chance": "0"}, "nothing to weigh"),
    (TABLE, {"thing": TITLE, "chance": "50%", "sure": "80%"}, "what it is that you are sure of"),
    (TABLE, {"thing": TITLE, "chance": "50%", "because": " ", "sure": "80%"}, "are sure of"),
    (TABLE, {"thing": TITLE, "chance": "50%", "because": f"beats({C}, next)", "sure": "70-80%"},
     "one chance"),
    (TABLE, {"thing": " ", "chance": "50%"}, "say what the chance is of"),
    (TABLE, {"thing": f"wins({C})", "chance": "50%"}, "wins"),
    (SOCCER, {"thing": f"finishes({B}, relegated)", "chance": "20%"}, "none of these seasons has it"),
    (SOCCER, {"thing": f"not finishes({B}, relegated)", "chance": "20%"}, "every one of these"),
    (SOCCER, {"thing": f"wins({B}, left) = 8", "chance": "20%"}, "too few to say what they are like"),
])  # fmt: skip
def test_what_cannot_be_worked_back_from_is_refused_and_says_why(app, case, more, why):
    code, _, body = respond(app, "/api/believe", {"s": _selection(app, case), **more})
    assert code == 422 and why in json.loads(body)["refused"]


def _selection(app, case):
    return json.dumps(pick(app, case).to_dict())


def test_what_is_ruled_out_is_told_from_what_no_season_has(app):
    """After the table it is proved who came first. Of a table by points nothing is proved, so
    that no season has a team relegated shows no more than that."""
    after, soccer = pick(app, AFTER), pick(app, SOCCER)
    for s, thing, why in (
        (after, f"first({B})", "has it, .*It is ruled out: however the games left go"),
        (after, f"not first({B})", "It is settled: however the games left go"),
        (after, f"first({A})", "every one of these seasons has it, .*It is settled"),
        (after, f"not first({A})", "It is ruled out"),
        (soccer, f"finishes({B}, relegated)", "does not show that it is certain or impossible"),
    ):  # fmt: skip
        with pytest.raises(Unsupported, match=why):
            believe(app, s, thing, "50%")
    asker = _Asker(app.world(after).future)  # Not first, and in the bracket, which is open.
    for thing in (f"champion({B})", f"reaches({B}, final)", f"champion({A})"):
        assert module._proven(asker, thing) is None
    d = believe(app, after, f"champion({A})", "40%", because=f"first({B})")
    assert "It is ruled out" in d["reason"]["why"] and d["rungs"]["rows"]
    d = believe(app, soccer, f"finishes({B}, champion)", "45%", because=f"finishes({B}, relegated)")
    assert "does not show that it is certain or impossible" in d["reason"]["why"]


def test_a_team_that_cannot_come_into_the_bracket_is_in_none_of_its_rounds():
    """Of four teams two go on. With two games lost and the others' won, one is out of it, and
    it is not certain that another is not."""
    top = Bracket((Tie("final", "final", Seed("toy", 1), Seed("toy", 2), hosts="N", stage="late",
                       first="place"),), ("final",), "final")  # fmt: skip
    season = league_of(("BEE", "CAT", "CAT", "BEE"), rules=toy(bracket=top))
    asker = _Asker(season.simulate(provider=Matrix(UNEVEN, neutral="average"), draws=500))

    def proven(text):
        return module._proven(asker, event(asker.world, text)[0])

    for thing in ("champion(ANT)", "reaches(ANT, final)", "seed(ANT) <= 2", "first(ANT)"):
        assert proven(thing) == "impossible" and proven(f"not {thing}") == "certain", thing
    for thing in ("champion(BEE)", "first(BEE)", "wins(ANT) >= 9", "beats(ANT, next)"):
        assert proven(thing) is None, thing


def test_two_views_that_are_the_same_have_nothing_to_tell_them_apart(app):
    s = pick(app, SOCCER, draws=4000)
    thing, reason = f"finishes({B}, champion)", f"beats({B}, next)"
    now, p = (asked(app, s, f"chance of {x}")["value"] for x in (thing, reason))
    d = believe(app, s, thing, str(now), because=reason, sure=str(p))
    assert d["agrees"] and d["tests"]["first"] is None and not d["tests"]["any"]
    for r in d["tests"]["rows"]:
        assert (r["gap"], r["clear"]) == (pytest.approx(0, abs=1e-12), False)
        assert r["tells"]["yes"] == pytest.approx(0.5)
    for r in d["also"]["own"] + d["also"]["others"]:
        assert r["views"][YOURS]["by"] == pytest.approx(0, abs=1e-9)


def test_a_reason_too_few_seasons_have_is_refused_and_the_rest_is_told(app):
    s, thing = pick(app, SOCCER), f"finishes({B}, champion)"
    d = believe(app, s, thing, "45%", because=f"wins({B}, next(5)) = 0")
    assert "too few to say what follows from it" in d["reason"]["why"]
    assert d["rungs"]["rows"] and d["views"]
    d = believe(app, s, thing, "45%", because=f"finishes({B}, relegated)")
    assert d["reason"]["why"].startswith("none of the 1,200 seasons have it")
    d = believe(app, s, thing, "45%", because=f"({thing}) and {thing}")
    assert "it is no reason for it" in d["reason"]["why"]


def test_a_view_that_would_rest_on_too_few_seasons_is_not_told(app, monkeypatch):
    s, thing = pick(app, SOCCER), f"finishes({B}, champion)"
    monkeypatch.setattr(_View, "effective", property(lambda self: 99.0))
    d = believe(app, pick(app, SOCCER, seed=11), thing, "45%")
    few = "it would rest on as little as 99 seasons, fewer than 100"
    assert [(v["key"], v["no"], v["why"]) for v in d["views"]][:3] == [
        (k, "few", few) for k in (LEAST, SOON, DESPITE)]  # fmt: skip
    assert d["pair"] is None and d["tests"] is None and d["also"] is None
    assert s is not None


# Said anywhere, the same.


def test_words_and_the_language_are_one_question(app):
    s = pick(app, TABLE)
    one = believe(app, s, "Corran wins the title", "45%", because="Corran wins its next game")
    two = believe(app, s, TITLE, 0.45, because=f"beats({C}, next)")
    assert one == two
    both = believe(app, s, TITLE, "45%", because=f"beats({C}, next)\nbeats({A}, next)")
    assert both["because"] == f"beats({C}, next) and beats({A}, next)"


def test_two_beliefs_are_not_taken_for_each_other(app):
    s, reason = pick(app, TABLE), f"beats({C}, next)"
    asks = [{"chance_": "45%"}, {"chance_": "40%"}, {"chance_": "at least 45%"},
            {"chance_": "45%", "because": reason}, {"chance_": "45%", "because": reason, "sure": "70%"},
            {"chance_": "45%", "because": reason, "sure": "75%"}]  # fmt: skip
    found = [json.dumps(believe(app, s, TITLE, **x), sort_keys=True) for x in asks]
    assert len(set(found)) == len(asks)
    assert [json.dumps(believe(app, s, TITLE, **x), sort_keys=True) for x in asks] == found


def test_the_answer_is_the_same_by_the_api_and_the_command(app, capsys):
    s = pick(app, TABLE)
    more = {
        "thing": "Corran wins the title",
        "chance": "45%",
        "because": "Corran wins its next game",
    }
    here = app.answer("believe", s, **more)["data"]
    code, _, body = respond(app, "/api/believe", {"s": json.dumps(s.to_dict()), **more})
    assert code == 200 and json.loads(json.dumps(here)) == json.loads(body)["data"]
    asked_ = [x for k, v in more.items() for x in ("--with", f"{k}={v}")]
    select = json.dumps({"cutoff": "2026-11-08T12:00:00Z", "draws": 900})
    assert main(["app", "--sport", "basketball", "--view", "believe", "--select", select, *asked_]) in (0, None)  # fmt: skip
    assert json.loads(capsys.readouterr().out)["data"] == json.loads(json.dumps(here))


# The page.


def drawn(payload, folder, here):
    """What the page says of an answer, on stubs, and where each of its links goes."""
    html = (Path(module.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("async function foretold(")
    body = html[i : html.index("\n// What it would take:", i)]
    stubs = (STUBS.replace("HERE", json.dumps({"sel": {}, "inner": "believe", **here}))
             .replace("GAMES", "{}").replace("REPLY", json.dumps(payload)))  # fmt: skip
    end = "const k=await believes();return JSON.stringify({text:text({kids:k.flat(9)}),nav,asked,dialogs});"
    return _script(stubs + body + end, folder)


@pytest.mark.parametrize(("case", "here"), [
    (SOCCER, {"vt": f"finishes({B}, champion)", "vc": "45%"}),
    (SOCCER, {"vt": f"finishes({B}, champion)", "vc": "under 5%"}),
    (SOCCER, {"vt": f"finishes({B}, champion)", "vc": "45%", "vb": f"beats({B}, next)"}),
    (SOCCER, {"vt": f"finishes({B}, champion)", "vc": "45%", "vb": f"beats({B}, next)", "vs": "100%"}),
    (SOCCER, {"vt": f"finishes({B}, champion)", "vc": "45%", "vb": f"finishes({B}, relegated)"}),
    (SOCCER, {"vt": f"beats({B}, next)", "vc": "80%"}), (SOCCER, {"vt": f"finishes({B}, champion)", "vc": "over 1%"}),
    (TENNIS, {"vt": "champion(player-09)", "vc": "2%"}), (TABLE, {"vt": f"reaches({A}, final)", "vc": "20%"}),
    (AFTER, {"vt": f"champion({A})", "vc": "40%"}), (TABLE, {"vt": TITLE, "vc": "45%"}),
    (TABLE, {"vt": TITLE, "vc": "45%", "vb": f"champion({B})", "vs": "70%"}),
    (TABLE, {"vt": TITLE, "vc": "45%", "vb": f"champion({B})", "vs": "55%"}),
    (TABLE, {"vt": TITLE, "vc": "20% to 36%", "vb": f"reaches({C}, final)", "vs": "85%"}),
    (TABLE, {"vt": TITLE, "vc": "at least 50%", "vb": f"reaches({C}, final)", "vs": "85%"}),
])  # fmt: skip
def test_the_page_tells_all_of_it(app, tmp_path, case, here):
    s = pick(app, case, draws=4000)
    more = {
        "thing": here["vt"],
        "chance": here["vc"],
        "because": here.get("vb"),
        "sure": here.get("vs"),
    }
    more = {k: v for k, v in more.items() if v}
    d = app.answer("believe", s, **more)["data"]
    shown = drawn(d, tmp_path, here)
    assert shown["asked"] == [["believe", {"at": None, **more}]]
    said = shown["text"] + " ".join(shown["dialogs"])
    for wrong in ("undefined", "NaN", "[object", "null", "Infinity"):
        assert wrong not in said, wrong
    assert "You say" in said
    for r in (d["rungs"] or {}).get("rows", []):
        if r["needs"]:
            assert f"{100 * r['needs']['value']:.1f}%" in said
    for v in d["views"]:
        if v["why"]:
            assert v["why"][1:] in said
    for part in ("rungs", "tests", "also", "reason"):
        if d[part] and d[part]["why"]:
            assert d[part]["why"][1:] in said
    if d["agrees"]:
        assert "nothing to explain" in said
    r, bad = d["reason"], [v for v in d["views"] if v["key"] == YOURS and v["why"]]
    if r and not r["why"] and r["implied"]:
        ranged = d["low"] < d["high"]
        assert ("That is within what you say" in said) == (r["within"] and ranged)
        assert ("are left to explain" in said) == r["left_clear"]
        assert ("see “As you say” below" in said) == (r["left_clear"] and not bad)
    assert ("do not go together" in said) == bool(bad)
    if any(v["key"] == ONCE for v in d["views"]):
        assert "Likelier once it happens" in said
    if d["looked"] and d["looked"]["left"]:
        assert "A run of another length may do too, or sooner." in said
    if d["views"] and d["built_on"]:
        assert f"{100 * d['seasons']['reason']['value']:.1f}%" in said
        (row,) = re.findall(r"So the thing in all(.*?)(?=[A-Z])", said + "Z")
        assert row.count(f"{100 * d['taken']:.1f}%") >= sum(not v["why"] for v in d["views"])
        assert f"{100 * d['seasons']['chance']['value']:.1f}%" in row


def test_the_page_asks_nothing_until_both_are_said(app, tmp_path):
    for here in ({}, {"vt": TITLE}, {"vc": "50%"}):
        shown = drawn({}, tmp_path, here)
        assert shown["asked"] == []
    assert "Now say your chance of it." in drawn({}, tmp_path, {"vt": TITLE})["text"]


def test_a_figure_given_something_is_followed_with_it(app, tmp_path):
    here = {"vt": f"finishes({B}, champion)", "vc": "45%", "pg": "champion(somebody)"}
    d = believe(app, pick(app, SOCCER), here["vt"], here["vc"])
    goes = [x["pg"] for x in drawn(d, tmp_path, here)["nav"] if x.get("inner") == "follow"]
    r = d["rungs"]["rows"][0]
    assert f"{r['event']}\n{here['vt']}" in goes and f"{r['opposite']}\n{here['vt']}" in goes
    assert not [x for x in goes if "somebody" in x]


def test_something_else_that_is_believed_is_read_from_its_beginning(tmp_path):
    html = (Path(module.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("let lastly_=")
    code = html[i : html.index("\n", i)]
    one = {"part": "predictions", "inner": "believe", "vt": "a", "vc": "45%"}
    goes = [one, one, one | {"vc": "40%"}, one | {"vc": "40%", "vb": "b"},
            one | {"vc": "40%", "vb": "b", "vs": "80%"}, one | {"vt": "c"}, one | {"vt": "c"}]  # fmt: skip
    source = f"""
let here={{}},n=0;const window={{scrollTo(){{n+=1}}}},found=[];
{code}
for(const x of {json.dumps(goes)}){{here=x;n=0;fresh();found.push(n)}}
return JSON.stringify(found);"""
    assert _script(source, tmp_path)[1:] == [0, 1, 1, 1, 1, 0]


def test_any_chance_can_be_thought_otherwise_of(app, tmp_path):
    d = believe(app, pick(app, SOCCER), f"finishes({B}, champion)", "45%")
    goes = [
        x
        for x in drawn(d, tmp_path, {"vt": "x", "vc": "45%"})["nav"]
        if x.get("inner") == "believe"
    ]
    assert {"part": "predictions", "inner": "believe", "vt": f"finishes({B}, champion)", "vc": None,
            "vb": None, "vs": None} in goes  # fmt: skip


@pytest.mark.parametrize(("event_", "words"), [
    (f"beats({B}, next)", f"<{B}> wins its next game"),
    (f"not beats({B}, next)", f"<{B}> does not win its next game"),
    (f"wins({B}, next(5)) >= 4", f"<{B}> wins at least 4 of its next 5 games"),
    (f"wins({B}, next(5)) >= 5", f"<{B}> wins all of its next 5 games"),
    (f"wins({B}, next(10)) <= 3", f"<{B}> wins at most 3 of its next 10 games"),
    (f"wins({B}, next(3)) <= 0", f"<{B}> wins none of its next 3 games"),
    (f"wins({B}, left) >= 6", f"<{B}> wins at least 6 of the games it has left"),
    ('wins("1610612743", next(20)) >= 12', "<1610612743> wins at least 12 of its next 20 games"),
    (f"champion({D})", f"<{D}> wins the title"), (f"seed({D}) <= 4", None),
])  # fmt: skip
def test_what_happens_is_said_in_words_or_left_as_it_is(tmp_path, event_, words):
    html = (Path(module.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("async function foretold(")
    body = html[i : html.index("\n// What it would take:", i)]
    stubs = STUBS.replace("HERE", '{"sel":{}}').replace("GAMES", "{}").replace("REPLY", "{}")
    assert _script(stubs + body + f"return JSON.stringify(inWords({json.dumps(event_)}));", tmp_path) == words  # fmt: skip


def test_nothing_unsupported_is_hidden_behind_a_number():
    with pytest.raises(Unsupported, match="no season that this view"):
        cells = SimpleNamespace(p=np.array([0.2, 0.3, 0.1, 0.4]), at=np.array([0, 1, 2, 3]),
                                share=np.array([0.2, 0.3, 0.1, 0.4]), future=None)  # fmt: skip
        _View(cells, _both(1.0, 0.5)).mean(np.ones(4), np.array([False, False, True, True]))
