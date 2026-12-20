"""Everything predicted of one window, what would change the picture most, and what follows from any
of it: each figure is the one Ask gives, and each rule is held against counting the seasons."""

import itertools
import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from test_engine_season_current import _opener, night
from test_engine_season_edition import _script, relied
from test_engine_season_horizons import _page
from test_engine_season_insight import UNEVEN, fixed, semis, toy
from test_engine_season_insight import small as league_of

from statseye.core import stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import predictions as module
from statseye.engine.season import published, synthetic
from statseye.engine.season.application import Application
from statseye.engine.season.ask import Lacking, Mistake, World, _Season, ask, event
from statseye.engine.season.insight import (
    _asks,
    _outcome,
    _side,
    _ways,
    coming,
    consequential,
    insight,
)
from statseye.engine.season.places import invented
from statseye.engine.season.predictions import OVER, _Asker, _Picture, follow
from statseye.engine.season.providers import Matrix
from statseye.engine.season.server import respond

__all__ = ["night"]  # Used by name, as a fixture.

A, B, C, D = synthetic.four().competition.ids  # alder-bay, brinmouth, corran, dunmere
TABLE, AFTER, SOCCER, TENNIS = "table", "after", "soccer", "tennis"
AT = {
    TABLE: {"sport": "basketball", "cutoff": "2026-11-08T12:00:00Z", "draws": 900},
    AFTER: {"sport": "basketball", "draws": 2000},
    SOCCER: {"sport": "soccer", "draws": 1200},
    TENNIS: {"sport": "tennis", "draws": 900},
}
"""A table half over, its playoffs under way, a league with draws, and a tournament."""


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    folder = tmp_path_factory.mktemp("predictions") / "all"
    return Application(invented(folder, ("basketball", "soccer", "tennis")), patience=None)


@pytest.fixture(scope="module")
def watched(night, tmp_path_factory):
    """The invented night as a watch published it, and the name of one prediction of it."""
    folder = night["top"] / "watch"
    place = _opener(published.latest(folder, tmp_path_factory.mktemp("pin") / "pin"))
    app = Application([place], watch=folder, opener=_opener, patience=None)
    return app, published.published(app, app.select())["prediction"]["name"]


@pytest.fixture(scope="module")
def every():
    """A small season, every way it can go."""
    return league_of(rules=toy(bracket=semis())).simulate(
        provider=Matrix(UNEVEN, neutral="average"), exact=True)  # fmt: skip


def pick(app, case, **more):
    return app.select(AT[case] | more)


def told(app, s, over, **more):
    return app.answer("predictions", s, over=over, **more)["data"]


def figures(found):
    """Every figure in an answer that has a question beside it."""
    if isinstance(found, dict):
        if "value" in found and ("event" in found or "of" in found):
            yield found
        for v in found.values():
            yield from figures(v)
    elif isinstance(found, list):
        for v in found:
            yield from figures(v)


def question(x, given=None):
    said = f"chance of {x['event']}" if "event" in x else f"average of {x['of']}"
    return said + (f" given {given}" if given else "")


def held_to_ask(app, s, found, given=None, at=None):
    """Asks each figure's own question, as the page would, and holds the two together."""
    seen = {}
    for x in figures(found):
        seen.setdefault(question(x, given if "was" in x else None), []).append(x)
    for text, rows in seen.items():
        more = {} if at is None else {"at": at}
        answer = app.answer("ask", s, question=text, **more)["data"]["answers"][-1]
        (row,) = answer["rows"]
        for x in rows:
            assert (x["value"], x["error"]) == (row["value"], row["error"]), text
            assert x["seasons"] == row["support"]["answered"], text
            assert (x["word"], x["with"]) == (row["support"]["word"], row["support"]["with"])
            if "was" in x:
                w = row["without"]
                assert (x["was"], x["by"], x["by_error"], x["clear"]) == (
                    w["value"], w["by"], w["error"], w["clear"]), text  # fmt: skip
    return len(seen)


def moving(found):
    """The same without the figures of teams that a result moves, which are given that result."""
    if isinstance(found, dict):
        return {k: moving(v) for k, v in found.items() if k not in ("teams", "a_wins")
                or (k == "teams" and isinstance(v, dict))}  # fmt: skip
    return [moving(v) for v in found] if isinstance(found, list) else found


# One answer, wherever it is asked.


@pytest.mark.parametrize("over", OVER)
@pytest.mark.parametrize("case", AT)
def test_every_figure_is_the_one_ask_gives(app, case, over):
    s = pick(app, case)
    d = told(app, s, over)
    n = held_to_ask(app, s, moving(d))
    assert n or d["later"] or not d["counts"]["games"]
    # And those of the teams a result moves, which are given that result.
    for part in ("changing", "surprising"):
        for r in (d[part] or {}).get("rows", []):
            for way in r.get("ways", [r]):
                assert held_to_ask(app, s, way["teams"], way["event"])
    for r in (d["rounds"] or {}).get("rows", []):
        for m in r["meetings"]:
            x = m["a_wins"]
            text = question(x, m["event"])
            (row,) = app.answer("ask", s, question=text)["data"]["answers"][0]["rows"]
            assert (x["value"], x["error"]) == (row["value"], row["error"])


@pytest.mark.parametrize("over", ["week", "table", "season"])
def test_a_published_prediction_is_looked_over_as_it_was_published(watched, over):
    app, name = watched
    s = app.select()
    d = told(app, s, over, at="now")
    assert d["now"]["name"] == name and d == told(app, s, over, at=name)
    assert d["now"]["put_in"] is None
    assert held_to_ask(app, s, moving(d), at=name)
    e = d["games"][0]["ways"][0]["event"] if d["games"] else f"champion({A})"
    f = app.answer("follow", s, given=e, at=name)["data"]
    assert f["now"] == d["now"] and held_to_ask(app, s, f, e, at=name)
    # It is asked with nothing put in, or not at all.
    put = app.select({"scenario": {"cancel": [d["games"][0]["game"]]}}) if d["games"] else None
    for ask_ in (lambda: told(app, put, over, at=name),
                 lambda: app.answer("follow", put, given=e, at=name)):  # fmt: skip
        if put:
            with pytest.raises(Unsupported, match="with nothing put in"):
                ask_()


