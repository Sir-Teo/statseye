"""The same questions of every sport, and the archives of soccer and tennis they are asked of."""

import csv
import json
import os
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from math import isclose
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("numpy")
from test_engine_season_travel import noons, refused, travel, until

from statseye.core import canonical, instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import challenge, places, tennis
from statseye.engine.season import yardstick as y
from statseye.engine.season.__main__ import main
from statseye.engine.season.nba import nba
from statseye.engine.season.providers import Matchup, Strengths
from statseye.engine.season.settle import OPEN, YES, came_about
from statseye.engine.season.travel import openings, questions
from statseye.engine.tennis import TENNIS_RULES

SOCCER = os.environ.get("STATSEYE_SOCCER_EVENTS")
TENNIS = os.environ.get("STATSEYE_TENNIS_POINTS")
DRAWS = 200


@pytest.fixture(scope="module")
def four(tmp_path_factory):
    return places.league(tmp_path_factory.mktemp("four") / "four.sqlite")


@pytest.fixture(scope="module")
def table(tmp_path_factory):
    """Twenty clubs whose season stops before its last rounds."""
    return places.exhibit(tmp_path_factory.mktemp("table") / "soccer.sqlite", "soccer")


# The score.


def test_a_score_is_the_squared_differences_halved():
    assert isclose(y.score({"home": 0.5, "draw": 0.3, "away": 0.2}, "home"), 0.19)
    assert y.score({"yes": 1.0, "no": 0.0}, "yes") == 0 and y.score({"yes": 1, "no": 0}, "no") == 1
    for p in (0.0, 0.2, 0.5, 0.9):  # With two ways it is the one that a round gives somebody.
        for way in ("yes", "no"):
            mine = challenge.score({"chance": p}, way == "yes")["low"]
            assert isclose(y.score({"yes": p, "no": 1 - p}, way), mine, abs_tol=1e-15)
    with pytest.raises(KeyError, match="no way this can go"):
        y.score({"yes": 1, "no": 0}, "draw")


def test_how_far_two_are_apart_goes_by_moments_and_not_by_questions():
    rows = [("a", 0.1), ("a", 0.3), ("b", -0.2)]
    told = y.apart(rows)
    assert isclose(told["by"], 0.2 / 3) and told["moments"] == 2 and told["better"] == 1
    assert told["error"] is None and told["clear"] is None  # Two moments tell of no error.
    each = [0.3, 0.1, 0.2, 0.4, -0.1, 0.2, 0.3, 0.2]
    told = y.apart((str(k), x) for k, x in enumerate(each))
    mean = sum(each) / 8
    error = (sum((x - mean) ** 2 for x in each) / 7 / 8) ** 0.5
    assert isclose(told["by"], mean) and isclose(told["error"], error) and told["clear"]
    # A hundred questions that all went as one are no more than one.
    many = y.apart((str(k), x) for k, x in enumerate(each) for _ in range(100))
    assert isclose(many["error"], error) and isclose(many["by"], mean)
    some = y.apart((str(k), x) for k, x in enumerate([0.3, -0.1] * 4))
    assert some["error"] < some["by"] < 3 * some["error"] and some["clear"] is False
    flat = y.apart((str(k), x) for k, x in enumerate([0.3, -0.3] * 4))
    assert flat["clear"] is False


def test_bins_say_how_often_what_was_given_a_chance_came():
    rows = [({"yes": 0.9, "no": 0.1}, "yes"), ({"yes": 0.8, "no": 0.2}, "no")]
    low, next_, high = y.bins(rows)
    assert (low["low"], low["high"], low["n"], low["said"], low["came"]) == (0, 0.2, 1, 0.1, 0)
    assert (next_["low"], next_["n"], next_["came"]) == (0.2, 1, 1)
    assert high["n"] == 2 and isclose(high["said"], 0.85) and high["came"] == 0.5


# What is asked, and when.


def test_every_game_is_asked_about_once_and_before_it_begins(four, table):
    for place in (four, table):
        when = y.moments(place)
        days, zone = openings(place), place.records.competition.zone
        assert [f"{at.astimezone(ZoneInfo(zone)):%Y-%m-%d}" for at, _ in when[: len(days)]] == days
        # Where it goes on after the last of them, so do the moments.
        step = when[1][0] - when[0][0]
        longer = y.moments(replace(place, end=place.end + 3 * step))
        assert longer[: len(when)] == when and len(longer) == len(when) + 3
        assert all(one[1] == two[0] for one, two in zip(when, when[1:], strict=False))
        assert all(at < place.end for at, _ in when)
        seen = set()
        for at, to in when:
            season = place.read(at).season
            for q in y.due(season, to):
                if q["kind"] != "game":
                    continue
                f = season.fixture(q["game"])
                assert f.id not in seen and at < f.starts <= to and f.result is None
                seen.add(f.id)
                assert q["ways"] == (["home", "draw", "away"] if place is table
                                     else ["home", "away"])  # fmt: skip
        assert len(seen) > 15


def test_a_week_is_asked_of_teams_that_have_several_games(four):
    for at, to in y.moments(four)[:4]:
        season = four.read(at).season
        asked = y.due(season, to)
        games = [q["game"] for q in asked if q["kind"] == "game"]
        weeks = {q["ask"]["team"]: q["ask"] for q in asked if q["kind"] == "week"}
        for t in season.competition.ids:
            own = [g for g in games if t in season.fixture(g).sides]
            assert (t in weeks) == (len(own) > 1)
            if t in weeks:
                assert weeks[t]["games"] == own and weeks[t]["least"] == len(own) // 2 + 1
        ends = {(q["ask"]["team"], q["ask"]["what"]) for q in asked if q["kind"] == "season"}
        assert ends == {(t, q["what"]) for t in season.competition.ids
                        for q in questions(season.competition)
                        if came_about(season, t, q["what"]) == OPEN}  # fmt: skip
        assert len({q["id"] for q in asked}) == len(asked)


@pytest.mark.parametrize("sport", ["four", "table"])
def test_what_is_asked_and_said_is_that_of_a_copy_without_what_came_later(
    sport, request, tmp_path
):
    place = request.getfixturevalue(sport)
    at, to = y.moments(place)[2]
    less = until(place, at, tmp_path / "less.sqlite")
    one, two = (y.issue(p, at, to, draws=DRAWS) for p in (place, less))
    assert one == two and not one["refused"] and set(one["chances"]) == {"forecast", *y.BESIDE}
    assert y.issue(place, at, to, draws=DRAWS, seed=43)["id"] != one["id"]


def test_a_game_that_was_only_set_later_is_not_asked_about_before(four):
    at, to = y.moments(four)[0]
    asked = [q["game"] for q in y.issue(four, at, to, draws=DRAWS)["asked"] if q["kind"] == "game"]
    held = replace(four, unset=lambda id: id == asked[0], partial=None)
    less = y.issue(held, at, to, draws=DRAWS)
    assert [q["game"] for q in less["asked"] if q["kind"] == "game"] == asked[1:]


def test_the_forecast_is_the_one_a_round_is_shown(four):
    (at,) = noons(four, 6)
    rules = four.records.competition
    app = travel(four, at, team=rules.ids[1], what="champion")
    app.act({"do": "estimate", "chance": 0.5, "change": "nothing"})
    (stop,) = app.answer("reveal", app.select({"draws": 400}))["data"]["stops"]
    told = y.issue(four, at, instant(at) + timedelta(days=7), draws=400)
    assert told["chances"]["forecast"][f"season {rules.ids[1]} champion"]["yes"] == stop["value"]
    assert told["simulations"]["forecast"] == stop["simulation"]


def test_chances_add_up(four, table):
    for place in (four, table):
        at, to = y.moments(place)[3]
        told = y.issue(place, at, to, draws=DRAWS)
        season = place.read(at).season
        games = [q["id"] for q in told["asked"] if q["kind"] == "game"]
        said = lambda name: {canonical(told["chances"][name][g]) for g in games}  # noqa: E731, B023
        assert len(said("alike")) == 1 < len(said("forecast"))  # All but the venue is alike.
        for given in told["chances"].values():
            assert set(given) == {q["id"] for q in told["asked"]}
            assert all(isclose(sum(p.values()), 1, abs_tol=1e-9) for p in given.values())
        for what, spots in (("champion", 1), ("relegated", 3)):
            if what not in [q["what"] for q in questions(season.competition)]:
                continue
            sure = sum(came_about(season, t, what) == YES for t in season.competition.ids)
            for name, given in told["chances"].items():
                total = sum(p["yes"] for id, p in given.items() if id.endswith(f" {what}"))
                assert isclose(total + sure, spots, abs_tol=1e-6), (name, what)


# What the forecast is set beside.