def test_an_earlier_prediction_is_looked_over_from_its_own_seasons(watched):
    app, name = watched
    s = app.select()
    names = [x["name"] for x in published.published(app, s)["times"]]
    other = next(n for n in names if n != name)
    d, last = (told(app, s, "season", at=n) for n in (other, name))
    assert (d["now"]["name"], last["now"]["name"]) == (other, name)
    assert d["now"]["simulation"] != last["now"]["simulation"]
    assert held_to_ask(app, s, moving(d), at=other)
    # Which prediction it is of is settled once, so that a newer one cannot come in between.
    assert _side(app, s, other).selection.cutoff < _side(app, s, name).selection.cutoff


def test_two_seasons_of_one_selection_are_not_taken_for_each_other(app, monkeypatch):
    """As where a prediction was published from records that have been corrected since."""
    s = pick(app, TABLE)
    e = f"champion({A})"
    mine = told(app, s, "season"), follow(app, s, e)
    other = replace(_side(app, s, None), future=app.world(pick(app, TABLE, seed=9)).future)
    monkeypatch.setattr(module, "_side", lambda *_: other)
    theirs = told(app, s, "season"), follow(app, s, e)
    assert mine[0]["ends"] != theirs[0]["ends"] and mine[1]["both"] != theirs[1]["both"]
    want = other.future.probability(other.future.team(A).champion)
    assert theirs[1]["both"]["value"] == want


def test_what_is_put_in_is_in_all_of_it(app):
    g = told(app, pick(app, TABLE), "table")["games"][0]
    s = pick(app, TABLE, scenario={"force": {g["game"]: {"winner": g["away"]}}})
    d = told(app, s, "table")
    assert d["now"]["put_in"]["force"]
    row = next(r for r in d["games"] if r["game"] == g["game"])
    assert {w["winner"]: w["value"] for w in row["ways"]} == {g["home"]: 0.0, g["away"]: 1.0}
    # Nothing is left to learn of it, so it changes nothing and is in no combination.
    assert row["moves"] is None
    assert g["game"] not in {r["game"] for r in d["changing"]["rows"] + d["unlikely"]["rows"]}
    assert held_to_ask(app, s, moving(d))
    assert held_to_ask(app, s, follow(app, s, f"champion({A})"), f"champion({A})")


# Every game, and none left out.


@pytest.mark.parametrize("case", AT)
def test_every_game_to_come_is_in_the_windows_it_belongs_to(app, case):
    s = pick(app, case)
    season = app.world(s).season
    left = {f.id for f in season.fixtures if f.remaining}
    found = {over: told(app, s, over) for over in OVER}
    ids = {over: [g["game"] for g in d["games"]] for over, d in found.items()}
    assert set(ids["table"]) | set(ids["playoffs"]) == left
    assert not set(ids["table"]) & set(ids["playoffs"])
    today = module._today(app.world(s).future)
    for over, (low, high) in module.DAYS.items():
        want = {f.id for f in season.fixtures if f.remaining and f.starts and
                today + timedelta(low) <= season.day(f) <= today + timedelta(high)}  # fmt: skip
        assert set(ids[over]) == want, over
    for over, d in found.items():
        windows = {w["over"]: w for w in d["windows"]}
        assert list(windows) == list(OVER)
        if over != "season":
            c = d["counts"]
            assert windows[over]["games"] == c["games"] == len(ids[over]) == c["told"] + c["not"]
            for g in d["games"]:
                assert bool(g["ways"]) != bool(g["why"])
                if g["ways"]:
                    assert sum(w["value"] for w in g["ways"]) == pytest.approx(1)


def _season(future, change, **more):
    """The same seasons of another list of games."""
    season = replace(future.season, fixtures=change(future.season.fixtures))
    return season.simulate(300, seed=3, provider=future.plan.provider, **more)


def test_a_game_under_way_is_of_today_also_when_it_began_the_day_before():
    future = synthetic.four(11).simulate(300, seed=3, provider=fixed(None))
    first = future.season.remaining[0]
    late = future.season.cutoff - timedelta(hours=30)

    def began(status):
        return lambda games: tuple(
            replace(f, status=status, starts=late) if f.id == first.id else f for f in games)  # fmt: skip

    law = future.plan.provider.law(module_matchup(first))
    on = _season(future, began("in_progress"), live={first.id: law})
    assert on.season.day(on.season.fixture(first.id)) < module._today(on)
    assert first.id in [f.id for f in module._within(on, "today")]
    (row,) = module._games(_Asker(on), [on.season.fixture(first.id)], {})
    assert row["under_way"] and row["ways"]
    assert first.id not in [f.id for f in module._within(on, "tomorrow")]


def module_matchup(f):
    from statseye.engine.season.providers import Matchup

    return Matchup(f.home, f.away, f.stage)


def test_a_game_that_cannot_be_told_is_listed_with_why(app):
    s = pick(app, TABLE)
    future = app.world(s).future
    f = future.season.remaining[0]
    gone = replace(f, id="elsewhere", stage="cup")
    nobody = replace(f, id="to-be-known", stage="final", home=None)
    season = replace(future.season, fixtures=(*future.season.fixtures, gone, nobody))
    shown = SimpleNamespace(season=season, _place=future._place, _knocked=future._knocked)
    asker = SimpleNamespace(future=shown)
    rows = module._games(asker, [gone, nobody], {})
    assert [r["why"] for r in rows] == ["it is not one of the games the bracket plays",
                                       "who is in it is not known"]  # fmt: skip
    assert all(r["ways"] == [] and r["moves"] is None for r in rows)


def test_a_window_with_no_game_says_so_and_where_one_is(app):
    d = told(app, pick(app, TENNIS), "tomorrow")
    assert d["counts"] == {"games": 0, "told": 0, "not": 0} and d["later"] == "today"
    assert d["changing"]["why"] == "no game in it can still go either way in these seasons"
    soccer = {w["over"]: w["why"] for w in told(app, pick(app, SOCCER), "season")["windows"]}
    assert soccer["playoffs"] == "this competition has no round after its table"
    assert told(app, pick(app, SOCCER), "playoffs")["rounds"]["why"] == soccer["playoffs"]
    assert [w["why"] for w in told(app, pick(app, AFTER), "season")["windows"]
            if w["over"] == "table"] == ["no game of the table is left"]  # fmt: skip