def test_even_shares_what_is_open_among_all_who_may_have_it(four, table, tmp_path):
    rules = nba(2027)
    spots = {q["what"]: y._spots(rules, q["what"]) for q in questions(rules)}
    found = {k: sum(n for *_, n in v) for k, v in spots.items()}
    assert found["reaches first_round"] == 16 and found["champion"] == 1
    assert [found[f"reaches {r}"] for r in ("conference_semifinals", "conference_finals", "finals")
            ] == [8, 4, 2]  # fmt: skip
    assert next(n for k, n in found.items() if "play_in" in k) == 8  # Three ties, and four teams.
    season = table.read(y.moments(table)[0][0]).season
    said = y.even(season, [
        {"id": "g", "kind": "game", "game": "x", "ways": ["home", "draw", "away"]},
        {"id": "w", "kind": "week", "ask": {"games": ["a", "b", "c"], "least": 2}},
        {"id": "r", "kind": "season", "ask": {"team": season.competition.ids[0],
                                              "what": "relegated"}},
    ])  # fmt: skip
    assert said["g"]["draw"] == 1 / 3 and isclose(said["w"]["yes"], 7 / 27)
    assert isclose(said["r"]["yes"], 3 / 20)
    season = four.read(y.moments(four)[0][0]).season
    said = y.even(season, [{"id": "w", "kind": "week", "ask": {"games": ["a", "b"], "least": 2}}])
    assert said["w"] == {"yes": 0.25, "no": 0.75}
    # Once somebody has a place there are fewer left, for fewer.
    whole = places.premier_league(tmp_path / "a.sqlite", soccer_files(tmp_path / "files")[0])
    for at, _ in reversed(y.moments(whole)):
        season = whole.read(at).season
        held = {came_about(season, t, "relegated") for t in season.competition.ids}
        if held == {YES, OPEN, "no"}:
            break
    what = "relegated"
    stands = {t: came_about(season, t, what) for t in season.competition.ids}
    open_ = [t for t, s in stands.items() if s == OPEN]
    ask = [{"id": t, "kind": "season", "ask": {"team": t, "what": what}} for t in open_]
    held = y.even(season, ask)
    assert 1 < len(open_) < 20 and YES in stands.values()
    assert all(isclose(p["yes"], (3 - list(stands.values()).count(YES)) / len(open_))
               for p in held.values())  # fmt: skip


def test_alike_knows_the_venue_and_nothing_of_who_is_good(four, table):
    for place in (four, table):
        season = place.read(y.moments(place)[3][0]).season
        own = place.chances(season)
        same = places.alike(season, own)
        ids = season.competition.ids
        pairs = [Matchup(a, b, "regular", level=place is table) for a in ids[:3] for b in ids[:3]
                 if a != b]  # fmt: skip
        ((home, away),) = {(law.wins(), law.turned().wins()) for law in map(same.law, pairs)}
        assert home > away + 0.01 and len({own.law(m).wins() for m in pairs}) > 1
    none = tennis.Serves({"a": 0.02, "b": 0.0}, {"a": 0.0, "b": 0.0}, base=0.6)
    one = SimpleSeason(("a", "b"))
    assert places.alike(one, none).match("a", "b").chance() == pytest.approx(0.5)
    with pytest.raises(Unsupported, match="every team alike"):
        places.alike(one, Strengths({"a": 0.0, "b": 0.0}, home=1, sd=10))


class SimpleSeason:
    def __init__(self, ids):
        self.competition = type("C", (), {"ids": ids})()


# What came of it.


def made(place, rows, *, at="2026-01-01T00:00:00Z"):
    """Something issued, from a question, what each said of it, and no more."""
    return {
        "id": at, "at": stamp(instant(at)), "asked": [q for q, _ in rows], "refused": {},
        "chances": {n: {q["id"]: told[n] for q, told in rows if n in told}
                    for n in ("forecast", "alike", "even")},
    }  # fmt: skip


def yes(p):
    return {"yes": p, "no": 1 - p}


def test_a_grade_worked_out_by_hand(four):
    end = four.read(four.end).season
    over = [f for f in end.fixtures if f.result is not None and f.stage == "regular"][:3]
    way = {f.id: "home" if f.result.winner > 0 else "away" for f in over}
    rows = []
    for f, p in zip(over, (0.8, 0.6, 0.5), strict=True):
        w, l = (way[f.id], "away" if way[f.id] == "home" else "home")  # noqa: E741
        rows.append(({"id": f.id, "kind": "game", "game": f.id, "ways": ["home", "away"]},
                     {"forecast": {w: p, l: 1 - p}, "alike": {w: 0.5, l: 0.5},
                      "even": {w: 0.5, l: 0.5}}))  # fmt: skip
    kind = y.grade([made(four, rows)], four)["kinds"]["game"]
    assert kind["scored"] == 3 and isclose(kind["scores"]["forecast"], (0.04 + 0.16 + 0.25) / 3)
    assert kind["scores"]["even"] == 0.25 and isclose(kind["gain"]["forecast"], 0.4)
    assert isclose(kind["apart"]["alike"]["by"], 0.1) and kind["apart"]["alike"]["error"] is None
    # What the forecast would not say is counted, and scored for nobody.
    rows[0][1].pop("forecast")
    kind = y.grade([made(four, rows)], four)["kinds"]["game"]
    assert (kind["scored"], kind["refused"]) == (2, 1)
    # Somebody else is scored on the same, and what they left out is scored for nobody.
    at = stamp(instant("2026-01-01T00:00:00Z"))
    theirs = {"Ana": {(at, over[1].id): {"home": 1.0, "away": 0.0}}}
    kind = y.grade([made(four, rows)], four, theirs)["kinds"]["game"]
    assert (kind["scored"], kind["unanswered"]) == (1, 1)
    assert kind["scores"]["Ana"] == (0.0 if way[over[1].id] == "home" else 1.0)
    assert isclose(kind["scores"]["forecast"], 0.16)


def test_a_thing_counts_once_all_of_it_is_over(table):
    """Two wins of three settle a week early, and two defeats do not settle who goes down."""
    end = table.read(table.end).season
    over = [f for f in end.fixtures if f.result is not None and f.result.winner]
    left = [f for f in end.fixtures if f.remaining]
    assert over and left
    f = over[0]
    team = f.home if f.result.winner > 0 else f.away
    week = {"id": "w", "kind": "week",
            "ask": {"kind": "games", "team": team, "games": [f.id], "least": 1}}  # fmt: skip
    assert y.came(week, end) == YES
    week["ask"] = {**week["ask"], "games": [f.id, left[0].id]}
    assert challenge.stands(week["ask"], end) == YES and y.came(week, end) == OPEN
    assert y.came({"kind": "game", "game": left[0].id}, end) == OPEN
    assert y.came({"kind": "game", "game": "nothing"}, end) == OPEN
    # A season that is not over is not scored by what was settled early in it.
    ask = lambda t: {"id": t, "kind": "season",  # noqa: E731
                     "ask": {"kind": "season", "team": t, "what": "relegated", "games": []}}  # fmt: skip
    stands = {t: came_about(end, t, "relegated") for t in end.competition.ids}
    known = next(t for t, s in stands.items() if s != OPEN)
    told = {n: yes(0.5) for n in ("forecast", "alike", "even")}
    open_ = next(t for t, s in stands.items() if s == OPEN)
    kind = y.grade([made(table, [(ask(known), told), (ask(open_), told)])], table)["kinds"]["season"]
    assert (kind["scored"], kind["early"], kind["open"]) == (0, 1, 1)
    kind = y.grade([made(table, [(ask(known), told)])], table)["kinds"]["season"]
    assert (kind["scored"], kind["early"]) == (1, 0)


def test_a_game_that_was_called_off_is_scored_for_nobody(four):
    end = four.read(four.end).season
    f = next(f for f in end.fixtures if f.result is not None)
    off = replace(end, fixtures=tuple(
        replace(g, status="canceled", result=None) if g.id == f.id else g for g in end.fixtures))  # fmt: skip
    assert y.came({"kind": "game", "game": f.id}, off) == challenge.VOID


def test_one_season_is_one_trial(four):
    """However many teams and moments are asked about, no error is given for how a season went."""
    end = four.read(four.end).season
    told = {"forecast": yes(0.4), "alike": yes(0.25), "even": yes(0.25)}
    rows = [({"id": t, "kind": "season", "ask": {"kind": "season", "team": t, "what": "champion",
                                                 "games": []}}, told)
            for t in end.competition.ids]  # fmt: skip
    issued = [made(four, rows, at=f"2026-01-{d:02}T00:00:00Z") for d in range(1, 13)]
    kind = y.grade(issued, four)["kinds"]["season"]
    assert kind["scored"] == 48 and all(x["error"] is None for x in kind["apart"].values())
    assert "one season, so no error can be given" in y.words(y.grade(issued, four))


def test_games_nobody_was_asked_about_are_counted(four):
    when = y.moments(four)
    issued = [y.issue(four, *when[k], draws=DRAWS) for k in (0, 1)]
    told = y.grade(issued, four)
    end = four.read(four.end).season
    later = [f for f in end.fixtures if f.result is not None and f.starts > when[0][0]]
    asked = {q["game"] for one in issued for q in one["asked"] if q["kind"] == "game"}
    assert told["played"] == len(later) and told["missed"] == len(later) - len(asked)
    assert f"{len(asked)} of {len(later)} games" in y.words(told)


# Others.


def test_a_paper_has_no_chance_and_no_outcome_in_it(four):
    told = y.paper(four)
    text = json.dumps(told["moments"])
    assert not any(x in text for x in ('"chance', '"result', '"won', '"score', "simulation"))
    assert [m["at"] for m in told["moments"]] == [stamp(a) for a, _ in y.moments(four)]
    season = four.read(y.moments(four)[1][0]).season
    asked = told["moments"][1]["asked"]
    assert [q["id"] for q in asked] == [q["id"] for q in y.due(season, y.moments(four)[1][1])]
    game = next(q for q in asked if q["kind"] == "game")
    assert game["home"] == season.fixture(game["game"]).home and game["home"] in told["names"]


def test_answers_of_others_are_read_as_they_are_and_not_put_right(four):
    row = {"sport": "basketball", "competition": four.competition, "at": "a", "id": "x"}
    read = lambda *rows: y.read({"answers": [row | r for r in rows]}, four)  # noqa: E731
    assert read({"chance": 0.3}) == {("a", "x"): {"yes": 0.3, "no": 0.7}}
    assert read({"chance": {"home": 1, "away": 0}})["a", "x"] == {"home": 1.0, "away": 0.0}
    assert read({"chance": 0.3, "sport": "soccer"}) == {}
    refused("answered twice", read, {"chance": 0.3}, {"chance": 0.3})
    for bad in (1.2, -0.1, True, None, "0.4", {}, {"home": "1"}, {"home": float("nan")},
                {"home": True, "away": 0}):  # fmt: skip
        refused("a chance from 0 to 1", read, {"chance": bad})
    refused("add up to 0.9", read, {"chance": {"home": 0.5, "away": 0.4}})