# What would change the picture.


def by_hand(future, what, inside):
    """Half of what every team's chance moves by, in the seasons that have something."""
    total, open_ = 0.0, np.zeros(future.rows, bool)
    for t in future.competition.ids:
        open_ |= future._unknown(_asks(future)[t][what].needs)
    share = np.where(open_, 0.0, future._share)
    share = share / share.sum()
    for t in future.competition.ids:
        hit = _asks(future)[t][what].holds(future.columns)
        total += abs(share[inside] @ hit[inside] / share[inside].sum() - share @ hit)
    return total / 2


def test_how_far_a_result_moves_the_picture_is_half_of_what_all_chances_move(every):
    picture = _Picture(every, lambda t: _asks(every)[t]["champion"])
    games = list(every.season.remaining)
    x, names = _ways(every, games)
    for k in range(len(names)):
        inside = x[:, k] > 0
        if inside.any():
            got = picture.told(x[:, k])
            assert got["shift"] == pytest.approx(by_hand(every, "champion", inside))
            assert got["shift_error"] == 0
    assert picture.told(np.zeros(every.rows)) is None
    # On average over how a game may go, that is how much of it changes hands.
    rows = {r["game"]: r for r in consequential(
        every, lambda t: _asks(every)[t]["champion"], games, len(games))}  # fmt: skip
    for f in games:
        ways = [k for k, (g, _) in enumerate(names) if g.id == f.id]
        mean = sum(float(picture.first @ x[:, k]) * picture.told(x[:, k])["shift"]
                   for k in ways if x[:, k].any())  # fmt: skip
        assert rows[f.id]["moves"] == pytest.approx(mean)


def test_the_combinations_are_the_ones_that_counting_every_way_finds(every, monkeypatch):
    picture = _Picture(every, lambda t: _asks(every)[t]["champion"])
    games = list(every.season.remaining)
    x, names = _ways(every, games)
    moves = {}
    for size in (1, 2, 3):
        for ways in itertools.combinations(range(len(names)), size):
            inside = np.prod(x[:, list(ways)], axis=1) > 0
            if len({names[k][0].id for k in ways}) == size and picture.first @ inside:
                moves[ways] = by_hand(every, "champion", inside)
    good = {w: v for w, v in moves.items() if len(w) > 1 and v > 1e-9
            and all(v > moves[p] + 1e-9 for p in itertools.combinations(w, len(w) - 1))}  # fmt: skip
    narrow, _ = module._combinations(picture, games, 1)
    monkeypatch.setattr(module, "WIDTH", 1000)  # A third result is looked for with every pair.
    found, said = module._combinations(picture, games, 50)
    index = {(f.id, winner): k for k, (f, winner) in enumerate(names)}
    got = [tuple(sorted(index[f.id, winner] for f, winner in ways)) for ways, _ in found]
    assert got and set(got) <= set(good)
    assert moves[got[0]] == pytest.approx(max(good.values()))
    assert said["tried"] == len([w for w in moves if len(w) > 1]) and said["least"] == 0
    assert [w for w, _ in narrow] == [w for w, _ in found[:1]]
    # One result is in two of them at most, and no two of them share two.
    flat = [k for ways in got for k in ways]
    assert all(flat.count(k) <= module.TWICE for k in flat)
    assert all(len({*a} & {*b}) < 2 for a, b in itertools.combinations(got, 2))


class Coins:
    """Games that are coins, and a title that some of them decide."""

    exact = False

    def __init__(self, seed, games=12, rows=4000, deciding=(0, 1)):
        rng = np.random.default_rng(seed)
        self.rows, self._share = rows, np.full(rows, 1 / rows)
        self.coins = rng.random((rows, games)) < 0.5
        lead = self.coins[:, list(deciding)].all(1)
        won = np.where(lead, rng.random(rows) < 0.9, rng.random(rows) < 0.3)
        self.columns = {"A": won, "B": ~won}
        self.competition = SimpleNamespace(ids=("A", "B"))
        self.games = [SimpleNamespace(id=f"g{k}", home="A", away="B") for k in range(games)]

    def _unknown(self, needs):
        return np.zeros(self.rows, bool)

    def ways(self, future, games):
        k = [self.games.index(g) for g in games]
        x = np.array([v for i in k for v in (self.coins[:, i], ~self.coins[:, i])], float).T
        return x, [(self.games[i], side) for i in k for side in "AB"]


def test_a_result_that_adds_nothing_is_in_no_combination(monkeypatch):
    """Ten games that say nothing, beside two that decide the title together."""
    found = []
    for seed in range(25):
        future = Coins(seed)
        monkeypatch.setattr(module, "_ways", future.ways)
        ask_ = lambda t: SimpleNamespace(needs=(), holds=lambda c, t=t: c[t])  # noqa: E731
        sets, _ = module._combinations(_Picture(future, ask_), future.games, 5)
        found.append([{(f.id, w) for f, w in ways} for ways, _ in sets])
    both = {("g0", "A"), ("g1", "A")}
    assert all(sets and sets[0] == both for sets in found)
    spare = [k for sets in found for ways in sets for k in ways if k[0] not in ("g0", "g1")]
    assert len(spare) <= 2  # Of 25 slates with some hundreds of combinations each.


def test_with_too_few_seasons_nothing_is_tried_and_one_game_is_no_combination(app):
    d = told(app, pick(app, SOCCER, draws=150), "tomorrow")
    s = d["surprising"]
    assert (s["why"], s["rows"], s["tried"], s["least"]) == (None, [], 0, None)
    season = app.world(pick(app, TENNIS)).season
    one = [f for f in season.fixtures if f.remaining and None not in f.sides][:1]
    with pytest.raises(Unsupported, match="a combination takes two"):
        module._surprising(None, None, "champion", one, [], 5)


def test_what_is_found_in_one_half_is_told_from_the_other(app):
    future = app.world(pick(app, SOCCER)).future
    picture = _Picture(future, lambda t: _asks(future)[t]["champion"])
    assert not (picture.first * picture.second).any()
    assert picture.first.sum() == pytest.approx(1) and picture.second.sum() == pytest.approx(1)
    # A coin that says nothing is told as nothing, give or take its error, and not as a gain.
    rng, told_ = np.random.default_rng(5), []
    for _ in range(200):
        x = picture.told((rng.random(future.rows) < 0.3).astype(float))
        told_.append(x["shift"] / x["shift_error"])
    assert abs(np.mean(told_)) < 0.25 and 0.8 < np.std(told_) < 1.2