def test_how_many_processes_there_are_changes_nothing(tmp_path):
    found = []
    for n in (1, 2):
        (tmp_path / str(n)).mkdir()
        _, issued = y.season(("invented", "basketball"), tmp_path / str(n), draws=DRAWS, most=3,
                             workers=n)  # fmt: skip
        found.append(issued)
    assert found[0] == found[1] and len(found[0]) == 3
    place = y.opened(("invented", "basketball"), tmp_path)
    when = y.moments(place)
    assert [x["at"] for x in found[0]] == [stamp(when[k * len(when) // 3][0]) for k in range(3)]
    with pytest.raises(KeyError, match="nothing is known of 'cricket'"):
        y.opened(("cricket",), tmp_path)


def test_the_command_asks_scores_and_writes(tmp_path, capsys):
    assert main(["yardstick", "--sport", "basketball", "--paper", str(tmp_path / "p")]) == 0
    (path,) = (tmp_path / "p").iterdir()
    paper = json.loads(path.read_text())
    half = [{"sport": paper["sport"], "competition": paper["competition"], "at": m["at"],
             "id": q["id"], "chance": {w: 1 / len(q["ways"]) for w in q["ways"]}}
            for m in paper["moments"] for q in m["asked"]]  # fmt: skip
    (tmp_path / "coin.json").write_text(json.dumps({"answers": half}))
    capsys.readouterr()
    assert main(["yardstick", "--sport", "basketball", "--draws", "200", "--most", "2",
                 "--workers", "2", "--answers", str(tmp_path / "coin.json"),
                 "--into", str(tmp_path / "kept")]) == 0  # fmt: skip
    told = capsys.readouterr().out
    assert "asked at 2 moments" in told and "coin" in told and "kept in" in told
    (kept,) = (tmp_path / "kept").iterdir()
    kept = json.loads(kept.read_text())
    assert kept["graded"]["kinds"]["game"]["scores"]["coin"] == 0.25
    assert len(kept["issued"]) == 2
    for wrong, why in (
        ([], "give --nba"), (["--sport", "soccer", "--most", "0"], "at least 1"),
        (["--sport", "soccer", "--paper", "x", "--into", "y"], "scores nothing"),
    ):  # fmt: skip
        assert main(["yardstick", *wrong]) != 0
        assert why in "".join(capsys.readouterr())
    (tmp_path / "even.json").write_text('{"answers": []}')
    assert main(["yardstick", "--sport", "soccer", "--answers", str(tmp_path / "even.json")]) != 0
    assert "a name of its own" in "".join(capsys.readouterr())


# A league with draws, from files.

CLUBS = [str(k) for k in range(101, 121)]


def soccer_files(folder, upto=None):
    """Twenty clubs that met home and away, in the form of the public archive."""
    folder.mkdir(exist_ok=True)
    matches, ring = [], CLUBS[1:]
    for r in range(38):
        turned = ring[r % 19 :] + ring[: r % 19]
        pairs = [(CLUBS[0], turned[0])] + [(turned[k], turned[-k]) for k in range(1, 10)]
        for n, (a, b) in enumerate(pairs):
            if (r + n) % 2 ^ (r >= 19):
                a, b = b, a
            if n == 0 and r >= 19:
                pass
            goals = (int(a) * 7 + r * 3) % 4, (int(b) * 5 + r) % 3
            matches.append({
                "wyId": 1000 + r * 10 + n,
                "dateutc": (datetime(2017, 8, 12, 14) + timedelta(days=7 * r)).isoformat(" "),
                "teamsData": {x: {"teamId": int(x), "side": s, "score": g}
                              for x, s, g in ((a, "home", goals[0]), (b, "away", goals[1]))},
            })  # fmt: skip
    (folder / "matches_England.json").write_text(json.dumps(matches))
    (folder / "teams.json").write_text(
        json.dumps([{"wyId": int(c), "name": f"Club {c}"} for c in CLUBS])
    )
    return folder, matches


def test_a_soccer_season_is_known_result_by_result(tmp_path):
    folder, matches = soccer_files(tmp_path / "files")
    place = places.premier_league(tmp_path / "a.sqlite", folder)
    assert place.start == instant("2017-08-12T11:00:00Z")  # Noon in London.
    season = place.read(instant("2017-08-26T11:00:00Z")).season
    assert len(season.fixtures) == 380 and len(season.settled) == 20
    assert [q["what"] for q in questions(season.competition)] == [
        "champion", "relegated", "top-four"]  # fmt: skip
    (last,) = {m["dateutc"] for m in matches[-10:]}
    assert place.end > instant(last.replace(" ", "T") + "Z") + timedelta(hours=12)
    assert not place.read(place.end).season.remaining
    with pytest.raises(ValueError, match="is there already"):
        places.premier_league(tmp_path / "a.sqlite", folder)
    at, to = y.moments(place)[1]
    one = y.issue(place, at, to, draws=DRAWS)
    less = until(place, at, tmp_path / "less.sqlite")
    assert one == y.issue(less, at, to, draws=DRAWS)


def test_goals_are_counted_and_drawn_toward_an_average_side(table):
    season = table.read(table.start).season
    none = places.counted(season)
    assert set(none.attack.values()) == {1.0} == set(none.concede.values())
    assert (none.base, none.home) == (places.AWAY, places.EDGE)
    season = table.read(y.moments(table)[2][0]).season
    told, over = places.counted(season), [f for f in season.fixtures if f.result is not None]
    k, n = places.GAMES, len(over)
    home = (sum(f.result.home for f in over) + k * 1.2 * 1.25) / (n + k)
    away = (sum(f.result.away for f in over) + k * 1.2) / (n + k)
    assert isclose(told.base, away) and isclose(told.base * told.home, home)
    team, middle = over[0].home, k * (home + away) / 2
    scored = sum(f.result.home for f in over if f.home == team)
    scored += sum(f.result.away for f in over if f.away == team)
    let = sum(f.result.away for f in over if f.home == team)
    let += sum(f.result.home for f in over if f.away == team)
    at_home, off = (sum(getattr(f, s) == team for f in over) for s in ("home", "away"))
    assert isclose(told.attack[team], (scored + middle) / (at_home * home + off * away + middle))
    assert isclose(told.concede[team], (let + middle) / (at_home * away + off * home + middle))


# A knockout, from files.

PLAYERS = ["Ann A", "Bea B", "Cat C", "Dee D", "Eve E", "Fay F", "Gia G", "Hal H"]
HELD = "SSSS;RRRR;SSSS;RRRR;SSSS;RRRR.SSSS;RRRR;SSSS;RRRR;SSSS;RRRR"
"""Two sets to love for whoever serves first, who wins 24 of 24 and loses none on return."""


def row(day, one, two, winner, *, event="Cup", pbp=HELD, score="6-0 6-0"):
    return {"date": f"{day:%d %b %y}", "tny_name": event, "tour": "WTA", "draw": "Main",
            "server1": one, "server2": two, "winner": str(1 + (winner == two)), "pbp": pbp,
            "score": score, "adf_flag": "0"}  # fmt: skip


def cup(winners=("Hal H",), **more):
    """Eight players over three days. Who wins the final can be said."""
    a, b, c, d, e, f, g, h = PLAYERS
    day = lambda n: date(2014, 5, n)  # noqa: E731
    return [
        row(date(2013, 9, 1), a, b, a, event="Other", **more),
        row(date(2012, 9, 1), c, d, c, event="Other"),
        row(day(5), h, a, h), row(day(5), c, b, b), row(day(6), d, e, e), row(day(6), g, f, g),
        row(day(7), h, b, h), row(day(8), g, e, e),
        row(day(9), h, e, winners[0], score="2-6 6-1 6-1"),
    ]  # fmt: skip


def tennis_files(folder, rows):
    folder.mkdir(exist_ok=True)
    with (folder / "wta.csv").open("w", newline="") as out:
        w = csv.DictWriter(out, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return folder


def drawn(tmp_path, name, rows):
    folder = tennis_files(tmp_path / name, rows)
    return places.slam(tmp_path / f"{name}.sqlite", folder, event="Cup", file="wta.csv",
                       title="A cup")  # fmt: skip


def test_points_are_counted_by_who_served_them():
    assert tennis.on_serve(HELD) == ((24, 24), (0, 24))
    assert tennis.on_serve("SA;DR.S") == ((3, 3), (0, 2))  # The serve goes on across the sets.
    # In a tiebreak whoever would have served opens it, and the other serves first in the next set.
    assert tennis.on_serve("SSSS;S/SR/R.RRRR") == ((4 + 1, 4 + 2 + 4), (1, 1 + 1))
    with pytest.raises(ValueError, match="no way a point ends"):
        tennis.on_serve("SSX")


def test_a_draw_is_put_together_from_who_met_whom(tmp_path):
    files = tennis_files(tmp_path / "a", cup())
    held = tennis.matches(files / "wta.csv", event="Cup", year=2014)
    lines, rounds = tennis.played(held)
    assert lines == ["Ann A", "Hal H", "Bea B", "Cat C", "Dee D", "Eve E", "Fay F", "Gia G"]
    assert {r: len(m) for r, m in rounds.items()} == {1: 4, 2: 2, 3: 1}
    assert held[-1].sets == (2, 1)
    # Whoever had won the final, nobody's line would be another.
    other = tennis_files(tmp_path / "b", cup(("Eve E",)))
    assert tennis.played(tennis.matches(other / "wta.csv", event="Cup"))[0] == lines
    # One of the first round that is not on file leaves a line empty, and no other gap will do.
    less = [m for m in held if m.sides != ("Cat C", "Bea B")]
    assert tennis.played(less)[0] == ["Ann A", "Hal H", "Bea B", None, "Dee D", "Eve E", "Fay F",
                                      "Gia G"]  # fmt: skip
    for gone in (7, 8):
        refused("nobody on file beat", tennis.played, [m for m in held if m.day.day != gone])
    more = replace(held[0], sides=("Ivy I", "Dee D"), winner="Dee D", day=date(2014, 5, 4))
    refused("no place in one draw", tennis.played, [more, *held])
    late = [replace(m, day=date(2014, 5, 7)) if "Dee D" in m.sides else m for m in held]
    refused("began before", tennis.played, late)
    refused("cannot be", tennis.played, [replace(held[0], sets=None), *held[1:]])


def test_who_meets_whom_is_known_once_both_are_there(tmp_path):
    place = drawn(tmp_path, "a", cup())
    read = lambda day, hour=2: place.read(datetime(2014, 5, day, hour, tzinfo=UTC)).season  # noqa: E731
    first = read(5)
    assert len(first.fixtures) == 4 and not first.settled
    assert {frozenset(f.sides) for f in first.fixtures} == {
        frozenset(x) for x in (("ann-a", "hal-h"), ("bea-b", "cat-c"), ("dee-d", "eve-e"),
                               ("fay-f", "gia-g"))}  # fmt: skip
    # The sides stand by name. The file puts whoever served first in front.
    assert all(f.home < f.away for f in first.fixtures)
    assert [len(read(d).fixtures) for d in (6, 7, 8, 9, 10)] == [5, 6, 6, 7, 7]
    semi = next(f for f in read(6).fixtures if "hal-h" in f.sides and f.result is None)
    assert set(semi.sides) == {"hal-h", "bea-b"} and semi.neutral
    final = read(10).fixture("0509-1")
    assert (final.result.home, final.result.away) == (1, 2) and final.result.winner == -1
    assert questions(place.records.competition)[-1]["what"] == "champion"
    assert "0" not in str([q["words"] for q in questions(place.records.competition)])


def test_a_cup_is_the_same_whoever_won_it_later(tmp_path):
    """Two files that differ only in what came after a day give one answer on that day."""
    one, two = (drawn(tmp_path, n, cup((w,))) for n, w in (("a", "Hal H"), ("b", "Eve E")))
    at = datetime(2014, 5, 8, 2, tzinfo=UTC)
    said = [y.issue(p, at, at + timedelta(days=1), draws=DRAWS) for p in (one, two)]
    assert said[0] == said[1] and len(said[0]["asked"]) > 3
    late = datetime(2014, 5, 10, 2, tzinfo=UTC)
    assert one.read(late).season.id != two.read(late).season.id


def test_points_of_the_year_before_are_all_that_counts(tmp_path):
    place = drawn(tmp_path, "a", cup())
    at = lambda day, hour=2: place.chances(  # noqa: E731
        place.read(datetime(2014, 5, day, hour, tzinfo=UTC)).season)  # fmt: skip
    told = at(5)
    # One match in the year: the first player won 24 of 24 on serve, and the other none of 24.
    k = tennis.POINTS
    assert told.base == 0.5 and "over 1 matches" in told.note
    assert isclose(told.serving["ann-a"], 12 / (24 + k)) and told.serving["cat-c"] == 0
    assert isclose(told.serving["bea-b"], -12 / (24 + k))
    assert isclose(told.returning["ann-a"], 12 / (24 + k))
    assert isclose(told.returning["bea-b"], -12 / (24 + k))
    # A day's matches count from the next noon, when their results are known, and not before.
    assert "over 3 matches" in at(6).note and "over 5 matches" in at(7).note
    with pytest.raises(Unsupported, match="no match of the year before"):
        tennis.counted([], ["a"], date(2014, 5, 5), rules=TENNIS_RULES)


def test_a_round_is_played_on_a_draw(tmp_path):
    rows = cup()
    [late] = [r for r in rows if {r["server1"], r["server2"]} == {"Gia G", "Fay F"}]
    late["score"] = "2-6 6-1 6-1"  # She lost a set on the way, and nobody else did.
    place = drawn(tmp_path, "a", [r for r in rows if {r["server1"], r["server2"]} != {"Cat C", "Bea B"}])
    assert openings(place)[0] == "2014-05-07" and openings(place)[-1] == "2014-05-09"
    app = travel(place)
    body = app.act({"do": "begin", "at": "2014-05-07"})["data"]
    assert [q["what"] for q in body["questions"]] == ["reaches semifinals", "reaches final",
                                                      "champion"]  # fmt: skip
    assert set(body["open"]) == {"hal-h", "bea-b", "eve-e", "gia-g"}
    assert all(v == ["reaches final", "champion"] for v in body["open"].values())
    assert [p["rule"] for p in body["picks"]] == ["hard", "easy"]
    assert body["picks"][0]["team"] == "gia-g" != body["picks"][1]["team"]
    table = {r["team"]: (r["won"], r["lost"]) for r in body["table"]}
    assert (table["hal-h"], table["ann-a"]) == ((1, 0), (0, 1))
    says = " ".join(body["provenance"]["says"])
    assert "One match of the first round is not on file" in says and "the hour" in says
    take = {"do": "choose", "remembers": "no", "week": True}
    refused("it can no longer be", app.act, {**take, "team": "ann-a", "what": "champion"})
    refused("it has come about", app.act, {**take, "team": "hal-h", "what": "reaches semifinals"})
    body = app.act({**take, "team": "hal-h", "what": "champion"})["data"]
    # A draw has no table to pick other matches by.
    assert [r["ask"]["rule"] for r in body["challenge"]["rows"]] == ["main", "own"]
    asks = [r["id"] for r in body["challenge"]["rows"] if r["pending"]]
    app.act({"do": "estimate", "chance": 0.5, "change": "a set lost", "also": [
        {"ask": a, "chance": 0.6, "basis": ["feeling"]} for a in asks]})  # fmt: skip
    body = app.act({"do": "advance", "by": "day"})["data"]
    assert [r["stands"] for r in body["challenge"]["rows"]] == ["open", "yes"]


def test_points_count_from_when_a_match_is_known(tmp_path):
    place = drawn(tmp_path, "a", cup())
    zone = ZoneInfo(place.records.competition.zone)

    def told(day, hour):
        made = place.chances(place.read(datetime(2014, 5, day, hour, tzinfo=zone)).season)
        return made.base, made.serving, made.returning

    # The matches of the 7th begin at one and are known twelve hours later.
    assert told(7, 12) == told(8, 0) != told(8, 2) == told(8, 12)


# The archives themselves, where they are.


@pytest.mark.skipif(not SOCCER, reason="set STATSEYE_SOCCER_EVENTS to the public match archive")
def test_the_real_league_of_2018_is_asked_about_to_its_end(tmp_path):
    place = places.premier_league(tmp_path / "a.sqlite", SOCCER)
    when = y.moments(place)
    assert (len(when), stamp(when[0][0])) == (38, "2017-08-27T11:00:00.000000Z")
    asked = [q["game"] for at, to in when for q in y.due(place.read(at).season, to)
             if q["kind"] == "game"]  # fmt: skip
    assert len(asked) == len(set(asked)) == 354
    end = place.read(place.end).season
    done = {w: [t for t in end.competition.ids if came_about(end, t, w) == YES]
            for w in ("champion", "top-four", "relegated")}  # fmt: skip
    assert {w: {end.competition.team(t).name for t in held} for w, held in done.items()} == {
        "champion": {"Manchester City"},
        "top-four": {"Manchester City", "Manchester United", "Tottenham Hotspur", "Liverpool"},
        "relegated": {"Swansea City", "Stoke City", "West Bromwich Albion"},
    }


@pytest.mark.skipif(not TENNIS, reason="set STATSEYE_TENNIS_POINTS to the archive")
def test_the_real_draw_of_2014(tmp_path):
    from statseye.engine import EventKey
    from statseye.engine.translate import pointbypoint_format, tennis_points

    place = places.slam(tmp_path / "a.sqlite", TENNIS)
    end = place.read(place.end).season
    assert len(end.fixtures) == 126 and len(end.competition.ids) == 127
    won = [t for t in end.competition.ids if came_about(end, t, "champion") == YES]
    assert won == ["na-li"]
    over = lambda at: sum(f.result is not None for f in place.read(at).season.fixtures)  # noqa: E731
    assert [over(at) for at, _ in y.moments(place)] == [
        63, 79, 95, 103, 111, 115, 119, 121, 123, 125, 125]  # fmt: skip
    path = Path(TENNIS) / "pbp_matches_wta_main_archive.csv"
    with path.open(encoding="utf-8", errors="replace", newline="") as held:
        rows = [r for r in csv.DictReader(held) if r["tny_name"] == "Women'sAustralianOpen."
                and r["date"].endswith("14")]  # fmt: skip
    assert len(rows) == 126
    odd = 0
    for r in rows:  # The same points by the engine's own reading, which goes by the rules.
        rules = pointbypoint_format(r["tny_name"], r["tour"], r["draw"])
        try:
            told = tennis_points(r["pbp"], EventKey("tennis", "a", "b", "c"), first="home",
                                 rules=rules)  # fmt: skip
        except ValueError:  # A point is missing in the file, or one too many.
            odd += 1
            continue
        served = [[a.side == s for a in told if a.detail.get("possession") == s]
                  for s in ("home", "away")]  # fmt: skip
        assert tennis.on_serve(r["pbp"]) == tuple((sum(x), len(x)) for x in served)
    assert odd == 7