def test_games_weighed_some_at_a_time_come_out_as_all_at_once(app, monkeypatch):
    future = app.world(pick(app, SOCCER)).future
    games = [f for f in module._within(future, "month") if module._drawn(future, f)]
    ask_ = lambda t: _asks(future)[t]["champion"]  # noqa: E731
    whole = consequential(future, ask_, games, len(games))
    assert len(whole) == len(games) > 40
    monkeypatch.setattr(module, "SLICE", 7)
    parts = module._weighed(future, ask_, games)
    assert [r["game"] for r in parts] == [r["game"] for r in whole]
    for a, b in zip(parts, whole, strict=True):
        assert (a["moves"], a["error"]) == pytest.approx((b["moves"], b["error"]), abs=1e-12)
        assert a["clear"] == b["clear"] and [t["team"] for t in a["teams"]] == [
            t["team"] for t in b["teams"]]  # fmt: skip


def test_what_luck_alone_would_show_is_taken_off_before_anything_is_ranked(app):
    """Half of what twenty chances move by is never nothing in a few hundred seasons."""
    future = app.world(pick(app, SOCCER)).future
    picture = _Picture(future, lambda t: _asks(future)[t]["champion"])
    x = (np.random.default_rng(8).random((future.rows, 300)) < 0.4).astype(float)
    size, give, seen = (np.diag(v) for v in picture.scores(x, x))
    raw = [np.abs((picture.first * x[:, k]) @ picture.y / (picture.first @ x[:, k])
                  - picture.base).sum() / 2 for k in range(300)]  # fmt: skip
    assert np.mean(raw) > 0.03 and abs(np.mean(size)) < np.mean(raw) / 2
    assert (size - give < 0).mean() > 0.98 and seen.mean() == pytest.approx(0.4, abs=0.01)


def test_the_least_expected_results_are_each_games_least_likely(app):
    s = pick(app, SOCCER)
    d = told(app, s, "tomorrow", top=4)
    least = sorted(min(w["value"] for w in g["ways"]) for g in d["games"])
    assert [r["value"] for r in d["unlikely"]["rows"]] == least[:4]
    assert len({r["game"] for r in d["unlikely"]["rows"]}) == 4
    assert len(d["changing"]["rows"]) == 4
    moves = [r["moves"] for r in d["changing"]["rows"]]
    assert moves == sorted(moves, reverse=True)
    assert moves[0] == max(g["moves"] for g in d["games"])


def test_a_result_that_cannot_come_about_is_not_the_least_expected(app):
    s = pick(app, SOCCER)
    future = app.world(s).future
    picture = _Picture(future, lambda t: _asks(future)[t]["champion"])
    games = [f for f in module._within(future, "week") if module._drawn(future, f)][:1]
    (row,) = module._games(_Asker(future), games, {})
    ways = sorted(row["ways"], key=lambda w: w["value"])
    ways[0]["value"] = 0.0
    (least,) = module._unlikely(_Asker(future), picture, games, [row], 5)
    assert least["event"] == ways[1]["event"] != ways[0]["event"]


def test_each_result_of_a_combination_is_told_alone_too(app):
    s = pick(app, SOCCER, draws=4000)
    d = told(app, s, "tomorrow", top=10)
    alone = {w["event"]: w["shift"] for g in d["changing"]["rows"] for w in g["ways"]}
    rows = d["surprising"]["rows"]
    assert rows
    for r in rows:
        assert [x["alone"] for x in r["results"]] == [alone[x["event"]] for x in r["results"]]
        assert r["event"] == " and ".join(x["event"] for x in r["results"])
        assert r["shift"] > max(x["alone"] for x in r["results"])
    assert all(len(w["teams"]) == 3 for g in d["changing"]["rows"] for w in g["ways"])


def test_the_picture_can_be_of_something_else(app):
    s = pick(app, SOCCER)
    d = told(app, s, "2 weeks", what="relegated")
    assert d["what"] == "relegated"
    teams = [t for r in d["changing"]["rows"] for w in r["ways"] for t in w["teams"]]
    assert teams and all(t["event"] == f"finishes({t['team']}, relegated)" for t in teams)
    with pytest.raises(KeyError, match="nothing a team's chance is told of"):
        told(app, s, "week", what="crowned")


# Teams, rounds and the end.


def test_what_each_team_does_over_a_window(app):
    s = pick(app, TABLE)
    d = told(app, s, "table")
    for r in d["teams"]["rows"]:
        assert r["games"] == sum(r["team"] in (g["home"], g["away"]) for g in d["games"])
        assert r["wins"]["of"] == f"wins({r['team']}, left)"
    assert sum(r["wins"]["value"] for r in d["teams"]["rows"]) == pytest.approx(len(d["games"]))
    week = told(app, s, "3 days")
    for r in week["teams"]["rows"]:
        assert r["wins"]["of"] == f"wins({r['team']}, next({r['games']}))"
        own = [g["game"] for g in week["games"] if r["team"] in (g["home"], g["away"])]
        world = World(future=app.world(s).future)
        (read,) = ask(world, f"average of {r['wins']['of']}").rows[0]["reads"]
        assert [g["game"] for g in read["games"]] == own


def test_the_rounds_and_the_end_hold_together(app):
    d = told(app, pick(app, TABLE), "playoffs")
    rounds = d["rounds"]["rows"]
    teams = [4, 2] if len(rounds) == 2 else None
    for r, n in zip(rounds, teams, strict=True):
        assert sum(x["value"] for x in r["reach"]) == pytest.approx(n)
        assert sum(m["value"] for m in r["meetings"]) == pytest.approx(n / 2)
        assert r["field"] == (r is rounds[0])
    ends = told(app, pick(app, TABLE), "season")["ends"]
    assert ends["columns"][0] == "champion"
    assert sum(r["chances"]["champion"]["value"] for r in ends["rows"]) == pytest.approx(1)
    for r in ends["rows"]:
        assert r["won"] <= r["wins"]["value"] <= r["won"] + r["left"]


@pytest.mark.parametrize("case", [TABLE, TENNIS])
def test_going_through_a_round_is_being_in_the_one_after_it(app, case):
    s = pick(app, case)
    future = app.world(s).future
    rounds = told(app, s, "playoffs")["rounds"]["rows"]
    then = [f"reaches({{}}, {r['round']})" for r in rounds[1:]] + ["champion({})"]
    for r, after in zip(rounds, then, strict=True):
        assert r["meetings"]
        for m in r["meetings"]:
            assert m["a_wins"]["event"] == after.format(m["a"])
            met = future.matchup(m["a"], m["b"], round=r["round"])
            assert m["a_wins"]["value"] == pytest.approx(met.first)


def test_what_is_not_predicted_is_said(app):
    apart = {x["horizon"]: x["why"] for x in told(app, pick(app, SOCCER), "season")["apart"]}
    assert "no player is projected" in apart["player"]
    assert apart["postseason"] == "this competition has no knockout rounds"


# What follows.


@pytest.mark.parametrize("case", AT)
def test_anything_listed_can_be_followed_and_each_figure_is_asks(app, case):
    s = pick(app, case)
    listed = [x for over in ("month", "playoffs", "season")
              for x in figures(moving(told(app, s, over))) if "event" in x]  # fmt: skip
    events = [x["event"] for x in listed if x["value"]]
    assert events
    for e in dict.fromkeys(events[:: max(1, len(events) // 6)]):
        d = follow(app, s, e)
        assert held_to_ask(app, s, d, e)
        assert d["both"]["value"] == next(x["value"] for x in listed if x["event"] == e)


def test_what_follows_is_counted_in_the_seasons_that_have_it(app):
    s = pick(app, TABLE)
    future = app.world(s).future
    e = f"beats({C}, next)"
    d = follow(app, s, "Corran wins its next game")
    assert [x["event"] for x in d["given"]] == [e] and d["event"] == e
    assert d["given"][0]["reads"][0]["games"], "which game it was read as is said"
    held = future.given(event(World(future=future), e)[1])
    groups = {g["key"]: g for g in d["groups"]}
    assert list(groups) == ["wins", "reaches semifinals", "reaches final", "champion"]
    for r in groups["champion"]["rows"]:
        assert r["value"] == held.probability(held.team(r["team"]).champion)
        assert r["was"] == future.probability(future.team(r["team"]).champion)
    # What one gains others lose, and what does not move is not listed.
    for key in ("wins", "champion", "reaches final"):
        assert sum(r["by"] for r in groups[key]["rows"]) == pytest.approx(0)
    for g in groups.values():
        assert all(r["by"] for r in g["rows"])
        sizes = [abs(r["by"]) for r in g["rows"]]
        assert sizes == sorted(sizes, reverse=True) and g["clear"] == sum(
            r["clear"] for r in g["rows"])  # fmt: skip


@pytest.mark.parametrize("case", [TABLE, SOCCER])
def test_other_games_are_those_still_open_and_only_clear_moves_are_told(app, case):
    s = pick(app, case)
    future = app.world(s).future
    open_ = {f.id for f in module._ahead(future, 7)}
    f = future.season.fixture(min(open_))
    d = follow(app, s, f"beats({f.home}, {f.id})", days=7)
    others = d["others"]
    # What was given is no longer open, so it is not news of another game.
    assert others["looked"] == len(open_) - 1
    assert f.id not in {r["game"] for r in others["rows"] + d["next"]["rows"]}
    assert all(r["clear"] for r in others["rows"])
    assert len(others["rows"]) < others["looked"]


def test_the_meetings_told_are_the_ones_that_move_most(app):
    s = pick(app, TENNIS)
    future = app.world(s).future
    f = next(f for f in module._within(future, "playoffs") if module._drawn(future, f))
    e = f"beats({f.home}, {f.id})"
    d = follow(app, s, e)
    held = future.given(event(World(future=future), e)[1])
    every = []
    for r in future.bracket.rounds:
        now, then = future.matchup_matrix(r), held.matchup_matrix(r)
        every += [abs(then[a][b] - now[a][b]) for a, b in itertools.combinations(now, 2)]
    sizes = [abs(m["by"]) for m in d["meetings"]["rows"]]
    assert len(sizes) == module.MEETINGS
    assert sizes == pytest.approx(sorted(every, reverse=True)[: module.MEETINGS])


@pytest.mark.parametrize("days", [3, 30])
def test_how_many_days_are_looked_at_is_what_was_asked(app, days):
    s = pick(app, TABLE)
    d = follow(app, s, f"champion({A})", days=days)
    assert d["days"] == days
    assert d["others"]["looked"] == len(module._ahead(app.world(s).future, days))


def test_one_thing_can_be_put_on_top_of_another(app):
    s = pick(app, TABLE, draws=4000)
    d = follow(app, s, f"beats({C}, next)")
    then = d["next"]["rows"][0]["ways"][0]["event"]
    both = follow(app, s, f"beats({C}, next)\n{then}")
    assert [x["event"] for x in both["given"]] == [f"beats({C}, next)", then]
    assert both["both"]["with"] < d["both"]["with"]
    assert held_to_ask(app, s, both, both["event"])
    told_ = {r["game"] for r in both["next"]["rows"]}
    assert both["next"]["rows"] and not told_ & {d["next"]["rows"][0]["game"]}
    # Said twice, or in another way, it is one thing.
    again = f"beats({C}, next)"
    for twice in (f"{again}\n{again}", f"Corran wins its next game\n{again}"):
        assert follow(app, s, twice)["event"] == d["event"]
    assert follow(app, s, f"first({C})\nseed({C}) = 1")["event"] == f"first({C})"


def test_a_thing_with_and_or_or_in_it_keeps_its_own_brackets(app):
    s = pick(app, TABLE, draws=3000)
    given = f"champion({A}) or champion({B})\nnot first({C})\nwins({A}, left) >= 1"
    d = follow(app, s, given)
    assert d["event"] == (f"(champion({A}) or champion({B})) and (not (first({C}))) and "
                          f"(wins({A}, left) >= 1)")  # fmt: skip
    future = app.world(s).future
    world = World(future=future)
    each = np.all([event(world, x)[1].holds(future.columns) for x in given.splitlines()], axis=0)
    assert d["both"]["with"] == int(each.sum())


@pytest.mark.parametrize(("given", "kind", "why"), [
    ("", ValueError, "say what to follow"), (" \n ", ValueError, "say what to follow"),
    ("the moon is full", Mistake, "no team known here"),
    (f"champion({A})\nchampion({B})", Unsupported, "does not show that it is impossible"),
    (f"wins({A})", Mistake, "happens"),
])  # fmt: skip
def test_what_cannot_be_followed_is_refused(app, given, kind, why):
    with pytest.raises(kind, match=why):
        follow(app, pick(app, TABLE), given)


@pytest.mark.parametrize(("view", "more", "kind"), [
    ("predictions", {"over": "someday"}, KeyError), ("predictions", {"top": 0}, ValueError),
    ("predictions", {"top": 21}, ValueError), ("predictions", {"top": True}, ValueError),
    ("follow", {"given": f"champion({A})", "days": 0}, ValueError),
    ("follow", {"given": f"champion({A})", "days": 367}, ValueError),
])  # fmt: skip
def test_what_is_no_window_and_no_number_is_refused(app, view, more, kind):
    with pytest.raises(kind):
        app.answer(view, pick(app, TABLE), **more)


def test_too_few_seasons_say_so_and_do_not_lead_on(app):
    s = pick(app, AFTER)
    d = follow(app, s, f"champion({C})")
    assert d["both"]["with"] < 2 * module.SEEN
    assert "too few to find in one half and tell from the other" in d["next"]["why"]
    assert d["both"]["word"] == ("thin" if d["both"]["with"] < module.SEEN else "enough")
    # Enough to be read, and still too few to be parted in two.
    given = "beats(corran, next)\nbeats(dunmere, next)"
    d = follow(app, pick(app, AFTER, draws=3500), given)
    assert module.SEEN <= d["both"]["with"] < 2 * module.SEEN
    assert "too few to find in one half and tell from the other" in d["next"]["why"]


# After the table, where the language did not reach.


def test_a_game_of_a_later_round_can_be_asked_about_by_its_name(app):
    s = pick(app, AFTER)
    future = app.world(s).future
    world = World(future=future)
    f = next(x for x in future.season.fixtures if x.id in future._knocked and x.remaining)
    game, home = f.id, f.home
    one = lambda q: ask(world, f"chance of {q}").rows[0]  # noqa: E731
    outcome = _outcome(future, game)
    assert one(f"beats({home}, {game})")["value"] == np.mean(outcome == 1)
    assert one(f"loses({home}, {game})")["value"] == np.mean(outcome == -1)
    # Its next game is the next of those, as the table is over, and the answer says which.
    said = one(f"beats({home}, next)")
    assert said["value"] == np.mean(outcome == 1)
    assert [g["game"] for g in said["reads"][0]["games"]] == [game]
    with pytest.raises(Mistake, match="no game still to come, or team"):
        ask(world, f"chance of beats({home}, 9-9-game-9)")


def test_which_game_of_the_table_is_next_is_not_known_where_one_has_no_time():
    future = synthetic.four(11).simulate(200, seed=3, provider=fixed(None))
    own = [f for f in future.season.remaining if C in f.sides]
    assert len(own) > 1
    untimed = _season(future, lambda games: tuple(
        replace(f, starts=None) if f.id == own[-1].id else f for f in games))  # fmt: skip
    said = ask(World(future=future), f"chance of beats({C}, next)").rows[0]["reads"][0]
    assert [g["game"] for g in said["games"]] == [own[0].id]
    with pytest.raises(Lacking):
        ask(World(future=untimed), f"chance of beats({C}, next)")


def test_a_game_that_may_not_be_played_is_not_lost_by_one_for_being_won_by_neither(app):
    """The last listed game of a series that may be over before it."""
    s = pick(app, AFTER)
    season = app.world(s).future.season
    on = next(f for f in season.fixtures if f.remaining)
    third = replace(on, id="third", status="upcoming", starts=on.starts + timedelta(days=2))
    future = app.world(s).future
    plan = future.plan
    future = replace(season, fixtures=(*season.fixtures, third)).simulate(
        2000, seed=4, provider=plan.provider, live=plan.live)  # fmt: skip
    outcome = _outcome(future, "third")
    reader = _Season(World(future=future))
    assert reader._won(third, on.home) == ("wins", "third", on.home)
    assert reader._won(third, on.away) == ("wins", "third", on.away)
    assert 0.1 < np.mean(outcome == 0) < 0.9
    asker = _Asker(future)
    one = lambda q: ask(asker.world, f"chance of {q}").rows[0]["value"]  # noqa: E731
    home, away = f"beats({on.home}, third)", f"beats({on.away}, third)"
    assert one(f"count({home}, {away}) = 0") == np.mean(outcome == 0)
    assert one(f"loses({on.home}, third)") == one(away) == np.mean(outcome == -1)
    (row,) = module._games(asker, [future.season.fixture("third")], {})
    assert [(w["winner"], w["value"]) for w in row["ways"]] == [
        (on.home, np.mean(outcome == 1)), (None, np.mean(outcome == 0)),
        (on.away, np.mean(outcome == -1))]  # fmt: skip
    # Its next game is the one under way, and not the one that may follow.
    assert one(f"beats({on.home}, next)") == one(f"beats({on.home}, {on.id})")

    # One with no time yet comes after it. Where none has one, which is next is not known.
    def asked(change):
        games = (*season.fixtures, replace(third, starts=None))
        made = replace(season, fixtures=tuple(map(change, games))).simulate(
            200, seed=4, provider=plan.provider, live=plan.live)  # fmt: skip
        return ask(World(future=made), f"chance of beats({on.home}, next)").rows[0]["reads"][0]

    assert [g["game"] for g in asked(lambda f: f)["games"]] == [on.id]
    with pytest.raises(Lacking, match="Name the game"):
        asked(lambda f: replace(f, starts=None) if f.id == on.id else f)


def test_insight_has_the_games_of_the_playoffs_too(app):
    s = pick(app, AFTER)
    future = app.world(s).future
    games = coming(future, 7)
    assert games and all(f.id in future._knocked for f in games)
    d = insight(app, s, "games", days=7)
    assert {g["game"] for g in d["games"]} == {f.id for f in games}
    assert all(not g["table"] for g in d["games"])
    mine = {g["game"]: g["moves"] for g in told(app, s, "playoffs")["games"]}
    assert {g["game"]: g["moves"] for g in d["games"]} == mine


# As it is served, and the page.


def test_it_is_served(app):
    s = json.dumps(AT[TABLE])
    code, _, body = respond(app, "/api/predictions", {"s": s, "over": "week", "top": "2"})
    assert code == 200 and len(json.loads(body)["data"]["changing"]["rows"]) <= 2
    code, _, body = respond(app, "/api/follow", {"s": s, "given": f"champion({A})", "days": "3"})
    assert code == 200 and json.loads(body)["data"]["days"] == 3
    assert respond(app, "/api/predictions", {"s": s, "over": "someday"})[0] == 422
    page = respond(app, "/", {})[2]
    assert '["predictions","Predictions"]' in page


STUBS = """
let here=HERE;const nav=[];
const text=n=>n==null||n===false?"":typeof n!=="object"?String(n):(n.kids||[]).map(text).join(" ");
function el(tag,opts,...kids){const o=opts||{};return {tag,opts:o,kids:kids.flat(9),addEventListener(){}}}
const section=(t,x,...k)=>({kids:["# "+t,x,...k].flat(9)}),card=(...k)=>({kids:k.flat(9)}),note=t=>({kids:[t].flat(9)});
const cells=x=>({kids:["|",...x].flat(9)}),table=(h,r)=>({kids:[...h,...r].flat(9)}),rows=l=>({kids:l.flat(9)});
const name=t=>t==null?"nobody":`<${t}>`,cap=t=>t[0].toUpperCase()+t.slice(1),md=t=>t.slice(5,10),hm=t=>t.slice(11,16);
const pct=p=>p==null?"none":(100*p).toFixed(1)+"%",num=(v,n=1)=>v.toFixed(n),code=t=>"`"+t+"`",short=w=>w,what_=w=>w;
const moved=d=>(d>0?"+":"-")+(100*Math.abs(d)).toFixed(2)+" pts",way=(d,c)=>!c?"":d>0?"up":"down",match=g=>`${name(g.away)} at ${name(g.home)}`;
const plural=(n,one)=>`${n} ${one}${n===1?"":"s"}`,dayOf=t=>`${md(t)}, ${hm(t)}`,teams=()=>["alder-bay"];
const dialogs=[],why={close(){}};let shown=null;
function button(t,make){const k=make();dialogs.push(text({kids:k.flat(9)}));k.flat(9).forEach(press);return t}
function press(n){if(!n||typeof n!=="object")return;if(n.tag==="button")n.opts.on.click();(n.kids||[]).forEach(press)}
function go(x){nav.push(x)}const link=(t,x)=>{nav.push(x);return t};
const SHELL={watched:true,games:GAMES};
const ofWhom=()=>"",leftOut=()=>"",main_=()=>"",within=()=>"",restsOn=()=>"",pick=(t,v,l)=>l.map(x=>x[1]).join(" ");
const won_=r=>r.winner==null?`${name(r.home)} and ${name(r.away)} draw`:`${name(r.winner)} wins`;
const gameLink=x=>x,readsOf=list=>(list||[]).map(r=>`[read as ${r.games.map(g=>g.game).join(" ")}]`);
const asked=[];function hold(){}async function view(of,more){asked.push([of,more]);return REPLY}
"""


def drawn(payload, folder, here, games=None, page="foreseen"):
    """What the page says of an answer, on stubs, and where each of its links goes."""
    html = (Path(module.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("async function foretold(")
    body = relied(html) + html[i : html.index("\n// What it would take:", i)]
    stubs = (STUBS.replace("HERE", json.dumps(here)).replace("GAMES", json.dumps(games or {}))
             .replace("REPLY", json.dumps(payload)))  # fmt: skip
    end = f"const k=await {page}();return JSON.stringify({{text:text({{kids:k.flat(9)}}),nav,asked,dialogs}});"
    return _script(stubs + body + end, folder)


@pytest.mark.parametrize(("case", "over"), [
    (TABLE, "table"), (AFTER, "playoffs"), (SOCCER, "2 weeks"), (TENNIS, "tomorrow"),
    (TENNIS, "playoffs"), (SOCCER, "playoffs"), (TABLE, "season"),
])  # fmt: skip
def test_the_page_shows_all_of_it_and_everything_shown_can_be_asked_and_followed(
    app, tmp_path, case, over
):
    s = pick(app, case)
    d = told(app, s, over)
    shown = drawn(d, tmp_path, {"pw": over, "sel": {}})
    assert shown["asked"] == [["predictions", {"at": None, "over": over}]]
    said = shown["text"] + " ".join(shown["dialogs"])
    for wrong in ("undefined", "NaN", "[object", "null"):
        assert wrong not in said, wrong
    for g in d["games"]:
        assert f"<{g['away']}> at <{g['home']}>" in shown["text"]
    asks = {x["q"] for x in shown["nav"] if x.get("part") == "ask"}
    assert {question(x) for x in figures(moving(d))} <= asks
    picked = {x["pg"] for x in shown["nav"] if x.get("inner") == "follow"}
    together = {r["event"] for r in (d["surprising"] or {}).get("rows", [])}
    assert {x["event"] for x in figures(moving(d)) if "event" in x} - together <= picked
    if d["later"]:
        assert {"pw": d["later"]} in shown["nav"]


def test_results_picked_together_can_each_be_left_out(app, tmp_path):
    s = pick(app, SOCCER, draws=4000)
    d = told(app, s, "tomorrow", top=10)
    shown = drawn(d, tmp_path, {"pw": "tomorrow", "sel": {}})
    picked = [x["pg"] for x in shown["nav"] if x.get("inner") == "follow"]
    for r in d["surprising"]["rows"]:
        lines = "\n".join(x["event"] for x in r["results"])
        assert picked.count(lines) == 2 and r["event"] not in picked
        f = follow(app, s, lines)
        assert (f["event"], f["both"]["value"]) == (r["event"], r["value"])


def test_something_else_that_is_followed_is_read_from_its_beginning(tmp_path):
    html = (Path(module.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("let lastly_=")
    code = html[i : html.index("\n", i)]
    source = """
let here={},n=0;const window={scrollTo(){n+=1}},found=[];
""" + code + """
for(const x of [{part:"today"},{part:"predictions",inner:"all"},{part:"predictions",inner:"all"},
 {part:"predictions",inner:"follow",pg:"a"},{part:"predictions",inner:"follow",pg:"a"},
 {part:"predictions",inner:"follow",pg:"a b"},{part:"ask"}]){here=x;n=0;fresh();found.push(n)}
return JSON.stringify(found);"""  # fmt: skip
    assert _script(source, tmp_path) == [0, 0, 0, 1, 0, 1, 0]


def test_the_page_says_how_much_a_result_would_have_to_add_to_be_seen(app, tmp_path):
    d = told(app, pick(app, SOCCER), "tomorrow")
    d["surprising"] |= {"rows": [], "tried": 4321, "least": 0.0345}
    said = drawn(d, tmp_path, {"pw": "tomorrow", "sel": {}})["text"]
    assert "Of 4,321 combinations tried, none clearly does more" in said
    assert "would have to add at least 3.5 pts" in said or "at least 3.4 pts" in said
    d["surprising"] |= {"tried": 0, "least": None}
    said = drawn(d, tmp_path, {"pw": "tomorrow", "sel": {}})["text"]
    assert "No combination comes about in enough seasons to be read." in said


def test_the_page_follows_what_is_picked_and_leads_on_from_it(app, tmp_path):
    s = pick(app, TABLE, draws=4000)
    f = app.world(s).future.season.remaining[0]
    given = [f"beats({f.home}, {f.id})", "reaches(corran, final)"]
    d = follow(app, s, "\n".join(given))
    games = {f.id: {"home": f.home, "away": f.away, "starts": stamp(f.starts)}}
    shown = drawn(d, tmp_path, {"pg": "\n".join(given), "sel": {}}, games, "follows")
    assert shown["asked"] == [["follow", {"at": None, "given": "\n".join(given), "days": 7}]]
    assert "undefined" not in shown["text"] and "NaN" not in shown["text"]
    # A game goes by who plays in it and when, and not only by its name.
    assert f"<{f.home}> wins <{f.away}> at <{f.home}>, {stamp(f.starts)[5:10]}" in shown["text"]
    # Each thing given can be left out, and each further one is put on top of them all.
    goes = [x["pg"] for x in shown["nav"] if "pg" in x]
    assert given[0] in goes and given[1] in goes
    for x in [w for r in d["next"]["rows"] for w in r["ways"]]:
        assert "\n".join([*given, x["event"]]) in goes
    # A figure given all that is asked of Ask so.
    asks = {x["q"] for x in shown["nav"] if x.get("part") == "ask"}
    for g in d["groups"]:
        assert all(question(r, d["event"]) in asks for r in g["rows"])
    assert any(not g["rows"] for g in d["groups"]) and "It moves no team's." in shown["text"]


def test_each_link_leaves_out_its_own_and_a_figure_is_followed_on_top(app, tmp_path):
    s = pick(app, TABLE)
    given = [f"beats({C}, next)", f"reaches({A}, final)"]
    d = follow(app, s, "\n".join(given))
    here = {"pg": "\n".join(given), "sel": {}}
    goes = [x["pg"] for x in drawn(d, tmp_path, here, page="follows")["nav"] if "pg" in x]
    # Beside each: the figure's own "Follow it", and the link that leaves it out.
    assert goes[:4] == [given[0], given[1], given[1], given[0]]
    assert all(x.startswith("\n".join(given)) for x in goes[4:]) and len(goes) > 20


def test_the_page_says_why_a_game_cannot_be_told(app, tmp_path):
    d = told(app, pick(app, TABLE), "week")
    d["games"][0] |= {"ways": [], "why": "who is in it is not known", "moves": None}
    d["counts"] |= {"told": d["counts"]["told"] - 1, "not": 1}
    said = drawn(d, tmp_path, {"pw": "week", "sel": {}})["text"]
    assert "Who is in it is not known." in said and ", 1 of which cannot be told" in said


def test_the_page_offers_every_thing_the_picture_can_be_of(tmp_path):
    html = (Path(module.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("const main_=")
    code = html[i : html.index("\n", i)]
    source = """
const C={field:"first_round"},what_=w=>w,go=()=>{},pick=(t,v,l)=>l.map(x=>x[0]);
const SHELL={questions:["champion","relegated","reaches play_in","reaches first_round","reaches finals"]};
""" + code + "\nreturn JSON.stringify(main_('champion'));"  # fmt: skip
    assert _script(source, tmp_path) == ["champion", "relegated", "reaches first_round"]


@pytest.mark.parametrize(("at", "own"), [(None, True), ("20261105T110000000000Z", False)])
def test_the_head_shows_no_time_of_its_own_beside_a_published_prediction(app, tmp_path, at, own):
    s = pick(app, TABLE).to_dict()
    body = """
here.part="predictions";here.as=payload.at;here.sel=payload.sel;ENV={selection:payload.sel};
SHELL={places:[],days:[["2026-11-20"]],start:payload.sel.date,end:"2026-11-20"};
paintHead();return JSON.stringify(typeof nextDay==="function");"""
    assert _page(body, {"sel": s, "at": at}, tmp_path) is own


def test_the_page_asks_nothing_until_something_is_picked(tmp_path):
    shown = drawn({}, tmp_path, {"pg": None, "sel": {}}, page="follows")
    assert shown["asked"] == [] and "Say what happens" in shown["text"]


def test_a_game_neither_side_wins_is_said_in_words(tmp_path):
    games = {"g1": {"home": A, "away": B, "starts": "2026-11-08T23:00:00Z"}}
    text = f"not beats({A}, g1) and not beats({B}, g1)"
    end = {"given": [], "pg": None}
    shown = drawn(end, tmp_path, {"pg": None, "sel": {}}, games,
                  f"(async()=>[plainly({json.dumps(text)}),'|',plainly('champion({A})')||'none'])")  # fmt: skip
    assert shown["text"] == f"<{A}> and <{B}> draw or do not play, 11-08 | none"
